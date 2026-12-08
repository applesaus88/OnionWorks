"""Compile enemy definitions' `ai` sections into C++ (codemod/mods_src/apex_graphs.hpp) for the Apex runtime (codemod/mods_src/apex_vm.hpp).
usage: python3 -m apexfw.aicompile [enemy ids...]   (default: every definition in enemies/)
Every unsupported condition / action is an ERROR here (never silently dropped) unless it is in IGNORED_ACTIONS (documented no-ops)."""
import json, re, sys
from pathlib import Path

FW = Path(__file__).resolve().parent.parent
OUT = FW.parent / 'codemod/mods_src/apex_graphs.hpp'
FPS = 30.0

COND = {'life<=0': 'C_LIFE_LE0', 'finished': 'C_FINISHED', 'prey_found': 'C_PREY_FOUND', 'attack_search_hit': 'C_ATTACK_HIT',
        'chase_search_hit_in_territory': 'C_CHASE_HIT_TERR', 'outside_territory': 'C_OUTSIDE_TERR', 'target_pending': 'C_TARGET_PENDING',
        'not target_pending': 'C_NOT_PENDING', 'flick_due': 'C_FLICK_DUE', 'plate_hit': 'C_PLATE_HIT', 'naked': 'C_NAKED', 'shelled': 'C_SHELLED', 'always': 'C_ALWAYS'}
COND_NUM = [(re.compile(r'^home_dist2\s*<\s*([0-9.]+)$'), 'C_HOME_D2_LT'), (re.compile(r'^no_target_frames\s*>\s*([0-9.]+)$'), 'C_NO_TARGET_FRAMES_GT'),
            (re.compile(r'^(?:timer|frames)\s*>\s*([0-9.]+)$'), 'C_TIMER_GT')]
MACROS = {'flick': 'M_FLICK', 'attack_decision': 'M_ATTACK_DECISION', 'after_attack': 'M_AFTER_ATTACK', 'flick_or_attack': 'M_FLICK_OR_ATTACK'}
ROLE_NAMES = {'walk': 'walk', 'goHome': 'go_home', 'attack': 'attack', 'attackLight': 'attack_light', 'flickBody': 'flick_body', 'flickShell': 'flick_shell',
              'flickFoot': 'flick_foot', 'die': 'die', 'dead': 'dead', 'sit': 'sit'}
# documented no-ops of the runtime (effects need the game's effect system, area flicks are not implemented)
IGNORED_ACTIONS = {'Effects', 'ResetCounter', 'DetachFromHead', 'Flick', 'WaitForPrey'}


class CompileError(Exception):
    pass


def parse_cond(text):
    atoms = [a.strip() for a in re.split(r'\s+and\s+', text.strip())]
    if len(atoms) > 3:
        raise CompileError('more than 3 conditions in "%s" (split it)' % text)
    out = []
    for a in atoms:
        if ' or ' in a:
            raise CompileError('"or" is not supported in "%s": use two transitions' % text)
        if a in COND:
            out.append((COND[a], 0.0)); continue
        for rx, kind in COND_NUM:
            m = rx.match(a)
            if m:
                out.append((kind, float(m.group(1)))); break
        else:
            raise CompileError('unknown condition "%s"' % a)
    return out


def compile_enemy(d, clips):
    ai = d.get('ai') or {}
    states = ai.get('states') or {}
    if not states:
        raise CompileError('%s: no ai.states' % d['id'])
    names = list(states)
    idx = {n: i for i, n in enumerate(names)}
    if len(names) > 24:
        raise CompileError('more than 24 states')
    clip_names = list(clips)
    if len(clip_names) > 24:
        raise CompileError('more than 24 clips in the atlas')
    cidx = {n: i for i, n in enumerate(clip_names)}
    # the definition's animations[] map a state's animation name to an atlas clip (+ loop override)
    amap = {}
    for a in d.get('animations') or []:
        amap[a['state']] = (a.get('clip', a['state']), a.get('loop'), a.get('hold'))
    S = float(ai.get('scale', 1.0))               # world scale of the P3 distances (P3 centimetres are small next to the Pikmin 4 world)
    macros = ai.get('macros') or {}
    out = {'name': d['id'], 'states': [], 'clips': [], 'warnings': [], 'sounds': []}
    plates = [pl['name'] for pl in ((d.get('shell') or {}).get('plates') or [])][:8]
    def snd(key):                                         # index of a sound-table row (the row name = the sound key)
        if not key:
            return -1
        if key not in out['sounds']:
            if len(out['sounds']) >= 64:
                raise CompileError('more than 64 sounds')
            out['sounds'].append(key)
        return out['sounds'].index(key)
    out['plateSoundOn'], out['plateSoundOff'] = [-1] * len(plates), [-1] * len(plates)
    for cn in clip_names:
        c = clips[cn]
        out['clips'].append((cn, c['start'], c['end'], 1 if c.get('loop') else 0))
    for sn in names:
        s = states[sn]
        anim = s.get('anim')
        clip = -1
        if anim and not anim.startswith('@'):
            cn, lp, hold = amap.get(anim, (anim, None, None))
            if cn not in cidx:
                raise CompileError('state %s: animation "%s" -> clip "%s" is not in the atlas (%s)' % (sn, anim, cn, ', '.join(clip_names)))
            clip = cidx[cn]
            if hold is not None:                                  # hold: one frame of the clip as a still pose (e.g. asleep)
                hn = '%s@%d' % (cn, hold)
                if hn not in cidx:
                    base = out['clips'][clip]
                    out['clips'].append((hn, base[1] + hold, base[1] + hold, 1))
                    cidx[hn] = len(out['clips']) - 1
                clip = cidx[hn]
                lp = None
            if lp is not None:
                out['clips'][clip] = (out['clips'][clip][0], out['clips'][clip][1], out['clips'][clip][2], 1 if lp else 0)
        if anim and anim.startswith('@'):
            out['warnings'].append('state %s: dynamic animation %s not supported, no clip' % (sn, anim))
        acts = []
        for a in s.get('actions') or []:
            k = a.get('do')
            if k == 'MoveTo':
                sp = a.get('speed') or 0
                sh, na = (sp.get('shelled', 0), sp.get('naked', 0)) if isinstance(sp, dict) else (sp, sp)
                kind = 'A_MOVE_HOME' if a.get('target') == 'home' else 'A_MOVE_TARGET'
                acts.append((kind, 0.0, 0.0, 0.0, sh * FPS, na * FPS))
            elif k == 'Jump':
                fl = a.get('flight_seconds') or {}
                acts.append(('A_JUMP', float(a.get('at_frame', 0)), float(a.get('lock_seconds', 0.0)) * FPS, float(fl.get('shelled', 0.0)), float(fl.get('naked', 0.0)), 0.0))
                if a.get('windup_seconds') or a.get('recovery_seconds'):        # A_PACE: a = seconds from the state start to take-off, b = seconds from the landing (Press) to the clip end
                    acts.append(('A_PACE', 0.0, float(a.get('windup_seconds', 0.0)), float(a.get('recovery_seconds', 0.0)), 0.0, 0.0))
                # A_JUMP fields: a = frames before take-off at which the landing spot is fixed, b = flight seconds when shelled (0 = the clip's own), speedShelled = flight seconds when naked
            elif k == 'Press':
                acts.append(('A_PRESS', float(a.get('at_frame', 0)), float(a.get('radius', 50)) * S, 0.0, 0.0, 0.0))
            elif k == 'FlickAttached':
                pw = a.get('power')                                  # Pikmin 3 flick power [min, max]; 1.0 = the naked head flick (8-10)
                acts.append(('A_FLICK', float(a.get('at_frame', 0)), (sum(pw) / 2.0 / 9.0) if pw else 1.0, 0.0, 0.0, 0.0))
            elif k == 'Sound':
                flags = 2 if a.get('every_loop') else 0
                if a.get('plate'):                                  # the voice of the plate that broke: "{Plate}" = the plate name, capitalised
                    pa = a['plate']
                    for i, pn in enumerate(plates):
                        out['plateSoundOn'][i] = snd(pa['shelled'].replace('{Plate}', pn.capitalize()))
                        out['plateSoundOff'][i] = snd((pa.get('naked') or pa['shelled']).replace('{Plate}', pn.capitalize()))
                    acts.append(('A_SOUND', float(a.get('at_frame', 0)), -1.0, -1.0, float(flags | 1), 0.0))
                else:
                    sh = snd(a.get('shelled') or a.get('key')); na = snd(a.get('naked') or a.get('shelled') or a.get('key'))
                    acts.append(('A_SOUND', float(a.get('at_frame', 0)), float(sh), float(na), float(flags), 0.0))
            elif k in IGNORED_ACTIONS:
                out['warnings'].append('state %s: action %s is a no-op in the runtime' % (sn, k))
            else:
                raise CompileError('state %s: unknown action "%s"' % (sn, k))
        if len(acts) > 10:
            raise CompileError('state %s: more than 10 actions' % sn)
        trans = []
        for t in s.get('next') or []:
            conds = [(k, v * S * S if k == 'C_HOME_D2_LT' else v) for k, v in parse_cond(t['if'])]
            go = t['go']
            if go.startswith('@'):
                mn = go[1:]
                if mn not in macros or mn not in MACROS:
                    raise CompileError('state %s: macro %s not defined / not implemented' % (sn, go))
                to = MACROS[mn]
            else:
                if go not in idx:
                    raise CompileError('state %s: unknown target state %s' % (sn, go))
                to = str(idx[go])
            trans.append((conds, to, 1 if t.get('set_target') else 0, 1 if t.get('set_flag') == 'target_pending' else 0, 1 if t.get('clear_flag') == 'target_pending' else 0))
            if t.get('set_flag') not in (None, 'target_pending'):
                raise CompileError('state %s: unknown flag %s' % (sn, t.get('set_flag')))
        if len(trans) > 12:
            raise CompileError('state %s: more than 12 transitions' % sn)
        out['states'].append((sn, clip, acts, trans))
    init = ai.get('initial')
    if init not in idx:
        raise CompileError('initial state %s missing' % init)
    out['initial'] = idx[init]
    out['roles'] = {r: idx.get(n, -1) for r, n in ROLE_NAMES.items()}
    sr = ai.get('searches') or {}
    rng = lambda k, dflt: float((sr.get(k) or [0, dflt])[1]) * S
    out['cfg'] = {'territory': float((ai.get('territory') or {}).get('radius', 250)) * S, 'invoke': rng('invoke', 200), 'chase': rng('chase', 200), 'attack': rng('attack', 120),
                  'naked': float((ai.get('shell') or {}).get('naked_at_life_ratio', 0.0)), 'flickCooldown': float(ai.get('flick_cooldown', 3.0)),
                  'flickHits': int(((ai.get('counters') or {}).get('head_hits') or {}).get('flick_at', 0))}
    plates = [pl['name'] for pl in ((d.get('shell') or {}).get('plates') or [])][:8]
    out['damaged'] = idx.get('damaged', -1)
    out['plateClips'] = [cidx.get('damage_' + n, -1) for n in plates]      # stagger clip per shell part, in crystal component order
    cj = FW / 'work' / d['id'] / 'carcass.json'
    out['hideSlots'] = list(((d.get('shell') or {}).get('hideSlots') or []))[:16] if (d.get('shell') or {}).get('enabled') is False else []
    out['corpseHalf'] = (lambda b: (b[1][2] - b[0][2]) / 2.0)(json.loads(cj.read_text())['bbox']) if cj.exists() else 0.0
    sh = d.get('shell') or {}
    out['rt'] = None
    if sh.get('enabled') is not False and sh.get('mode') == 'runtime' and plates:       # the shell kept by the runtime (host without a CrystalComponent)
        mats = sh.get('plateMaterials', ['crack_m', 'crystal_part_m', 'crystal_m'])
        names = [pl['name'] for pl in sh['plates'][:8]]
        life = float(sh.get('life', 500.0))
        out['rt'] = {'trees': [pl['tree'] for pl in sh['plates'][:8]], 'hide': [['%s_%s' % (m, n) for m in mats][:4] for n in names],
                     'life': life, 'rockDmg': life / max(1.0, float(sh.get('rockHits', 10))),
                     'linked': names.index(sh['breaksWithLast']) if sh.get('breaksWithLast') in names else -1,
                     'effect': sh.get('effect') or '', 'effectScale': float(sh.get('effectScale', 1.0)), 'head': (sh.get('head') or {}).get('tree', '')}
    out['static_pose'] = 'static_pose' in (d.get('diagnostic') or '') or 'host_mesh' in (d.get('diagnostic') or '')
    return out


HOST_INDEX = {'/Game/Carrot4/Placeables/WorkObjects/PullNekko/GPullNekko.GPullNekko_C': 3,      # runtime kHosts index of the pull-object host (apex-ai.cpp)
              '/Game/Carrot4/Placeables/Teki/GKurage.GKurage_C': 4,                           # the Jellyfloat (the Slurker puppet: its own AI runs)
              '/Game/Carrot4/Placeables/Teki/GBigFrog.GBigFrog_C': 2,                         # the neutral host for floaters (Wollywog body: brain locked, movement off)
              '/Game/Carrot4/Placeables/Teki/GKochappy.GKochappy_C': 5}                       # the walker host (Dwarf Bulborb brain): walker puppets (Phosbat)
CREDIT_BY = 'piook'


def compile_plant(d, clips):
    """a pull object (definition `pull` section, e.g. the Flukeweed = Pikmin 3 object/pull_plant) -> PlantDef"""
    pl = d['pull']
    cl = pl.get('clips') or {}
    def clip(role, loop):
        cn = cl.get(role)
        if cn not in clips:
            raise CompileError('%s: pull clip %s = "%s" is not in the atlas (%s)' % (d['id'], role, cn, ', '.join(clips)))
        return (float(clips[cn]['start']), float(clips[cn]['end']), 1 if loop else 0, float((pl.get('loopFrom') or {}).get(cn, 0)))
    gf = pl.get('getFrames') or {}
    life = float(pl.get('itemWeight', 1)) * float(pl.get('lifePerWeight', 15.0)) * float(pl.get('lifeFactor', 1.0))
    if d['host']['class'] not in HOST_INDEX:
        raise CompileError('%s: host %s is not a pull-object host of the runtime' % (d['id'], d['host']['class']))
    return {'name': d['id'], 'wait': clip('wait', True), 'pull': clip('pull', True), 'back': clip('return', False), 'get': clip('get', False),
            'life': life, 'drain': float(pl.get('drainPerPowerPerSecond', 1.0)), 'recover': float(pl.get('recoverAfterSeconds', 2.0)),
            'flick': float(gf.get('flick', 24)), 'drop': float(gf.get('drop', 73)), 'hide': float(gf.get('hide', 83)), 'dropHeight': float(pl.get('dropHeight', 75.0)),
            'item': pl.get('item') or '', 'title': d.get('name') or d['id'], 'lifeFrame': float(pl.get('lifeFrame', 16)),
            'items': [(it['item'], float(it['life']) if it.get('life') is not None else float(pl['life']) if pl.get('life') is not None else
                       float(it.get('weight', 1)) * float(pl.get('lifePerWeight', 15.0)) * float(it.get('lifeFactor', 1.0)), int(it.get('weight', 0))) for it in (pl.get('items') or [])][:4096],
            'countMode': bool(pl.get('countMode')), 'pullLoops': int(pl.get('pullLoops', 3)), 'needMax': int(pl.get('needMax', 100)),
            'yankPerPuller': float(pl.get('yankDamagePerPuller', 0.0)),
            'maxPullers': int(pl.get('maxPullers', 3)), 'slotRadius': float(pl.get('slotRadius', 12.0)),
            'hold': bool(pl.get('hold')), 'workerSlot': WORKER_SLOT[pl.get('worker', 'wing')], 'marker': int(d.get('markerId', 0)),
            'links': [str(x) for x in (pl.get('links') or [])][:16], 'lineLen': float(pl.get('lineLength', 0.0)),
            'holdAnim': ((pl.get('holdAnim') or {}).get('asset') or '')}


# CID bank slots of the Pikmin types (apex-ai.cpp: DECO, RED, YELLOW, BLUE, ROCK, WING, ICE, WHITE, PURPLE, PHOTON)
WORKER_SLOT = {'red': 1, 'yellow': 2, 'blue': 3, 'rock': 4, 'wing': 5, 'ice': 6, 'white': 7, 'purple': 8, 'glow': 9}


FLOAT_CLIPS = ('wait', 'waitFull', 'move', 'attack', 'get', 'miss', 'flick', 'die', 'fall', 'land', 'carry')
FLOAT_LOOP = {'wait', 'waitFull', 'move', 'fall', 'carry'}
FLOAT_SOUNDS = ('move', 'attack', 'get', 'touch', 'take', 'miss', 'flick', 'die', 'die2', 'fall', 'land', 'waitFull')
FLOAT_NUM = ('hover', 'attackHeight', 'grabHeight', 'flyHeight', 'corpseHeight', 'territory', 'prowlMin', 'prowlMax', 'prowlAngle', 'search', 'attackRadius', 'aimRadius', 'predict',
             'speed', 'aimSpeed', 'waitMin', 'waitMax', 'waitFullMin', 'waitFullMax', 'shakeHits', 'flickFrame', 'flickStrength',
             'getFlick', 'getTouch', 'getTake', 'getRise', 'dieLaunch', 'fallSpeed', 'capacity', 'pikminVolume', 'fruitVolume', 'dieLaunchVel', 'dieLaunchRes', 'grabSpeed', 'turnRate')


def compile_float(d, clips):
    """a floater (definition `float` section, e.g. the Medusal Slurker = Pikmin 3 enemy/jelly) -> FloatDef"""
    fl = d['float']
    cl = fl.get('clips') or {}
    out = {'name': d['id'], 'title': d.get('name') or d['id'], 'clips': {}, 'num': {}, 'sounds': [], 'snd': {}}
    for role in FLOAT_CLIPS:
        cn = cl.get(role)
        if cn not in clips:
            raise CompileError('%s: float clip %s = "%s" is not in the atlas (%s)' % (d['id'], role, cn, ', '.join(clips)))
        out['clips'][role] = (float(clips[cn]['start']), float(clips[cn]['end']), 1 if role in FLOAT_LOOP else 0)
    for k in FLOAT_NUM:
        if k in fl:
            out['num'][k] = float(fl[k])
    if d['host']['class'] not in HOST_INDEX:
        raise CompileError('%s: host %s is not a floater host of the runtime' % (d['id'], d['host']['class']))
    out['host'] = HOST_INDEX[d['host']['class']]
    if not d.get('puppet') and out['host'] == HOST_INDEX['/Game/Carrot4/Placeables/Teki/GKurage.GKurage_C'] and not (d.get('float') or {}).get('jellyfloatOk'):
        raise CompileError('%s: a floater run by the Apex code goes on the neutral host (GBigFrog), not the Jellyfloat - its flight / height / turning fight ours (user 2026-10-31)' % d['id'])
    out['puppet'] = bool(d.get('puppet'))                    # puppet: the Jellyfloat's own AI runs unchanged; the runtime only picks the Slurker body's clip
    out['cid'] = ('TEKP4' + re.sub(r'[^A-Za-z0-9]', '', d['id']).upper())[:24]
    out['corpse'] = (d.get('float') or {}).get('corpseClass') or ''     # puppet: carryable body spawned when the death clip ends (an extra class)
    out['fly'] = bool(fl.get('fly'))                         # a flier that circles by itself (the Nectarous Dandelfly): no prey, nectar eggs knocked off by thrown Pikmin
    out['eggs'] = list(fl.get('eggs') or [])
    out['eggSlots'] = list(fl.get('eggSlots') or [])               # material slots hidden per egg (the eggs are one bone chain: HideBoneByName would hide the rest)
    out['honey'] = fl.get('honeyClass') or ''
    out['lifeP3'] = float(fl.get('lifeP3') or 0.0)                # a flier's head: Pikmin 3 life (thrown Pikmin deal their P3 attack on it)
    if out['fly'] and (len(out['eggs']) > 5 or not out['honey']):
        raise CompileError('%s: a flier has at most 5 eggs and needs float.honeyClass' % d['id'])
    if out['eggSlots'] and len(out['eggSlots']) != len(out['eggs']):
        raise CompileError('%s: float.eggSlots needs one slot per egg' % d['id'])
    tj = FW / 'work' / d['id'] / 'track.json'                            # the manubrium tip height (cm above the body origin) per frame of attack / get
    tr = (json.loads(tj.read_text()).get('tip') or {}) if tj.exists() else {}
    cl = (d.get('float') or {}).get('clips') or {}
    out['tipAttack'] = [p[2] for p in tr.get(cl.get('attack'), [])][:160]
    out['tipGet'] = [p[2] for p in tr.get(cl.get('get'), [])][:160]
    for role, row in (fl.get('sounds') or {}).items():
        if role not in FLOAT_SOUNDS:
            raise CompileError('%s: unknown float sound role %s' % (d['id'], role))
        if row not in out['sounds']:
            out['sounds'].append(row)
        out['snd'][role] = out['sounds'].index(row)
    pb = d.get('prebuilt')
    if pb:                                                   # a prebuilt model: one cooked AnimSequence per clip, clip i of the virtual atlas = asset i
        order = sorted(clips, key=lambda c: clips[c]['start'])
        if len(order) > 16:
            raise CompileError('%s: a prebuilt model has at most 16 clips' % d['id'])
        out['clipAssets'] = [pb['clips'][c] for c in order]
        out['clipStride'] = float(pb.get('stride', 200))
    if fl.get('burrow'):
        out['burrow'] = compile_burrow(d, fl['burrow'], clips, out)
    if fl.get('boss'):
        out['boss'] = compile_boss(d, fl['boss'], clips, out)
    return out


# burrowers (definition float.burrow, the Sandbelching Meerslug = Pikmin 3 enemy/arijigoku) -> FloatDef.bw (codemod/mods_src/apex_burrow_def.hpp)
BURROW_CLIPS = ('appear', 'waitB', 'sandAttack', 'sandBig', 'sandLong', 'sandEat', 'eat', 'close', 'escapeA', 'escapeB', 'flick', 'chanceA', 'chanceB',
                'chanceLoop', 'chanceEnd', 'landing', 'die', 'carry', 'opCry')
BURROW_LOOP = {'waitB', 'sandEat', 'chanceLoop', 'carry'}
BURROW_NUM = ('fireSand', 'fireBig', 'fireLong', 'longLoop0', 'longLoop1', 'eatClose', 'eatSwallow', 'eatEscape', 'eatOpen', 'closeShut', 'closeSwallow',
              'flickOn', 'flickOff', 'chanceEndHead', 'chanceEndBody0', 'chanceEndBody1', 'escapeATrace', 'escapeBTrace', 'escapeAEnd', 'escapeBEnd', 'sandWarpNum', 'sandWarpMinH', 'sandWarpMaxH', 'sandWarpMinR', 'sandWarpMaxR', 'sandLengthX', 'sandLengthY', 'demoWarp1', 'demoWarp2', 'demoWarp3', 'demoWarpWait', 'phase2', 'phase3',
              'wMiniHill1', 'wMortar1', 'wAssault2', 'wHill2', 'wMortar2', 'wCheat2', 'wAssault3', 'wHill3', 'wMortar3', 'wCheat3', 'wPrison3',
              'hellInterval', 'hellProb', 'hillBonus', 'goSpeed', 'turnDeg', 'attackTurnDeg', 'slack', 'chaseSlack', 'prowlAngle', 'innerRate', 'territory',
              'spiralVel', 'spiralAcc', 'spiralRVel', 'spiralRAcc', 'waitMin', 'waitMax', 'prowlMin', 'prowlMax', 'attackMin', 'attackMax', 'noTarget',
              'snipeTMin', 'snipeTMax', 'chanceTMin', 'chanceTMax', 'prepMin', 'prepMax', 'restMin', 'restMax', 'assaultFact', 'foretasteWait',
              'attackRadius', 'attackHalf', 'playerRadius', 'fullPik', 'swallowPik', 'swallowTime', 'appearTime', 'reload', 'load', 'gatlingLoad',
              'ballSmall', 'ballNormal', 'ballBig', 'ballRnd', 'snipeMinMini', 'snipeMaxMini', 'snipeMin', 'snipeMax', 'snipeAngle', 'cannonRatio',
              'gatlingRatio', 'launchAng', 'ballMax', 'flickStick', 'distFactor', 'chanceSum', 'chanceDelta', 'chanceMaxDmg', 'chanceLvUp', 'chanceVelA',
              'chanceVelS', 'airFric', 'decay', 'chanceDmgRatio', 'offAttack', 'offSnipe', 'offHide', 'offChance', 'offLaunch', 'prisonNum',
              'prisonInterval', 'prisonIncR', 'smooth', 'rapidSmooth', 'slipAppear', 'slipDecay', 'baseRadius', 'bankDelay', 'snipeDiveFactor',
              'trailStep', 'rootLift', 'levelSpd', 'directBury', 'warpBury', 'warpBuryR', 'slipAccel', 'slipMax', 'ballHitR', 'ballPlayerDamage', 'ballGravity', 'ballMouthUp', 'ballMouthFwd', 'ballBreakR', 'ballSmooth', 'ballBaseR', 'attackLift',
              'fxDigScale', 'fxDownScale', 'fxTrailScale', 'fxBallScale', 'wakeRadius')
BURROW_ARR = ('goFactor', 'turnFactor', 'warpFactor', 'chanceFactor')
BURROW_SHAPES = ('bank', 'dive', 'miniHill', 'hill', 'mortar', 'hell', 'prison', 'ball')
BURROW_STR = ('ballClass', 'ballClassSmall', 'ballClassBig', 'fxDig', 'fxDown', 'fxTrail', 'fxBall')
BURROW_SOUNDS = ('appear', 'sand', 'sandBig', 'preSand', 'preSandBig', 'voSand', 'voSandBig', 'eat', 'close', 'chew', 'escape', 'flick', 'landing', 'move',
                 'moveUp', 'sink', 'sinkBig', 'sinkCone', 'sinkConeBig', 'upheave', 'upheaveBig', 'caveIn', 'suck', 'suckBig', 'chanceSink', 'down',
                 'damage', 'opCry', 'die', 'die2', 'rumble', 'chanceLoop')


def compile_burrow(d, bw, clips, out):
    """float.burrow -> C++ lines setting f.bw (the Meerslug's Pikmin 3 numbers, clips, terrain shapes, sound rows)"""
    L = ['    f.burrow = true;']
    cl = bw.get('clips') or {}
    for role in BURROW_CLIPS:
        cn = cl.get(role)
        if cn not in clips:
            raise CompileError('%s: burrow clip %s = "%s" is not in the atlas (%s)' % (d['id'], role, cn, ', '.join(clips)))
        L.append('    f.bw.%s = PlantClip{%.1ff, %.1ff, %d, 0.0f};' % (role, float(clips[cn]['start']), float(clips[cn]['end']), 1 if role in BURROW_LOOP else 0))
    num = bw.get('num') or {}
    bad = [k for k in num if k not in BURROW_NUM]
    if bad:
        raise CompileError('%s: unknown burrow numbers %s' % (d['id'], bad))
    L.append('   ' + ''.join(' f.bw.%s = %sf;' % (k, repr(float(v))) for k, v in num.items()))
    for k, v in (bw.get('phases') or {}).items():          # per-phase factors: {"1": .., "2": .., "3": ..}
        if k not in BURROW_ARR or sorted(v) != ['1', '2', '3']:
            raise CompileError('%s: burrow phases.%s must be one of %s with the keys 1, 2, 3' % (d['id'], k, BURROW_ARR))
        L.append('    ' + ' '.join('f.bw.%s[%d] = %sf;' % (k, i, repr(float(v[str(i + 1)]))) for i in range(3)))
    for k, sh in (bw.get('terrain') or {}).items():          # {"foretaste": {h, spdH, r, spdR}, "warp": {...}, "imprint": {...}, "slip": f}
        if k not in BURROW_SHAPES:
            raise CompileError('%s: unknown burrow terrain shape %s' % (d['id'], k))
        st = [[sh[g]['h'], sh[g]['spdH'], sh[g]['r'], sh[g]['spdR']] for g in ('foretaste', 'warp', 'imprint') if g in sh]
        if not 1 <= len(st) <= 3:
            raise CompileError('%s: terrain %s needs 1..3 of foretaste / warp / imprint' % (d['id'], k))
        L.append('    f.bw.%s.n = %d; f.bw.%s.slip = %sf;%s' % (k, len(st), k, repr(float(sh.get('slip', 0.0))),
                 ''.join(' f.bw.%s.ph[%d] = WarpPhase{%sf, %sf, %sf, %sf};' % ((k, i) + tuple(repr(float(x)) for x in q)) for i, q in enumerate(st))))
        if sh.get('mode') is not None:                       # its blend (Pikmin 3 warper +4: 1 = bank / dive / prison)
            if int(sh['mode']) not in (0, 1):
                raise CompileError('%s: terrain %s mode must be 0 or 1' % (d['id'], k))
            L.append('    f.bw.%s.mode = %d;' % (k, int(sh['mode'])))
        prof = sh.get('profile')                             # its height profile, centre -> rim, evenly spaced (Pikmin 3 mMortarSpline / mPrisonSpline)
        if prof is not None:
            if not (2 <= len(prof) <= 64) or any(not (-0.01 <= float(v) <= 1.01) for v in prof):
                raise CompileError('%s: terrain %s profile needs 2..64 values in 0..1' % (d['id'], k))
            L.append('    { static const float prof[%d] = {%s}; f.bw.%s.prof = prof; f.bw.%s.nprof = %d; }' % (len(prof), ', '.join('%sf' % repr(float(v)) for v in prof), k, k, len(prof)))
    for k, v in (bw.get('strings') or {}).items():
        if k not in BURROW_STR:
            raise CompileError('%s: unknown burrow string %s' % (d['id'], k))
        L.append('    f.bw.%s = "%s";' % (k, v))
    for role, row in (bw.get('sounds') or {}).items():
        if role not in BURROW_SOUNDS:
            raise CompileError('%s: unknown burrow sound role %s' % (d['id'], role))
        if row not in out['sounds']:
            if len(out['sounds']) >= 32:
                raise CompileError('%s: more than 32 sound rows' % d['id'])
            out['sounds'].append(row)
        L.append('    f.bw.s%s = %d;' % (role[0].upper() + role[1:], out['sounds'].index(row)))
    return L


# own-AI bosses (definition float.boss) -> FloatDef.boss + FloatDef.mk (codemod/mods_src/apex_mukade_def.hpp); kind mawdad = 1 (apex_mukade.hpp)
BOSS_KINDS = {'mawdad': 1, 'mireclops': 2, 'maestro': 3, 'wraith': 4, 'dirigibug': 5}
# the Careening Dirigibug (boss 5, Pikmin 2 BombSarai, codemod/mods_src/apex_sarai_def.hpp SaraiDef)
SARAI_CLIPS = ('dead', 'fall', 'flick', 'bflick', 'struggle', 'release', 'run', 'brun', 'supply', 'takeoff1', 'takeoff2', 'carry', 'wait', 'bwait')
SARAI_LOOP = ('run', 'brun', 'carry', 'wait', 'bwait')
SARAI_NUM = ('flightHeight', 'transitHeight', 'pitchRate', 'pitchAmp', 'freeRise', 'ladenRise', 'freeFlick', 'ladenFlick', 'struggleTime', 'moveSpeed',
             'turnFactor', 'maxTurn', 'territory', 'homeRadius', 'sight', 'viewAngle', 'attackRange', 'attackAngle', 'attackRadius', 'shakeKnock',
             'bombCarryMax', 'fallEnd', 'fallMax', 'fastRise', 'gravity', 'takeoff1Rise', 'takeoff2Rise', 'releaseAt', 'fallDropAt', 'flickAt', 'bflickAt',
             'rootLift', 'clawX', 'clawY', 'clawZ')
SARAI_SOUNDS = ('dead', 'fall', 'flick', 'supply', 'release', 'air', 'takeoff')
SARAI_STR = ('bombClass', 'clawBone')
BOSS_CLIPS = {'mawdad': ('wait', 'walk', 'run', 'notice', 'catchOpen', 'catch', 'eat', 'eatWait', 'damageF', 'damageC', 'damageB', 'crack', 'look', 'cry', 'die', 'carry')}
BOSS_LOOP = {'wait', 'walk', 'run', 'eatWait', 'carry'}
BOSS_CLIP_FIELD = {'catch': 'catchClip'}
MUKADE_NUM = ('prowlSpeedMin', 'prowlSpeedMax', 'prowlTMin', 'prowlTMax', 'prowlDirK', 'escapeDirK', 'arrive', 'prowlRadius', 'chargeVel', 'chargePush', 'chargeArrive',
              'chargeFlick', 'chargeEnd', 'driveVel', 'drivePush', 'driveArrive', 'driveTMin', 'driveTMax', 'driveR', 'driveHalfW', 'driveRot', 'driveApproach',
              'driveCenMin', 'driveCenMax', 'escapeVel', 'escapeTMin', 'escapeTMax', 'escapeT2Min', 'escapeT2Max', 'walkAnimK', 'waitTMin', 'waitTMax', 'waitEscTMin',
              'waitEscTMax', 'unnoticeTMin', 'unnoticeTMax', 'unnotice2TMin', 'unnotice2TMax', 'noticeR', 'noticeHalfH', 'noticeAng', 'noticeSafe', 'noticeGndLen',
              'noticeGndHalfW', 'catchR', 'catchOpenHalf', 'catchCloseHalf', 'catchFwd', 'catchUp', 'headFwd', 'headUp', 'eatTries', 'eatPlayerDamage', 'eatRest',
              'shakeTime', 'struggleN', 'shakeCount', 'shakePower', 'flickPower', 'catchClose', 'eatBite', 'eatChew', 'eatEnd', 'damageAt', 'rootLift', 'bodyLen',
              'turnMax', 'lifeScale', 'wakeRadius', 'fxScale', 'wallR', 'wallHalfH', 'wallLow', 'wallHigh', 'wallAng', 'chipFallR', 'wallMinH',
              'wallStruggleN')
MUKADE_SOUNDS = ('walk', 'walkBody', 'notice', 'roar', 'roarLong', 'look', 'nipStart', 'nip', 'nipFalse', 'nipPre', 'eat', 'eatFast', 'damage', 'voDamage',
                 'voDamageBig', 'crack', 'break', 'umeki', 'die', 'voDead', 'deadBoss', 'rumble', 'drive', 'caveIn')
MUKADE_STR = ('fxBreak', 'fxCrack')


SHIMA_CLIPS = ('wait', 'walk', 'walkFast', 'turnL', 'turnR', 'eatF', 'eatL', 'eatR', 'eat360', 'spit', 'press', 'damageB', 'damageL', 'damageR', 'breakA', 'breakB',
               'flickLand', 'standup', 'dead', 'wakeup')
SHIMA_LOOP = {'wait', 'walk', 'walkFast'}
SHIMA_NUM = ('walkSpeed', 'fastSpeed', 'walkTurnDeg', 'turnDeg', 'turnStart', 'turnThresh', 'arrive', 'turnClipDeg', 'footLife', 'standupLimit', 'forcedStandup', 'reactK',
             'pressStartR', 'pressR', 'pressAt', 'pressMin', 'stompR', 'stompFootR', 'lickStartR', 'lickR', 'lickFrom', 'lickTo', 'lick360From', 'lick360To', 'landHits',
             'waitLoops', 'fastAfter', 'bodyR', 'roomR', 'lifeScale', 'wakeRadius', 'rootLift', 'clingN', 'clingT', 'stompUpH', 'stompDownH', 'footDentH', 'footDentSpd', 'footDentR', 'footRimH', 'footRimSpd', 'footRimR', 'footDentOfs', 'bodyDentH', 'bodyDentSpd', 'bodyDentR',
             'bodyRimH', 'bodyRimSpd', 'bodyRimR')
SHIMA_SOUNDS = ('walk', 'footUp', 'press', 'prePress', 'bodyUp', 'lick', 'lick360', 'lickEnd', 'preLick', 'damage', 'damageShort', 'roar', 'roarFast', 'dead', 'deadTongue',
                'wheezed', 'cover', 'creak', 'wake', 'rumble')


def compile_shima(d, bs, clips, out, L):
    cl = bs.get('clips') or {}
    for role in SHIMA_CLIPS:
        cn = cl.get(role)
        if cn not in clips:
            raise CompileError('%s: boss clip %s = "%s" is not in the atlas (%s)' % (d['id'], role, cn, ', '.join(sorted(clips))))
        L.append('    f.sd.%s = PlantClip{%.1ff, %.1ff, %d, 0.0f};' % (role, float(clips[cn]['start']), float(clips[cn]['end']), 1 if role in SHIMA_LOOP else 0))
    num = bs.get('num') or {}
    bad = [k for k in num if k not in SHIMA_NUM]
    if bad:
        raise CompileError('%s: unknown boss numbers %s' % (d['id'], bad))
    L.append('   ' + ''.join(' f.sd.%s = %sf;' % (k, repr(float(v))) for k, v in num.items()))
    feet = bs.get('feet') or []
    if len(feet) != 3 or any(not 1 <= len(x['spheres']) <= 4 for x in feet):
        raise CompileError('%s: three feet of 1..4 spheres' % d['id'])
    for i, ft in enumerate(feet):
        L.append('    f.sd.feet[%d].name = "%s"; f.sd.feet[%d].nSph = %d;%s' % (i, ft['name'], i, len(ft['spheres']), ''.join(' f.sd.feet[%d].sph[%d] = "%s";' % (i, k, x) for k, x in enumerate(ft['spheres']))))
    L.append('    f.sd.nFeet = 3;')
    fr = bs.get('fruit') or []
    if len(fr) > 8:
        raise CompileError('%s: at most 8 fruit spheres' % d['id'])
    L.append('    f.sd.nFruit = %d;%s f.sd.tongue = "%s";' % (len(fr), ''.join(' f.sd.fruit[%d] = "%s";' % (i, x) for i, x in enumerate(fr)), bs.get('tongue', '')))
    push = bs.get('push') or []
    if len(push) > 16:
        raise CompileError('%s: at most 16 push spheres' % d['id'])
    L.append('    f.sd.nPush = %d;%s' % (len(push), ''.join(' f.sd.push[%d] = "%s"; f.sd.pushR[%d] = %sf;' % (i, x['comp'], i, repr(float(x['radius']))) for i, x in enumerate(push))))
    ch = bs.get('corpseHide') or []
    if len(ch) > 48:
        raise CompileError('%s: at most 48 corpse slots to hide' % d['id'])
    L.append('    f.sd.nCorpseHide = %d;%s' % (len(ch), ''.join(' f.sd.corpseHide[%d] = "%s";' % (i, x) for i, x in enumerate(ch))))
    for role, row in (bs.get('sounds') or {}).items():
        if role not in SHIMA_SOUNDS:
            raise CompileError('%s: unknown boss sound role %s' % (d['id'], role))
        if row not in out['sounds']:
            if len(out['sounds']) >= 32:
                raise CompileError('%s: more than 32 sound rows' % d['id'])
            out['sounds'].append(row)
        L.append('    f.sd.s%s = %d;' % (role[0].upper() + role[1:], out['sounds'].index(row)))
    return L


MURE_CLIPS = ('move', 'play', 'playDamage', 'playFlick', 'damage', 'damageDown', 'escape', 'flick', 'laugh', 'takeOff', 'carry')
MURE_LOOP = {'move', 'play', 'damageDown', 'carry'}
MURE_NUM = ('flyOfsY', 'swiftness', 'fallingSwiftness', 'moveSpeed', 'keepDist', 'territory', 'stickToFall', 'betweenFlicks', 'beforeFalling', 'struggleLoops',
            'maxDamageDown', 'recoverHeight', 'flickAt', 'lifeScale', 'wakeRadius', 'flockOfsY', 'circleRad', 'circleRot', 'unitHitR', 'unitKillR', 'unitSpeed', 'refill',
            'chaAim', 'chaFire', 'chaVel', 'cycRadA', 'cycHeight', 'cycFrmA', 'cycFrmD', 'cycFrmE', 'cycRot', 'tanCols', 'tanWidth', 'tanVel', 'tanFrmA', 'tanFrmD',
            'playLoops', 'rootLift', 'arrFrmA', 'arrFrmAa', 'arrFrmB', 'arrFrmC', 'arrOfsZ', 'arrBouWid', 'arrBouLen', 'arrHeadWid', 'arrHeadLen', 'arrVel',
            'vorBaseRad', 'vorRadAdd', 'vorRadPerR', 'vorHeiPerU', 'vorFrm', 'vorTurns', 'dinFrmTotal', 'dinFrmSwallow', 'dinRadInn', 'dinRadMid', 'dinRadOut',
            'dinRotInn', 'dinRotOut', 'dinBaseH', 'dinInnOfsY', 'dinBegLS', 'dinEndLS', 'dinMov')
MURE_SOUNDS = ('harp1', 'harp2', 'harp3', 'harp4', 'harp5', 'fly', 'move', 'bukaMove', 'dead', 'voice', 'kill', 'stub', 'ghost')


WRAITH_CLIPS = ('wait', 'walk', 'notice', 'see', 'needle', 'attackFly', 'catch', 'eat', 'discharge', 'discharge3', 'down', 'flick', 'flyStart', 'flyWait', 'flyEnd',
                'change', 'in', 'death')
WRAITH_LOOP = {'wait', 'walk', 'flyWait'}
WRAITH_NUM = ('prowlSpeed', 'chaseSpeed', 'turnDeg', 'prowlMin', 'prowlMax', 'territory', 'chaseR', 'searchR', 'attackMinR', 'attackMaxR', 'attackCondPik', 'flyCondPik',
              'flyOfsY', 'flyAttacks', 'fallHits', 'vomitVel', 'blobWalk', 'escapeStick', 'waitMin', 'waitMax', 'walkAnimK', 'lifeScale', 'wakeRadius', 'rootLift',
              'playerRadius', 'needleAt', 'needleFwd', 'needleR', 'catchAt', 'catchFwd', 'catchR', 'eatAt', 'eatFwd', 'eatR', 'flyDiveFrom', 'flyDiveTo', 'flyDiveR',
              'dischargeAt', 'dischargeFwd', 'dischargeR', 'flickAt1', 'flickAt2', 'flyRiseAt', 'flyLandAt', 'downHold', 'blobHeal', 'blobKillR')
WRAITH_SOUNDS = ('notice', 'attack', 'catch', 'eat', 'discharge', 'down', 'damage', 'fly', 'flick', 'dead', 'dead2', 'change', 'in', 'metal', 'suck')


def compile_wraith(d, bs, clips, out, L):
    cl = bs.get('clips') or {}
    for role in WRAITH_CLIPS:
        cn = cl.get(role)
        if cn not in clips:
            raise CompileError('%s: boss clip %s = "%s" is not in the atlas (%s)' % (d['id'], role, cn, ', '.join(sorted(clips))))
        L.append('    f.wd.%s = PlantClip{%.1ff, %.1ff, %d, 0.0f};' % ({'catch': 'catchClip'}.get(role, role), float(clips[cn]['start']), float(clips[cn]['end']), 1 if role in WRAITH_LOOP else 0))
    num = bs.get('num') or {}
    bad = [k for k in num if k not in WRAITH_NUM]
    if bad:
        raise CompileError('%s: unknown boss numbers %s' % (d['id'], bad))
    L.append('   ' + ''.join(' f.wd.%s = %sf;' % (k, repr(float(v))) for k, v in num.items()))
    compile_units(d, bs, L)
    for role, row in (bs.get('sounds') or {}).items():
        if role not in WRAITH_SOUNDS:
            raise CompileError('%s: unknown boss sound role %s' % (d['id'], role))
        if row not in out['sounds']:
            if len(out['sounds']) >= 32:
                raise CompileError('%s: more than 32 sound rows' % d['id'])
            out['sounds'].append(row)
        L.append('    f.wd.s%s = %d;' % (role[0].upper() + role[1:], out['sounds'].index(row)))
    return L


def compile_units(d, bs, L):
    """swarm units of a boss (FloatDef.unitClass / unitHide / selfHide)"""
    L.append('    f.unitClass = "%s";' % (bs.get('unitClass') or ''))
    hide = bs.get('unitHide') or []
    if len(hide) > 16:
        raise CompileError('%s: at most 16 unit slots to hide' % d['id'])
    L.append('    f.nUnitHide = %d;%s f.selfHide = "%s";' % (len(hide), ''.join(' f.unitHide[%d] = "%s";' % (i, x) for i, x in enumerate(hide)), bs.get('selfHide', '')))


def compile_mure(d, bs, clips, out, L):
    cl = bs.get('clips') or {}
    for role in MURE_CLIPS:
        cn = cl.get(role)
        if cn not in clips:
            raise CompileError('%s: boss clip %s = "%s" is not in the atlas (%s)' % (d['id'], role, cn, ', '.join(sorted(clips))))
        L.append('    f.ud.%s = PlantClip{%.1ff, %.1ff, %d, 0.0f};' % (role, float(clips[cn]['start']), float(clips[cn]['end']), 1 if role in MURE_LOOP else 0))
    num = bs.get('num') or {}
    bad = [k for k in num if k not in MURE_NUM + ('cycRadD',)]
    if bad:
        raise CompileError('%s: unknown boss numbers %s' % (d['id'], bad))
    L.append('   ' + ''.join(' f.ud.%s = %sf;' % (k, repr(float(v))) for k, v in num.items() if k != 'cycRadD'))
    if 'cycRadD' in num:
        L.append('   ' + ''.join(' f.ud.cycRadD[%d] = %sf;' % (i, repr(float(v))) for i, v in enumerate(num['cycRadD'][:4])))
    compile_units(d, bs, L)
    for role, row in (bs.get('sounds') or {}).items():
        if role not in MURE_SOUNDS:
            raise CompileError('%s: unknown boss sound role %s' % (d['id'], role))
        if row not in out['sounds']:
            if len(out['sounds']) >= 32:
                raise CompileError('%s: more than 32 sound rows' % d['id'])
            out['sounds'].append(row)
        fld = ('sHarp[%d]' % (int(role[-1]) - 1)) if role.startswith('harp') else 's%s' % (role[0].upper() + role[1:])
        L.append('    f.ud.%s = %d;' % (fld, out['sounds'].index(row)))
    return L


def compile_sarai(d, bs, clips, out, L):
    cl = bs.get('clips') or {}
    for role in SARAI_CLIPS:
        cn = cl.get(role)
        if cn not in clips:
            raise CompileError('%s: boss clip %s = "%s" is not in the atlas (%s)' % (d['id'], role, cn, ', '.join(sorted(clips))))
        L.append('    f.sa.%s = PlantClip{%.1ff, %.1ff, %d, 0.0f};' % (role, float(clips[cn]['start']), float(clips[cn]['end']), 1 if role in SARAI_LOOP else 0))
    num = bs.get('num') or {}
    bad = [k for k in num if k not in SARAI_NUM]
    if bad:
        raise CompileError('%s: unknown boss numbers %s' % (d['id'], bad))
    L.append('   ' + ''.join(' f.sa.%s = %sf;' % (k, repr(float(v))) for k, v in num.items()))
    for k, v in (bs.get('strings') or {}).items():
        if k not in SARAI_STR:
            raise CompileError('%s: unknown boss string %s' % (d['id'], k))
        L.append('    f.sa.%s = "%s";' % (k, v))
    for role, row in (bs.get('sounds') or {}).items():
        if role not in SARAI_SOUNDS:
            raise CompileError('%s: unknown boss sound role %s' % (d['id'], role))
        if row not in out['sounds']:
            if len(out['sounds']) >= 32:
                raise CompileError('%s: more than 32 sound rows' % d['id'])
            out['sounds'].append(row)
        L.append('    f.sa.s%s = %d;' % (role[0].upper() + role[1:], out['sounds'].index(row)))
    return L


def compile_boss(d, bs, clips, out):
    """float.boss -> C++ lines setting f.boss / f.mk (an own-AI boss: Pikmin 3 numbers, clips, bent clip copies, crystal plates, body push spheres, sound rows)"""
    kind = bs.get('kind')
    if kind not in BOSS_KINDS:
        raise CompileError('%s: unknown boss kind %s (%s)' % (d['id'], kind, ', '.join(BOSS_KINDS)))
    L = ['    f.boss = %d; f.modelYaw = %sf;' % (BOSS_KINDS[kind], repr(float(bs.get('modelYaw', -90.0))))]
    if kind == 'dirigibug':
        return compile_sarai(d, bs, clips, out, L)
    if kind == 'mireclops':
        return compile_shima(d, bs, clips, out, L)
    if kind == 'maestro':
        return compile_mure(d, bs, clips, out, L)
    if kind == 'wraith':
        return compile_wraith(d, bs, clips, out, L)
    cl = bs.get('clips') or {}
    def clip(cn, role):
        if cn not in clips:
            raise CompileError('%s: boss clip %s = "%s" is not in the atlas (%s)' % (d['id'], role, cn, ', '.join(sorted(clips))))
        return 'PlantClip{%.1ff, %.1ff, %d, 0.0f}' % (float(clips[cn]['start']), float(clips[cn]['end']), 1 if role in BOSS_LOOP else 0)
    for role in BOSS_CLIPS[kind]:
        L.append('    f.mk.%s = %s;' % (BOSS_CLIP_FIELD.get(role, role), clip(cl.get(role), role)))
    bend = bs.get('bend') or {}
    lv = list(bend.get('levels') or [])
    if len(lv) > 8:
        raise CompileError('%s: at most 8 bend levels' % d['id'])
    for i, c in enumerate(lv):
        L.append('    f.mk.bend[%d] = %sf; f.mk.walkB[%d] = %s; f.mk.runB[%d] = %s;' % (i, repr(float(c)), i, clip('%s__b%d' % (bend['walk'], i), 'walk'), i, clip('%s__b%d' % (bend['run'], i), 'run')))
    L.append('    f.mk.nBend = %d;' % len(lv))
    num = bs.get('num') or {}
    bad = [k for k in num if k not in MUKADE_NUM]
    if bad:
        raise CompileError('%s: unknown boss numbers %s' % (d['id'], bad))
    L.append('   ' + ''.join(' f.mk.%s = %sf;' % (k, repr(float(v))) for k, v in num.items()))
    for k, v in (bs.get('strings') or {}).items():
        if k not in MUKADE_STR:
            raise CompileError('%s: unknown boss string %s' % (d['id'], k))
        L.append('    f.mk.%s = "%s";' % (k, v))
    pls = bs.get('plates') or []
    if len(pls) > 12:
        raise CompileError('%s: at most 12 plates' % d['id'])
    for i, pl in enumerate(pls):
        sp, lvl, stg = pl.get('spheres') or [], pl.get('levels') or [], pl.get('stages') or []
        if not sp or len(sp) > 4 or len(lvl) > 5 or len(stg) > 6 or any(len(x) > 2 for x in stg):
            raise CompileError('%s: plate %s needs 1..4 spheres, <= 5 levels, <= 6 stages of <= 2 slots' % (d['id'], pl.get('name')))
        L.append('    { BossPlate& p = f.mk.plates[%d]; p.name = "%s"; p.rockHits = %sf; p.bombHits = %sf; p.nSph = %d; p.nLevels = %d;%s%s%s }' % (
            i, pl['name'], repr(float(pl['rockHits'])), repr(float(pl['bombHits'])), len(sp), len(lvl),
            ''.join(' p.sph[%d] = "%s";' % (k, x) for k, x in enumerate(sp)), ''.join(' p.levels[%d] = %sf;' % (k, repr(float(x))) for k, x in enumerate(lvl)),
            ''.join(' p.nStage[%d] = %d;%s' % (k, len(st), ''.join(' p.stage[%d][%d] = "%s";' % (k, j, x) for j, x in enumerate(st))) for k, st in enumerate(stg))))
    L.append('    f.mk.nPlates = %d;' % len(pls))
    push = bs.get('push') or []
    if len(push) > 12:
        raise CompileError('%s: at most 12 push spheres' % d['id'])
    L.append('    f.mk.nPush = %d;%s' % (len(push), ''.join(' f.mk.push[%d] = "%s"; f.mk.pushR[%d] = %sf;' % (i, x['comp'], i, repr(float(x['radius']))) for i, x in enumerate(push))))
    for role, row in (bs.get('sounds') or {}).items():
        if role not in MUKADE_SOUNDS:
            raise CompileError('%s: unknown boss sound role %s' % (d['id'], role))
        if row not in out['sounds']:
            if len(out['sounds']) >= 32:
                raise CompileError('%s: more than 32 sound rows' % d['id'])
            out['sounds'].append(row)
        L.append('    f.mk.s%s = %d;' % (role[0].upper() + role[1:], out['sounds'].index(row)))
    return L


WALK_CLIPS = ('stand', 'walk', 'away', 'awayEnd', 'surprise', 'eat', 'eatMiss', 'swallow', 'dead', 'deadPress')
WALK_LOOP = {'stand', 'walk', 'away'}
CAVE_MAPS = FW.parent / 'work/legacy111/Carrot4/Content/Carrot4/Maps/Madori/Cave'
LIGHT_SOURCES = {'movable': 1, 'stationary': 2, 'static': 4, 'glow': 8, 'directional': 16, 'bulb': 32, 'glowball': 64}


def compile_walker(d, clips):
    """a walker puppet (definition `walk` section, e.g. the Phosbat = Pikmin 3 enemy/kokagami on the Dwarf Bulborb) -> WalkDef"""
    wk = d['walk']
    cl = wk.get('clips') or {}
    if d['host']['class'] != '/Game/Carrot4/Placeables/Teki/GKochappy.GKochappy_C':
        raise CompileError('%s: walker host %s is not a walker host of the runtime (only GKochappy)' % (d['id'], d['host']['class']))
    if not d.get('puppet'):
        raise CompileError('%s: a walker is always a puppet ("puppet": true)' % d['id'])
    out = {'name': d['id'], 'title': d.get('name') or d['id'], 'clips': {}, 'num': {}}
    for role in WALK_CLIPS:
        cn = cl.get(role)
        if cn not in clips:
            raise CompileError('%s: walk clip %s = "%s" is not in the atlas (%s)' % (d['id'], role, cn, ', '.join(clips)))
        out['clips'][role] = (float(clips[cn]['start']), float(clips[cn]['end']), 1 if role in WALK_LOOP else 0)
    out['cid'] = ('TEKP4' + re.sub(r'[^A-Za-z0-9]', '', d['id']).upper())[:24]
    out['caveOnly'] = bool((d.get('habitat') or {}).get('caveOnly', False))
    lt = d.get('light') or {}
    out['light'] = bool(lt)
    for k_def, k_rt in (('damage', 'lightDamage'), ('intervalFrames', 'lightFrames'), ('intervalRnd', 'lightFramesRnd'), ('threshold', 'lightThreshold'),
                        ('maxLevel', 'lightMaxLevel'), ('escapeSpeed', 'escapeSpeed'), ('escapeAngle', 'escapeAngle'), ('escapeFrames', 'escapeFrames'),
                        ('calmFrames', 'calmFrames'), ('glowRadius', 'glowRadius'), ('ballRadius', 'ballRadius'), ('scanSec', 'lightScanSec'), ('maxRadius', 'lightMaxRadius')):
        if k_def in lt:
            out['num'][k_rt] = float(lt[k_def])
    if 'walkSpeed' in wk:
        out['num']['walkSpeed'] = float(wk['walkSpeed'])
    bad = [x for x in lt.get('sources', []) if x not in LIGHT_SOURCES]
    if bad:
        raise CompileError('%s: unknown light sources %s (known: %s)' % (d['id'], bad, ', '.join(LIGHT_SOURCES)))
    out['sources'] = sum(LIGHT_SOURCES[x] for x in lt.get('sources', ['movable', 'stationary', 'glow']))
    out['bulbClass'] = lt.get('bulbClass', 'PhosbatBulb_C')
    out['ballClass'] = lt.get('ballClass', 'GPhotonBall_C')
    ey = d.get('eyelid') or {}
    out['lidSlot'] = ey.get('closedSlot') or ''
    out['lid'] = {}
    if ey:
        mf = FW / 'work' / d['id'] / 'matanims.json'
        if not mf.exists():
            raise CompileError('%s: eyelid needs work/%s/matanims.json (run the pipeline: p3source dumps the material animations)' % (d['id'], d['id']))
        ma = json.loads(mf.read_text())
        for i, role in enumerate(WALK_CLIPS):
            src = (ey.get('curves') or {}).get(role, cl.get(role) + '_fts')
            cv = lid_curve(ma, src, clips[cl[role]]['end'] - clips[cl[role]]['start'])
            if cv:
                out['lid'][i] = cv
        out['blink'] = lid_curve(ma, ey.get('blink', 'blink_fts'))[:16]
        if not out['blink']:
            raise CompileError('%s: no blink curve %s in matanims.json' % (d['id'], ey.get('blink', 'blink_fts')))
        out['num']['blinkFrames'] = float(ey.get('blinkFrames', 120))
    snd = wk.get('sounds') or {}
    bad = [k for k in snd if k not in ('away', 'awayVo', 'calm', 'dazzle', 'die', 'diePress', 'vanish')]
    if bad:
        raise CompileError('%s: unknown walk sound roles %s' % (d['id'], bad))
    rows = set(((d.get('audio') or {}).get('rows') or {})) | {p.stem for p in (FW / 'work/audio' / (d.get('audio') or {}).get('source', '_none_')).glob('*.wav')}
    missing = [v for v in snd.values() if v not in rows]
    if missing:
        raise CompileError('%s: walk sounds %s are not rows of the sound table' % (d['id'], missing))
    out['snd'] = snd
    fx = wk.get('effects') or {}
    out['fx'] = fx
    death = d.get('death') or {}
    out['vaporize'] = bool(death.get('vaporize'))
    out['vanishEffect'] = death.get('effect') or ''
    out['vanishScale'] = float(death.get('effectScale', 1.0))
    return out


def lid_curve(matanims, name, n=None):
    """the Pikmin 3 eyelid curve (shader param tex_mtx0 translation V, AnimDataOffset 20, cubic) of material animation `name`, sampled per frame
    -> list of 1 (closed: V <= -0.25, the skin half of the lid texture) / 0 (open)"""
    a = next((x for x in matanims if x['name'] == name), None)
    if not a:
        return []
    c = next((c for m in a['materials'] for c in m['curves'] if c['offset'] == 20), None)
    if not c:
        return []
    fr, k = c['frames'], c['keys']
    def val(f):
        i = 0
        while i + 1 < len(fr) and fr[i + 1] <= f:
            i += 1
        c0, c1, c2, c3 = k[4 * i:4 * i + 4]
        t = 0.0 if i + 1 >= len(fr) or fr[i + 1] == fr[i] else (f - fr[i]) / (fr[i + 1] - fr[i])
        return (c0 + c1 * t + c2 * t * t + c3 * t * t * t) * c.get('scale', 1)
    count = int(n if n is not None else a['frames']) + 1
    return [1 if val(f) <= -0.25 else 0 for f in range(min(count, 128))]


def cave_worlds():
    """every cave map name of the game (persistent maps and their sublevels): the runtime's cave-only check compares the actor's level / world with them"""
    return sorted({p.stem for p in CAVE_MAPS.rglob('*.umap')}) if CAVE_MAPS.exists() else []


def credit_lines(titles):
    """the credit text of this build (two plain copies + one scrambled copy in the code mod: byte i ^ (0xA5 + 7 i), checked at start)"""
    text = '%s - %s by %s' % (__import__('os').environ.get('APEX_MOD_TITLE') or 'Pikmin 4: Apex', ' / '.join(titles) or 'runtime', CREDIT_BY)     # bundles (apexfw/bundle.py) name their own mod
    key = [(ord(c) ^ (0xA5 + 7 * i)) & 0xff for i, c in enumerate(text)]
    return ['#define APEX_CREDIT "%s"' % text, '#define APEX_CREDIT_KEY {%s}' % ', '.join('0x%02x' % k for k in key)]


def compile_bulb(d):
    """a switch-linked lamp (kind 'object' with a 'bulb' section): its class name and the names of its light / filament components"""
    b = d['bulb']
    cls = (d.get('assetName') or d['id']) + '_C'
    out = {'title': d.get('name') or d['id'], 'name': d['id'], 'cls': cls}
    for k in ('light', 'glow', 'dark'):
        out[k] = (b.get('components') or {}).get(k) or {'light': 'BulbLight', 'glow': 'BulbGlow', 'dark': 'BulbFilament'}[k]
    ev = b.get('events') or {}
    out['onType'], out['offType'] = int(ev.get('on', 1)), int(ev.get('off', 2))
    return out


HAIRS = []


def compile_hair(d):
    """the Shaggy Long Legs' hair parts: collision components per part (their hits damage the part), the material slots hidden when it breaks"""
    h = d['hair']
    if len(h['parts']) > 8 or any(len(p['colls']) > 3 or len(p['hide']) > 4 for p in h['parts']):
        raise CompileError('hair: at most 8 parts, 3 collision components and 4 hidden slots each')
    cid = ('TEKP4' + ''.join(c for c in d['id'] if c.isalnum()).upper())[:24]
    return {'title': d.get('name') or d['id'], 'cid': cid, 'host': h['hostCid'], 'life': float(h['partLifeRatio']), 'parts': h['parts'], 'body': h.get('bodyHide') or [], 'legs': h.get('legColls') or [], 'legScale': float(h.get('legHitScale', 1.0)), 'legMax': float(h.get('legHitMax', 0.0))}


def hair_lines():
    q = lambda xs, n: '{%s}' % ', '.join(['"%s"' % x for x in xs] + ['nullptr'] * (n - len(xs)))
    L = ['struct HairPartDef { const char* name; const char* colls[3]; int nColls; const char* hide[4]; int nHide; };',
         'struct HairDef { const char* cid; const char* hostCid; float partLifeRatio; int nParts; HairPartDef parts[8]; const char* bodyHide[2]; int nBodyHide; const char* legColls[16]; int nLegColls; float legHitScale, legHitMax; };      // part life = ratio x the actor\'s max life in game; legColls: hits there take full damage',
         'static constexpr int kHairCount = %d;      // reskins with Pikmin 3 hair parts (Shaggy Long Legs): HageDamagumoAIComponent hooks' % len(HAIRS)]
    rows = []
    for h in HAIRS:
        parts = ', '.join('{"%s", %s, %d, %s, %d}' % (p['name'], q(p['colls'], 3), len(p['colls']), q(p['hide'], 4), len(p['hide'])) for p in h['parts'])
        rows.append('{"%s", "%s", %.4ff, %d, {%s}, %s, %d, %s, %d, %.3ff, %.3ff}' % (h['cid'], h['host'], h['life'], len(h['parts']), parts, q(h['body'], 2), len(h['body']), q(h['legs'], 16), len(h['legs']), h['legScale'], h['legMax']))
    L.append('static const HairDef kHairs[kHairCount > 0 ? kHairCount : 1] = {%s};' % (', '.join(rows) or '{}'))
    return L


def emit(compiled, plants=(), floats=(), walkers=(), bulbs=()):
    titles = [c.get('title') or c['name'] for c in compiled] + [p['title'] for p in plants] + [f['title'] for f in floats] + [w['title'] for w in walkers] + [b['title'] for b in bulbs] + [h['title'] for h in HAIRS]
    mask = (0x7 if compiled else 0) | sum(1 << HOST_INDEX['/Game/Carrot4/Placeables/WorkObjects/PullNekko/GPullNekko.GPullNekko_C'] for _ in plants[:1]) | sum(set(1 << f['host'] for f in floats)) \
           | sum(1 << HOST_INDEX['/Game/Carrot4/Placeables/Teki/GKochappy.GKochappy_C'] for _ in walkers[:1])
    caves = cave_worlds() if any(w['caveOnly'] for w in walkers) else []
    if walkers and any(w['caveOnly'] for w in walkers) and not caves:
        raise CompileError('cave-only walker, but no cave maps found under %s' % CAVE_MAPS)
    L = ['// GENERATED by apexfw/aicompile.py - do not edit.', '#pragma once', '#include "apex_vm.hpp"'] + credit_lines(titles) + ['namespace apex_graphs {', 'using namespace apex;',
         'static constexpr unsigned kHostMask = 0x%x;      // runtime kHosts to hook: bits 0-2 enemy hosts (Iwakko, Frog, BigFrog), bit 3 the pull-object host (PullNekko), bit 4 the floater host (Kurage), bit 5 the walker host (Kochappy)' % mask,
         *hair_lines(),
         'static constexpr int kFloatCount = %d;' % len(floats), 'static FloatDef kFloats[kFloatCount > 0 ? kFloatCount : 1];',
         'static constexpr int kWalkCount = %d;' % len(walkers), 'static WalkDef kWalkers[kWalkCount > 0 ? kWalkCount : 1];',
         'static constexpr int kBulbCount = %d;      // switch-linked lamps (no brain host: a hook on the switch gate\'s event handler)' % len(bulbs), 'static BulbDef kBulbs[kBulbCount > 0 ? kBulbCount : 1];',
         'static constexpr int kCaveWorldCount = %d;      // cave map names (Maps/Madori/Cave): the walkers\' cave-only check' % len(caves),
         'static const char* const kCaveWorlds[kCaveWorldCount > 0 ? kCaveWorldCount : 1] = {%s};' % (', '.join('"%s"' % c for c in caves) or '""'),
         'static constexpr int kPlantCount = %d;' % len(plants), 'static PlantDef kPlants[kPlantCount > 0 ? kPlantCount : 1];',
         'static constexpr int kCount = %d;' % len(compiled), 'static Graph kGraphs[kCount > 0 ? kCount : 1];', 'static constexpr bool kStaticPose = %s;' % ('true' if any(c.get('static_pose') for c in compiled) else 'false'), 'static const char* kNames[] = {%s};' % ', '.join('"%s"' % c['name'] for c in compiled),
         'static void Build() {']
    for gi, c in enumerate(compiled):
        g = 'kGraphs[%d]' % gi
        L.append('  { Graph& g = %s; g = Graph(); g.name = "%s"; g.fps = %.1ff;' % (g, c['name'], FPS))
        L.append('    g.nStates = %d; g.nClips = %d; g.initial = %d;' % (len(c['states']), len(c['clips']), c['initial']))
        r = c['roles']
        L.append('    g.roles = Roles{%s};' % ', '.join(str(r[k]) for k in ('walk', 'goHome', 'attack', 'attackLight', 'flickBody', 'flickShell', 'flickFoot', 'die', 'dead', 'sit')))
        cf = c['cfg']
        L.append('    g.territory = %.1ff; g.rangeInvoke = %.1ff; g.rangeChase = %.1ff; g.rangeAttack = %.1ff; g.nakedAtLifeRatio = %.3ff; g.flickCooldown = %.1ff; g.flickHits = %d;' %
                 (cf['territory'], cf['invoke'], cf['chase'], cf['attack'], cf['naked'], cf['flickCooldown'], cf['flickHits']))
        L.append('    g.damaged = %d; g.nPlates = %d;%s' % (c['damaged'], len(c['plateClips']), ''.join(' g.plateClip[%d] = %d;' % (i, v) for i, v in enumerate(c['plateClips']))))
        L.append('    g.corpseHalf = %.2ff;' % c.get('corpseHalf', 0.0))
        rt = c.get('rt')
        if rt:
            L.append('    g.rtShell = true; g.plateLife = %.2ff; g.plateRockDmg = %.3ff; g.plateLinked = %d; g.breakEffect = "%s"; g.breakEffectScale = %.3ff; g.headTree = "%s";' %
                     (rt['life'], rt['rockDmg'], rt['linked'], rt['effect'], rt['effectScale'], rt['head']))
            for i, (t, hs) in enumerate(zip(rt['trees'], rt['hide'])):
                L.append('    g.plateTree[%d] = "%s"; g.plateNHide[%d] = %d;%s' % (i, t, i, len(hs), ''.join(' g.plateHide[%d][%d] = "%s";' % (i, k, h) for k, h in enumerate(hs))))
        L.append('    g.nHide = %d;%s' % (len(c['hideSlots']), ''.join(' g.hideSlots[%d] = "%s";' % (i, n) for i, n in enumerate(c['hideSlots']))))
        L.append('    g.nSounds = %d;%s' % (len(c['sounds']), ''.join(' g.sounds[%d] = "%s";' % (i, k) for i, k in enumerate(c['sounds']))))
        L.append('   %s%s' % (''.join(' g.plateSoundOn[%d] = %d;' % (i, v) for i, v in enumerate(c['plateSoundOn'])), ''.join(' g.plateSoundOff[%d] = %d;' % (i, v) for i, v in enumerate(c['plateSoundOff']))))
        for ci, (cn, s0, s1, lp) in enumerate(c['clips']):
            L.append('    g.clips[%d] = Clip{"%s", %.1ff, %.1ff, %d};' % (ci, cn, s0, s1, lp))
        for si, (sn, clip, acts, trans) in enumerate(c['states']):
            L.append('    { State& s = g.states[%d]; s.name = "%s"; s.clip = %d; s.nActs = %d; s.nTrans = %d;' % (si, sn, clip, len(acts), len(trans)))
            for ai_, a in enumerate(acts):
                L.append('      s.acts[%d] = Act{%s, %.3ff, %.3ff, %.3ff, %.3ff, %.3ff};' % ((ai_,) + tuple(a)))
            for ti, (conds, to, st_, sp_, cp_) in enumerate(trans):
                cs = ', '.join('Cond{%s, %.1ff}' % (k, v) for k, v in conds)
                L.append('      s.trans[%d] = Trans{%d, {%s}, (s8)%s, %d, %d, %d};' % (ti, len(conds), cs, to, st_, sp_, cp_))
            L.append('    }')
        L.append('  }')
    for pi, p in enumerate(plants):
        L.append('  { PlantDef& p = kPlants[%d]; p = PlantDef(); p.name = "%s"; p.fps = %.1ff;' % (pi, p['name'], FPS))
        for role in ('wait', 'pull', 'back', 'get'):
            a, b, lp, lf = p[role]
            L.append('    p.%s = PlantClip{%.1ff, %.1ff, %d, %.1ff};' % (role, a, b, lp, lf))
        L.append('    p.lifeMax = %.3ff; p.drainPerPower = %.3ff; p.recoverAfter = %.3ff; p.lifeFrame = %.1ff;' % (p['life'], p['drain'], p['recover'], p['lifeFrame']))
        if p['items']:                                                   # its own table (the Flukeweed: every item of the game, user 2026-11-11)
            L.append('    static const PlantItem kItems%d[] = {%s};' % (pi, ', '.join('PlantItem{"%s", %.3ff, %d}' % (a, b, w) for (a, b, w) in p['items'])))
        L.append('    p.nItems = %d;%s p.maxPullers = %d; p.slotRadius = %.1ff; p.yankPerPuller = %.2ff;' % (len(p['items']), (' p.items = kItems%d;' % pi) if p['items'] else '', p['maxPullers'], p['slotRadius'], p['yankPerPuller']))
        L.append('    p.countMode = %s; p.pullLoops = %d; p.needMax = %d;' % ('true' if p.get('countMode') else 'false', p.get('pullLoops', 3), p.get('needMax', 100)))
        L.append('    p.lineLen = %.1ff; p.holdAnim = %s;' % (p.get('lineLen', 0.0), ('u"%s"' % p['holdAnim']) if p.get('holdAnim') else 'nullptr'))
        L.append('    p.hold = %s; p.workerSlot = %d; p.marker = %d; p.nLinks = %d;%s' % ('true' if p.get('hold') else 'false', p.get('workerSlot', 5), p.get('marker', 0), len(p.get('links') or []),
                 ''.join(' p.links[%d] = "%s";' % (i, x) for i, x in enumerate(p.get('links') or []))))
        L.append('    p.getFlick = %.1ff; p.getDrop = %.1ff; p.getHide = %.1ff; p.dropHeight = %.1ff; p.item = "%s";' % (p['flick'], p['drop'], p['hide'], p['dropHeight'], p['item']))
        L.append('  }')
    for fi, f in enumerate(floats):
        L.append('  { FloatDef& f = kFloats[%d]; f = FloatDef(); f.name = "%s"; f.host = %d; f.fps = %.1ff; f.puppet = %s; f.cid = "%s"; f.corpse = "%s";' % (fi, f['name'], f['host'], FPS, 'true' if f.get('puppet') else 'false', f.get('cid', ''), f.get('corpse', '')))
        if f.get('fly'):
            L.append('    f.fly = true; f.honey = "%s"; f.nEggs = %d;%s' % (f['honey'], len(f['eggs']), ''.join(' f.eggs[%d] = "%s";' % (i, e) for i, e in enumerate(f['eggs'])) + ''.join(' f.eggSlots[%d] = "%s";' % (i, e) for i, e in enumerate(f.get('eggSlots') or [])) + (' f.lifeP3 = %sf;' % repr(float(f.get('lifeP3') or 0.0)))))
        if f.get('burrow'):
            L.extend(f['burrow'])
        if f.get('boss'):
            L.extend(f['boss'])
        if f.get('clipAssets'):
            L.append('    f.nClipAssets = %d; f.clipStride = %.1ff;%s' % (len(f['clipAssets']), f['clipStride'], ''.join(' f.clipAsset[%d] = u"%s";' % (i, a) for i, a in enumerate(f['clipAssets']))))
        for key, fld in (('tipAttack', 0), ('tipGet', 1)):
            vals = f.get(key) or []
            if vals:
                L.append('    f.tipN[%d] = %d; { static const float t[] = {%s}; for (int i = 0; i < %d; i++) f.tipZ[%d][i] = t[i]; }' % (fld, len(vals), ', '.join('%.2ff' % v for v in vals), len(vals), fld))
        for role, (a, b, lp) in f['clips'].items():
            L.append('    f.%s = PlantClip{%.1ff, %.1ff, %d, 0.0f};' % (role, a, b, lp))
        L.append('   ' + ''.join(' f.%s = %.3ff;' % (k, v) for k, v in f['num'].items()))
        L.append('    f.nSounds = %d;%s' % (len(f['sounds']), ''.join(' f.sounds[%d] = "%s";' % (i, r) for i, r in enumerate(f['sounds']))))
        L.append('   ' + ''.join(' f.s%s = %d;' % (k[0].upper() + k[1:], v) for k, v in f['snd'].items()))
        L.append('  }')
    for bi, b in enumerate(bulbs):
        L.append('  { BulbDef& b = kBulbs[%d]; b = BulbDef(); b.name = "%s"; b.cls = "%s"; b.light = "%s"; b.glow = "%s"; b.dark = "%s"; b.onType = %d; b.offType = %d; }'
                 % (bi, b['name'], b['cls'], b['light'], b['glow'], b['dark'], b['onType'], b['offType']))
    for wi, w in enumerate(walkers):
        L.append('  { WalkDef& w = kWalkers[%d]; w = WalkDef(); w.name = "%s"; w.cid = "%s"; w.fps = %.1ff; w.caveOnly = %s; w.light = %s; w.lightSources = %d;' %
                 (wi, w['name'], w['cid'], FPS, 'true' if w['caveOnly'] else 'false', 'true' if w['light'] else 'false', w['sources']))
        for role, (a, b, lp) in w['clips'].items():
            L.append('    w.%s = PlantClip{%.1ff, %.1ff, %d, 0.0f};' % (role, a, b, lp))
        L.append('   ' + ''.join(' w.%s = %.3ff;' % (k, v) for k, v in w['num'].items()))
        L.append('    w.bulbClass = "%s"; w.ballClass = "%s";' % (w['bulbClass'], w['ballClass']))
        L.append('    w.vaporize = %s; w.vanishEffect = "%s"; w.vanishScale = %.3ff;' % ('true' if w['vaporize'] else 'false', w['vanishEffect'], w['vanishScale']))
        if w['lidSlot']:
            L.append('    w.lidSlot = "%s"; w.blinkN = %d; { static const u8 b[] = {%s}; for (int i = 0; i < %d; i++) w.blink[i] = b[i]; }' % (w['lidSlot'], len(w['blink']), ', '.join(map(str, w['blink'])), len(w['blink'])))
            for role, cv in sorted(w['lid'].items()):
                L.append('    w.lidN[%d] = %d; { static const u8 c[] = {%s}; for (int i = 0; i < %d; i++) w.lid[%d][i] = c[i]; }' % (role, len(cv), ', '.join(map(str, cv)), len(cv), role))
        rmap = {'away': 'sAway', 'awayVo': 'sAwayVo', 'calm': 'sCalm', 'dazzle': 'sDazzle', 'die': 'sDie', 'diePress': 'sDiePress', 'vanish': 'sVanish'}
        if w['snd']:
            L.append('   ' + ''.join(' w.%s = "%s";' % (rmap[k], v) for k, v in w['snd'].items()))
        for k, fld in (('away', 'awayEffect'), ('die', 'dieEffect')):
            e = w['fx'].get(k)
            if e:
                L.append('    w.%s = "%s"; w.%sScale = %.3ff;' % (fld, e['path'], fld, float(e.get('scale', 1.0))))
        L.append('  }')
    L.append('}')
    L.append('}  // namespace apex_graphs')
    OUT.write_text('\n'.join(L) + '\n')


def atlas_clips(eid):
    """clip table of the enemy's animation atlas: built by the pipeline (work/<id>/atlas.json) or the last Blender export"""
    for p in (FW / 'work' / eid / 'atlas.json',):
        if p.exists():
            return json.loads(p.read_text())['clips']
    raise CompileError('no atlas clip table for %s (run the pipeline first)' % eid)


def main(ids):
    ids = ids or sorted(p.name[:-len('.enemy.json')] for p in (FW / 'enemies').glob('*.enemy.json') if any(json.loads(p.read_text()).get(k) for k in ('ai', 'pull', 'float', 'walk', 'bulb', 'hair')))
    compiled, plants, floats, walkers, bulbs = [], [], [], [], []
    global HAIRS
    HAIRS = []
    for eid in ids:
        d = json.loads((FW / 'enemies' / ('%s.enemy.json' % eid)).read_text())
        if d.get('hair'):                                   # a reskin with Pikmin 3 hair parts (Shaggy Long Legs): runtime table only, no AI graph
            HAIRS.append(compile_hair(d))
            continue
        if d.get('pull'):
            plants.append(compile_plant(d, atlas_clips(eid)))
            continue
        if d.get('float'):
            floats.append(compile_float(d, atlas_clips(eid)))
            continue
        if d.get('walk'):
            walkers.append(compile_walker(d, atlas_clips(eid)))
            continue
        if d.get('bulb'):
            bulbs.append(compile_bulb(d))
            continue
        c = compile_enemy(d, atlas_clips(eid))
        c['title'] = d.get('name') or eid
        for w in c['warnings']:
            print('  warning %s: %s' % (eid, w))
        compiled.append(c)
    emit(compiled, plants, floats, walkers, bulbs)
    print('compiled %d enemy AI graph(s) + %d pull object(s) + %d floater(s) + %d walker(s) + %d bulb(s) -> %s' % (len(compiled), len(plants), len(floats), len(walkers), len(bulbs), OUT))
    return compiled


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except CompileError as e:
        print('AI COMPILE ERROR:', e)
        sys.exit(1)
