"""Behaviour contract of an Apex creature (user 2026-10-17: "think about what the enemy has to do before you make the checks").

The creature's design (DESIGN_TEMPLATE.md, section 9) lists what it DOES as `behaviors` in its definition.  Every behaviour here says what it
guarantees and which checks prove the build can do it; every check comes from something that went wrong on an earlier creature
(blueprint mistake numbers in the notes).  Three levels:
  definition_checks(d)        - the plan: the definition has every setting the behaviour needs           (run_tests.sh, every definition)
  build_checks(d, ctx)        - the built mod: class data, assets and code are there                      (verify.py after every build)
  source_checks()             - the runtime source keeps the hard-won rules                               (run_tests.sh)
usage: python3 -m apexfw.contract [--all | <id>]   (definition + source checks)"""
import json, re, sys
from pathlib import Path
_SSD = __import__('pathlib').Path(__file__).resolve().parents[3]      # the drive / folder that holds pikmin4-modkit

FW = Path(__file__).resolve().parent.parent
RUNTIME = FW.parent / 'codemod' / 'mods_src' / 'apex-ai.cpp'

# ---------------------------------------------------------------------------------------------------------------- catalogue
BEHAVIORS = {
    'puppet':         'copies a Pikmin 4 host: the host brain, AnimBP, sensors and death run unchanged; only the body (and the differences) are ours',
    'own_ai':         'runs its own state machine (the host brain is locked)',
    'flies':          'stays in the air (host flight)',
    'walks':          'walks on the ground',
    'stays':          'does not move from its spot',
    'catches_pikmin': 'catches Pikmin and holds them inside',
    'digests':        'Pikmin inside die after a set time unless freed',
    'grabber':        'catches with a visible part that reaches the ground; caught Pikmin ride it up at the same moment and speed',
    'takes_treasure': 'can take exposed treasures too',
    'hit_by_pikmin':  'can be hit and targeted by Pikmin and the leader',
    'flicks':         'shakes Pikmin off',
    'dies':           'can be killed',
    'corpse_carry':   'leaves a body that Pikmin carry',
    'bursts':         'host bursts at death (no body of its own)',
    'pull_object':    'Pikmin pull it out of the ground',
    'count_object':   'needs N Pikmin holding at once; shows "holding / N" like a carry counter',
    'holds_item':     'gives an item when it comes out',
    'no_map_icon':    'has no radar map icon',
    'sounds':         'has its own sounds',
    'piklopedia':     'has a Piklopedia entry',
    'bites_pikmin':   'bites Pikmin in front of it and swallows them (they die)',
    'no_corpse':      'leaves no body at death (vaporises / bursts): nothing to carry, nothing left on the floor',
    'light_sensitive':'is hurt by light and runs away from it (Phosbat: 5 damage every 10 +/- 2 frames, flees at 2.6x)',
    'born_from_pod':  'comes out of a pod object that keeps a set number alive',
    'lamp':           'gives light: a point light (radius, colour) the Phosbats measure; Pikmin 3 bulb look',
    'switch_linked':  'turned on / off by the game\'s own buttons with the same SwitchID (white GSwitchOnOff and the others)',
    'burrows':        'hides and moves under the ground (sand); only hittable while it is out (Meerslug)',
    'makes_terrain':  'raises / sinks the ground at runtime (Pikmin 4 press-floor height-map warpers): hills, pits, trails',
    'spits_projectiles': 'fires projectiles (actors the runtime flies) that hit Pikmin where they land',
    'powers_switch':  'hold mode: POWERED while N of one Pikmin type hold it, off when fewer; switches what its links name (Phosbat bulbs by SwitchID) - the Yellow Pikmin wire',
    'armored_plates': 'crystal plates on its body (Pikmin 3 Crystal2): only Rock Pikmin / bombs damage a plate, a broken plate opens the flesh under it (Mawdad)',
    'shakes_off':     'shakes clinging Pikmin off (own AI: StartFlick when enough cling or they cling long enough)',
}


def infer(d):
    """behaviours of a definition that has no explicit list (the creatures made before the contract)"""
    b = set(d.get('behaviors') or [])
    if b:
        return b
    fl, pl = d.get('float') or {}, d.get('pull') or {}
    if d.get('puppet'): b.add('puppet')
    if (d.get('ai') or {}).get('states'): b |= {'own_ai', 'walks', 'hit_by_pikmin', 'dies'}
    if fl: b |= {'flies', 'catches_pikmin', 'hit_by_pikmin', 'dies'}
    if d.get('walk'): b |= {'walks', 'hit_by_pikmin', 'dies'}
    if fl.get('corpseClass') or d.get('carcassPose'): b.add('corpse_carry')
    if d.get('puppet') and fl: b.add('bursts')
    if any(o.get('path', [])[-1:] == ['DoSwallowTime'] or o.get('name') == 'DoSwallowTime' for o in d.get('classEdits') or []): b.add('digests')
    if d.get('trackBones'): b.add('grabber')
    if pl: b |= {'pull_object', 'stays', 'holds_item'}
    if pl.get('countMode'): b |= {'count_object', 'no_map_icon'}
    if d.get('audio'): b.add('sounds')
    if (d.get('piklopedia') or {}).get('enabled'): b.add('piklopedia')
    return b


def class_edit(d, last, name=None):
    """value a classEdit gives (matched on the last path item or the added property name)"""
    for o in d.get('classEdits') or []:
        if (o.get('path') or [None])[-1:] == [last] and name is None and o.get('op') == 'set_nested_value':
            return o.get('value')
        if o.get('name') == (name or last):
            return o.get('value')
    return None


# ---------------------------------------------------------------------------------------------------------------- the plan
def definition_checks(d, ok):
    b = infer(d)
    unknown = sorted(b - set(BEHAVIORS))
    ok('design: behaviours known to the catalogue', not unknown, ', '.join(unknown))
    ok('design: puppet XOR own AI (a creature either copies a host or runs its own state machine)', not ({'puppet', 'own_ai'} <= b))
    fl, pl = d.get('float') or {}, d.get('pull') or {}
    if 'puppet' in b:
        ok('puppet: host class named (the P4 enemy it copies)', bool((d.get('host') or {}).get('class')))
        ok('puppet: no own state graph (the host AI runs; mistake: 40 builds of own FloatMachine on the Slurker)', not (d.get('ai') or {}).get('states'))
    if 'catches_pikmin' in b:
        for k in ('CapturePikminLimit', 'CaptureTotalLimit'):
            v = class_edit(d, k)
            ok('catches_pikmin: %s set (how many it can hold)' % k, v is not None and v >= 1, str(v))
    if 'digests' in b:
        ok('digests: bDoSwallow on', class_edit(d, 'bDoSwallow', 'bDoSwallow') is True)
        t = class_edit(d, 'DoSwallowTime', 'DoSwallowTime')
        ok('digests: digestion time > 0 s', t is not None and t > 0, str(t))
    if 'grabber' in b:
        ok('grabber: trackBones.tip + trackAnims (the real tip path, never a guessed timer - the clip was 110 frames, the timer 120)',
           bool((d.get('trackBones') or {}).get('tip')) and len(d.get('trackAnims') or []) >= 2)
        vp, er = class_edit(d, 'VacuumPower'), class_edit(d, 'EatRadius')
        if vp is not None and vp <= 0:
            ok('grabber with the host vacuum off: EatRadius >= 500 (else refused Pikmin hang half swallowed forever)', er is not None and er >= 500, str(er))
    if 'takes_treasure' in b:
        ok('takes_treasure: host may take treasures (bVacuumOtakara + CaptureOtakaraLimit >= 1)', class_edit(d, 'bVacuumOtakara') is True and (class_edit(d, 'CaptureOtakaraLimit') or 0) >= 1)
    if 'corpse_carry' in b and 'bursts' in b:
        cc = fl.get('corpseClass') or ''
        xc = {x['name']: x for x in d.get('extraClasses') or []}
        nm = cc.rsplit('/', 1)[-1].split('.')[0]
        ok('corpse_carry (host bursts): float.corpseClass names an extraClass', nm in xc, cc)
        if nm in xc:
            ok('corpse_carry: the corpse class wears our body (creatureBody, last death frame)', bool(xc[nm].get('creatureBody')))
            ok('corpse_carry: the corpse class is carryable (a pellet / carry-object base)', 'Pellet' in xc[nm].get('base', '') or 'Carry' in xc[nm].get('base', ''))
    if 'count_object' in b:
        nmax = int(pl.get('needMax', 100))
        mw = next((o.get('value') for o in d.get('classEdits') or [] if (o.get('path') or [])[-1:] == ['MaxWorkNum']), None)
        ok('count_object: countMode on', bool(pl.get('countMode')))
        ok('count_object: affordance MaxWorkNum >= needMax (room for every Pikmin it can need)', mw is not None and mw >= nmax, '%s < %s' % (mw, nmax))
        bad = [i.get('name') for i in pl.get('items') or [] if not (1 <= int(i.get('weight', 0)) <= nmax)]
        ok('count_object: every item has a weight 1..needMax (its default N)', not bad, ', '.join(map(str, bad)))
        spec = json.loads((FW / 'test-spawns.json').read_text()) if (FW / 'test-spawns.json').exists() else {}
        badp = [s for s in spec.get('spawns', []) if s.get('creature') == d['id'] and (int(s.get('item') or 0) >= len(pl.get('items') or [1]) or int(s.get('need') or 0) > nmax)]
        ok('count_object: test placements use an existing item and need <= needMax', not badp, str(badp[:1]))
        ok('count_object: at most 4096 items (the placement value keeps item + 4096 x need)', len(pl.get('items') or []) <= 4096)
    if 'bites_pikmin' in b:
        bt = d.get('bite') or {}
        ok('bites_pikmin: bite reach set (bite.radius / height / angle from the source game)', all(bt.get(k, 0) > 0 for k in ('radius', 'height', 'angle')), str(bt))
        if 'puppet' in b:                                           # the host bites: its EatArea must be the bite of the definition
            ea = {o.get('path', [])[-1]: o.get('value') for o in d.get('classEdits') or [] if o.get('op') == 'set_nested_value' and o.get('path', [])[-2:-1] == ['EatArea']}
            want = {'Radius': bt.get('radius'), 'HalfHeight': bt.get('height'), 'Angle': bt.get('angle')}
            ok('bites_pikmin (puppet): the host EatArea gets bite.radius / height / angle (classEdits)', all(ea.get(k) == v for k, v in want.items()), '%s vs %s' % (ea, want))
    if 'no_corpse' in b:
        ok('no_corpse: not also corpse_carry', 'corpse_carry' not in b)
        ok('no_corpse: definition says how the body goes (death.vaporize with the clip / frame it disappears at)', bool((d.get('death') or {}).get('vaporize')))
    if 'light_sensitive' in b:
        lt = d.get('light') or {}
        ok('light_sensitive: light check interval and escape speed set (damage may be 0: it only flees - user 2026-10-17 for the Phosbat)', lt.get('damage', -1) >= 0 and lt.get('intervalFrames', 0) > 0 and lt.get('escapeSpeed', 0) > 0, str(lt))
        ok('light_sensitive: what counts as light is chosen (light.sources)', bool(lt.get('sources')), str(lt.get('sources')))
        if 'glowball' in (lt.get('sources') or []):
            ok('light_sensitive: the Glow Pikmin ball has a lamp radius (light.ballRadius > 0)', lt.get('ballRadius', 450.0) > 0, str(lt.get('ballRadius')))
        ok('light_sensitive: the in-light threshold is set (light.threshold, measured light level)', lt.get('threshold', 0) > 0, str(lt.get('threshold')))
        ok('light_sensitive: where it lives is chosen (habitat.caveOnly true / false)', isinstance((d.get('habitat') or {}).get('caveOnly'), bool))
    if d.get('eyelid'):
        ey = d['eyelid']
        ok('eyelid: closed-lid slot has its own material (materials.%s)' % ey.get('closedSlot'), ey.get('closedSlot') in (d.get('materials') or {}))
        ok('eyelid: P3 material animations dumped (work/<id>/matanims.json)', (FW / 'work' / d['id'] / 'matanims.json').exists())
        lm = (d.get('materials') or {}).get(ey.get('material'), {})
        ok('eyelid: the open lid is a cut-out material (P3 lid texture: BC1 punch-through, open half transparent - test 22:22 an opaque shell hid the eyes)',
           any(c in lm.get('base', '') for c in ('Iwakko_00_M02', 'Masked')))
        lt = FW / 'work' / d['id'] / 'tex' / ((lm.get('texture') or '') + '.png')
        if lt.exists():
            from PIL import Image
            import numpy as np
            ok('eyelid: the decoded lid texture keeps its transparent half (bntx.py BC1 alpha)', (np.asarray(Image.open(lt).convert('RGBA'))[..., 3] == 0).mean() > 0.2)
    if 'sounds' in b and d.get('walk'):
        a = d.get('audio') or {}
        ok('sounds (walker puppet): the host table is replaced (audio.hostTable) and host rows map to our sounds', bool(a.get('hostTable')) and bool(a.get('rows')))
    from . import pipeline as _PL
    ok('materials: Mask_01 red (roughness) as the game\'s own enemy masks, not 0 (test 22:22: plastic body, white fur triangles)', 60 <= _PL.MASK_R <= 255 and all(60 <= int(m.get('maskR', _PL.MASK_R)) <= 255 for m in (d.get('materials') or {}).values()))
    CUTOUT = ('Iwakko_00_M02', 'NiseZako_00_M02', 'Miulin_00_M01', 'Suitori_00_M01')      # masked (Iwakko) or the game's hair-card fur (M_chr_Teki_Translucent_00_Fur_Master)
    bad_fur = [n for n, m in (d.get('materials') or {}).items() if m.get('alphaFrom') and 'Masked' not in json.dumps(m) and not any(c in m.get('base', '') for c in CUTOUT)]
    ok('materials: a mask texture (alphaFrom) sits on a cut-out or fur base material', not bad_fur, ', '.join(bad_fur))
    spec_bad = [n for n, m in (d.get('materials') or {}).items() if m.get('specFrom') and not (FW / 'work' / d['id'] / 'tex' / (m['specFrom'] + '.png')).exists()]
    ok('materials: specFrom names a decoded Pikmin 3 shine map (Mask_01 B per pixel - picture 2026-10-18: dark shiny skin under the fur)', not spec_bad, ', '.join(spec_bad))
    if 'puppet' in b and d.get('walk'):                             # walker puppets use the host's own Pikmin search (the Slurker catches with its own code)
        ce = json.dumps(d.get('classEdits') or [])
        ok('puppet: the hidden host mesh does not cull the Pikmin search (TekiAIParameter.bUseActorLastRenderTime true or bEnableCullSearchEnemy false) - Phosbat 22:11: never noticed Pikmin, only fought back',
           '"bUseActorLastRenderTime"' in ce or '"bEnableCullSearchEnemy"' in ce)
    if 'walks' in b and 'puppet' in b:
        ok('walker puppet: walk section with every clip role', set(((d.get('walk') or {}).get('clips') or {})) >= {'stand', 'walk', 'away', 'awayEnd', 'surprise', 'eat', 'eatMiss', 'swallow', 'dead', 'deadPress'})
        pbn = (d.get('puppetBody') or {}).get('node')
        if pbn:
            try:
                from .pipeline import host_json
                hn = next((e for e in host_json(d['host']['class'])['exports'] if e['name'] == pbn), None)
                ok('walker puppet: puppetBody.node is the host ShadowMesh slot node', hn is not None and (hn.get('properties') or {}).get('InternalVariableName') == 'ShadowMesh', pbn)
            except FileNotFoundError:
                ok('walker puppet: host class dump readable', False, d['host']['class'])
        else:
            ok('walker puppet: puppetBody.node set (which ShadowMesh SCS node to copy)', False)
    if 'born_from_pod' in b:
        ok('born_from_pod: pod class named (pod.class)', bool((d.get('pod') or {}).get('class')))
    if d.get('pull'):                                               # pull-object markers are global: two mods with the same marker claim each other's objects (2026-10-18)
        others = [json.loads(q.read_text()) for q in (FW / 'enemies').glob('*.enemy.json')]
        same = [o['id'] for o in others if o.get('pull') and o['id'] != d['id'] and int(o.get('markerId', 0)) == int(d.get('markerId', 0))]
        ok('pull object: markerId unique over all Apex pull objects (else two runtimes claim the same object)', not same, ', '.join(same))
    if d.get('pull'):
        bn = next((o.get('value') for o in d.get('classEdits') or [] if (o.get('path') or [])[-2:] == ['AffordanceSphere', 'BoneName']), None)
        ok('pull object: the Pikmin grab point is the host bone S_j000 (renameBones maps a source bone to it) - test 04:00: "joint6" put the slot ring at 0,0,0',
           bn == 'S_j000' and 'S_j000' in (d.get('renameBones') or {}).values(), str(bn))
    if 'powers_switch' in b:
        pl = d.get('pull') or {}
        ok('powers_switch: hold mode on, links named, an allowed Pikmin type', bool(pl.get('hold')) and bool(pl.get('links')) and pl.get('worker') in ('red', 'yellow', 'blue', 'rock', 'wing', 'ice', 'white', 'purple', 'glow'))
        host = (d.get('codeMod') or {}).get('in')
        hd = json.loads((FW / 'enemies' / ('%s.enemy.json' % host)).read_text()) if host and (FW / 'enemies' / ('%s.enemy.json' % host)).exists() else {}
        ok('powers_switch: its code runs in the lamp\'s mod (codeMod.in names a lamp creature: one runtime holds the button OR wire state)', 'lamp' in (hd.get('behaviors') or []), str(host))
        spec = json.loads((FW / 'test-spawns.json').read_text()) if (FW / 'test-spawns.json').exists() else {}
        sw = {s.get('switchId') for s in spec.get('spawns', []) if s.get('creature') == host}
        badl = [s for s in spec.get('spawns', []) if s.get('creature') == d['id'] and (pl.get('links') or [None])[int(s.get('item') or 0)] not in sw]
        ok('powers_switch: every test wire links to the SwitchID of a placed bulb', not badl, str(badl[:1]))
    if 'burrows' in b or 'makes_terrain' in b or 'spits_projectiles' in b:
        bw = (fl.get('burrow') or {})
        ok('burrows: float.burrow section (apex_burrow.hpp) with every clip role', bool(bw) and len(bw.get('clips') or {}) >= 19)
        ok('burrows: the host is the neutral host (Wollywog body: brain locked, movement off, the runtime places it)', (d.get('host') or {}).get('class', '').endswith('GBigFrog.GBigFrog_C'))
    if 'makes_terrain' in b:
        tr = ((fl.get('burrow') or {}).get('terrain') or {})
        ok('makes_terrain: every terrain feature has a warp stage (mortar, hill, mini hill, hell, prison, dive, bank)', all('warp' in tr.get(k, {}) for k in ('mortar', 'hill', 'miniHill', 'hell', 'prison', 'dive', 'bank')))
        spec = json.loads((FW / 'ported-spawns.json').read_text()) if (FW / 'ported-spawns.json').exists() else {}
        ok('makes_terrain: a press floor is placed with it in the test spawns (no floor = no terrain)', any('PressFloor' in json.dumps(x) for x in spec.get('spawns', []) if x.get('arena') == d['id']))
    if 'spits_projectiles' in b:
        st = ((fl.get('burrow') or {}).get('strings') or {})
        xc = {x['name'] for x in d.get('extraClasses') or []}
        names = [st.get(k, '').rsplit('/', 1)[-1].split('.')[0] for k in ('ballClass', 'ballClassSmall', 'ballClassBig')]
        ok('spits_projectiles: the three sand-ball classes are extra classes of the build', all(n in xc for n in names), ', '.join(names))
    if 'own_ai' in b and fl.get('boss'):
        bs = fl['boss']
        ok('boss: float.boss.kind known to the runtime (aicompile BOSS_KINDS)', bs.get('kind') in ('mawdad', 'mireclops', 'maestro', 'wraith', 'dirigibug'), str(bs.get('kind')))
        ok('boss: the host is the neutral host (Wollywog body: brain locked, movement off, the runtime places it - mistake 100)', (d.get('host') or {}).get('class', '').endswith('GBigFrog.GBigFrog_C'))
        ok('boss: a corpse class (float.corpseClass) that is an extra class wearing its body', 'no_corpse' in b or (fl.get('corpseClass') or '').rsplit('/', 1)[-1].split('.')[0] in {x['name'] for x in d.get('extraClasses') or [] if x.get('creatureBody')})
    if 'armored_plates' in b:
        pls = ((fl.get('boss') or {}).get('plates') or [])
        sph = {o.get('name', '').replace('_GEN_VARIABLE', '') for o in d.get('classEdits') or [] if o.get('op') == 'clone'} | {'CollTree_Body'}
        ok('armored_plates: 1..12 plates, each on named hit spheres the class has', 1 <= len(pls) <= 12 and all(pl.get('spheres') and set(pl['spheres']) <= sph for pl in pls),
           str([x for pl in pls for x in pl.get('spheres', []) if x not in sph][:4]))
        ok('armored_plates: every plate breaks (Rock hits and bomb hits > 0)', all(pl.get('rockHits', 0) > 0 and pl.get('bombHits', 0) > 0 for pl in pls))
        ok('armored_plates: crystal spheres lose the Stick tag (Pikmin bounce off the crystal: Pikmin 3 code c...)', 'Crystal' in json.dumps(d.get('classEdits') or []))
    if 'holds_item' in b:
        ok('holds_item: at least one item', bool(pl.get('items') or pl.get('item')))
    if 'piklopedia' in b:
        ok('piklopedia: English name + description', bool((d.get('piklopedia') or {}).get('name')) and bool((d.get('piklopedia') or {}).get('description')))
    if 'sounds' in b:
        ok('sounds: audio bank named', bool((d.get('audio') or {}).get('bank')))
    if 'lamp' in b:
        bl = d.get('bulb') or {}
        lt = bl.get('light') or {}
        ok('lamp: light radius > 0 and an RGBA colour', (lt.get('radius') or 0) > 0 and len(lt.get('color') or []) == 4, str(lt.get('radius')))
        ok('lamp: glass, filament and lit-filament parts named after Pikmin 3 shapes', {'glass', 'filament', 'glow'} <= set(bl.get('parts') or {}))
        cls = (d.get('assetName') or d['id']) + '_C'
        users = [p.name for p in (FW / 'enemies').glob('*.enemy.json') if 'bulb' in ((json.loads(p.read_text()).get('light') or {}).get('sources') or [])]
        bad = [u for u in users if (json.loads((FW / 'enemies' / u).read_text()).get('light') or {}).get('bulbClass', 'PhosbatBulb_C') != cls]
        ok('lamp: every light-sensitive creature that reacts to bulbs names this class (%s)' % cls, not bad, ', '.join(bad))
    if 'switch_linked' in b:
        ok('switch_linked: host is a switch gate (TriggerDoor: its placement holds the SwitchID, the game sends it the button events)', 'TriggerDoor' in ((d.get('host') or {}).get('class') or ''))
        ev = (d.get('bulb') or {}).get('events') or {}
        ok('switch_linked: on and off event types differ', int(ev.get('on', 1)) != int(ev.get('off', 2)))
    return b


# ---------------------------------------------------------------------------------------------------------------- the built mod
def build_checks(d, ok, j=None, names=(), code=b'', mod_folder=None):
    """j = the class asset as UAssetAPI json, names = asset file names in the container, code = the subsdk bytes"""
    b = infer(d)
    exports = (j or {}).get('Exports', [])
    def props(name):
        e = next((x for x in exports if x.get('ObjectName') == name), None)
        return {p['Name']: p for p in (e or {}).get('Data', [])}
    if mod_folder:
        extra = sorted(p.name for p in Path(mod_folder).iterdir() if p.name not in ('exefs', 'romfs'))
        ok('release format: only exefs/ and romfs/ in the mod folder (no README, credit.json, BUILD-INFO)', not [x for x in extra if x != 'BUILD-INFO.json'], ', '.join(extra))
        if ('puppet' in b or 'own_ai' in b or 'pull_object' in b or 'flies' in b or 'switch_linked' in b) and not (d.get('codeMod') or {}).get('in'):
            ex = Path(mod_folder) / 'exefs'
            ok('code mod: exefs/subsdk* + exefs/main.npdm', any(ex.glob('subsdk*')) and (ex / 'main.npdm').exists())
            ok('code mod: credits (plain) in the code', (b'Pikmin 4: Apex - ' in code or b'Ported Enemies - ' in code) and b' by piook' in code)
    if 'puppet' in b and j:
        dflt = next((e for e in exports if str(e.get('ObjectName', '')).startswith('Default__')), None)
        cp = next((p for p in (dflt or {}).get('Data', []) if p.get('Name') == 'CullingPolicy'), None)
        ok('puppet: NeverCull (a hidden host mesh counts as invisible - the AI froze when you looked away)', (cp or {}).get('EnumValue') == 'ECullingPolicy::NeverCull')
        # the skinned components WE added: have a SkeletalMesh, are not the host's main mesh or its shadow slot
        bodies = [e for e in exports if e.get('ObjectName', '').endswith('_GEN_VARIABLE') and e.get('ObjectName') not in ('CarrotSkeletalMesh_GEN_VARIABLE', 'ShadowMesh_GEN_VARIABLE')
                  and any(p.get('Name') == 'SkeletalMesh' for p in e.get('Data', []))]
        tagged = all([v.get('Value') for v in (({p['Name']: p for p in e.get('Data', [])}.get('ComponentTags') or {}).get('Value') or [])] == ['Hair'] for e in bodies)
        ok('puppet: every added body component tagged Hair (mistake 84: else it becomes the actor mesh, AnimBP null)', bodies and tagged)
        ok('puppet: host CID swap in the code (mistake 85: the game asks "is this the host?" by CID)', b'-> KURAGE' in code or b'while alive' in code)
        ok('puppet: anim-instance guard in the code', b'had no anim instance' in code)
        if 'flies' in b or 'catches_pikmin' in b:
            ok('puppet catcher: spawner-group reset in the code (a copied placement made it never hunt)', b'spawner group count' in code)
    if 'grabber' in b:
        tj = FW / 'work' / d['id'] / 'track.json'
        tr = json.loads(tj.read_text()).get('tip', {}) if tj.exists() else {}
        clips = (d.get('float') or {}).get('clips') or {}
        atlas = FW / 'work' / d['id'] / 'atlas.json'
        aclips = json.loads(atlas.read_text()).get('clips', {}) if atlas.exists() else {}
        for role in ('attack', 'get'):
            cn = clips.get(role); n = len(tr.get(cn, []))
            want = int(aclips.get(cn, {}).get('end', 0) - aclips.get(cn, {}).get('start', 0)) if cn in aclips else 0
            ok('grabber: tip path for the %s clip covers the whole clip (%d of %d frames)' % (role, n, want), n >= want > 0)
        ok('grabber: grab code in the runtime (stick, ride the tip, capture step)', b'stuck to the grabber' in code and b'capture step' in code)
    if 'corpse_carry' in b and 'bursts' in b:
        cc = ((d.get('float') or {}).get('corpseClass') or '').rsplit('/', 1)[-1].split('.')[0]
        ok('corpse_carry: corpse class in the container', (cc + '.uasset') in names, cc)
        ok('corpse_carry: corpse class path in the code', cc.encode() in code)
    if 'count_object' in b:
        ok('count_object: carry counter code (engine spawn + registration with the carry-number manager)', b'carry-number manager' in code)
        ok('count_object: counter shows when the cursor points at it', b'on it: shown' in code)
    if 'no_map_icon' in b and 'lamp' not in b:
        ok('no_map_icon: map icon hook in the code', b'map icon hook' in code)
    if 'no_map_icon' in b and 'lamp' in b and j:
        dflt = next((e for e in exports if str(e.get('ObjectName', '')).startswith('Default__')), None)
        ok('no_map_icon (lamp): the gate\'s Terrain tag removed (it put the gate on the radar map)', not any(p.get('Name') == 'Tags' for p in (dflt or {}).get('Data', [])))
    if 'switch_linked' in b:
        ok('switch_linked: switch gate event hook + light switching in the runtime', b'switch gate event hook installed' in code and b'switch event type' in code)
        ok('switch_linked: the bulb class name in the code', ((d.get('assetName') or d['id']) + '_C').encode() in code)
    if 'lamp' in b and j:
        ok('lamp: a PointLightComponent in the class', any('PointLight' in str(x.get('ObjectName', '')) or str(x.get('ClassIndex', '')) == 'PointLightComponent' for x in exports) or b'PointLightComponent' in json.dumps(j).encode())
        comps = (d.get('bulb') or {}).get('components') or {}
        names_in = json.dumps(j)
        ok('lamp: light / glow / dark filament components in the class (dark "-" = none hidden)', all(comps.get(k, dflt_n) == '-' or ('%s_GEN_VARIABLE' % comps.get(k, dflt_n)) in names_in for k, dflt_n in (('light', 'BulbLight'), ('glow', 'BulbGlow'), ('dark', 'BulbFilament'))))
    if (d.get('pull') or {}).get('lineLength') and code:
        ok('pull object (line): the one-line layout in the runtime (user 2026-10-18 "in a clear line")', b'held in one line, side by side' in code)
    ha = (d.get('pull') or {}).get('holdAnim')
    if ha:                                                    # the Pikmin's holding pose (apexfw/p4anim.py): only the clip ships, never the game's own skeleton
        an = ha['asset'].rsplit('/', 1)[-1].split('.')[0]
        ok('holding pose: the clip %s in the container' % an, (an + '.uasset') in names)
        ok('holding pose: the game\'s Pikmin skeleton / stand-in meshes NOT in the container (they would replace the game\'s)', 'SKEL_chr_Player_00.uasset' not in names and not any(n.startswith('SK_ApexPikminPart') for n in names))
        if code:
            ok('holding pose: played / replayed / stopped by the runtime', b'holds hands (Pikmin 3 connect pose on DefaultSlot' in code and b'let go: holding pose stopped' in code and ha['asset'].encode('utf-16-le') in code)
    if 'powers_switch' in b and code:
        ok('powers_switch: wire switching + per-type worker filter in the runtime', b'wire %lx -> bulb %lx' in code and b'is not the allowed Pikmin type' in code and b'powered %f (holding %f)' in code)
    if 'light_sensitive' in b:
        ok('light_sensitive: light measuring / damage / running-away code in the runtime', b'light scan of' in code and b'IN LIGHT' in code and b'runs away' in code)
        if 'glowball' in ((d.get('light') or {}).get('sources') or []):
            ok('light_sensitive: the Glow Pikmin ball (light.sources glowball) is measured by the runtime and its class name is in the code', b'Glow Pikmin ball(s)' in code
               and ((d.get('light') or {}).get('ballClass') or 'GPhotonBall_C').encode() in code)
    if (d.get('habitat') or {}).get('caveOnly'):
        ok('habitat.caveOnly: cave check in the runtime', b'cave-only' in code)
    if 'no_corpse' in b:
        ok('no_corpse: vaporise code in the runtime (log "vaporised")', b'vaporised' in code)
    if d.get('eyelid'):
        ok('eyelid: eyelid code + closed-lid slot name in the runtime', b'eyelid %s' in code and d['eyelid']['closedSlot'].encode() in code)
    if 'sounds' in b and d.get('walk'):
        ok('sounds (walker): runtime plays the light / death rows', all(v.encode() in code for v in ((d.get('walk') or {}).get('sounds') or {}).values()))
    if 'born_from_pod' in b:
        pc = ((d.get('pod') or {}).get('class') or '').rsplit('/', 1)[-1].split('.')[0]
        ok('born_from_pod: pod class in the container', (pc + '.uasset') in names, pc)
    if 'hit_by_pikmin' in b and 'puppet' in b and j:
        hm = props('CarrotSkeletalMesh_GEN_VARIABLE')                # AnimClass absent = inherited from the parent blueprint (GKochappy): kept
        ok('hit_by_pikmin (puppet): host mesh kept (its collision / targeting come from the host)', 'AnimClass' not in hm or hm['AnimClass'].get('Value', 0) != 0)
    return b


# ---------------------------------------------------------------------------------------------------------------- the runtime source
def source_checks(ok):
    s = RUNTIME.read_text()
    ok('code rule: never read the FNamePool directly (it hung the game)', '0x983b640' not in s)
    ok('code rule: carry counter slot 0 stays 0 (nonzero = a second VS-team number)', 'At<s32>(numActor, 0x7a0) = 0' in s and 'At<s32>(a, 0x7a0) = 0' in s)
    ok('code rule: the game spawn queue never gets the counter class (it crashed the game: only GActor classes)', 'Queue(numClass' not in s)
    ok('code rule: SetRelativeLocation is never called on a live actor (mistake 83; the corpse settle crashed the game 1.6 s after death, self-test 2026-10-30)', 'Fn<SetRelLocFn>(' not in s)
    ok('code rule: counter removed at once (entry moved below the world before the destroy)', '-1.0e6f' in s)
    # every hard-coded game FUNCTION address is checked by its first instructions before it is called / hooked
    unchecked = []
    for m in re.finditer(r'GetTargetOffset\((0x[0-9a-f]+)\)', s):
        if m.group(1) == '0x0':
            continue
        around = s[max(0, m.start() - 400): m.end() + 600]          # the check sits right before / after the call
        if not re.search(r'(w\[\d\] [!=]= |== 0x[0-9a-f]{8}u|kRadarWords|PuppetGameFn)', around):
            unchecked.append(m.group(1))
    ok('code rule: hard-coded game functions are word-checked before use', not unchecked, ', '.join(unchecked))
    # credits (user rule): every shipped code mod has the credit twice in plain form + once scrambled, and stops at start if one was changed
    shipped = ('apex-ai.cpp', 'apex-testspawns.cpp', 'pikmin100.cpp', 'unlock-npcs.cpp', 'build-unlock.cpp', 'raw-material-100.cpp', 'drone-freecam.cpp', 'glow-onion.cpp')
    missing = []
    for nm in shipped:
        f = RUNTIME.parent / nm
        if not f.exists():
            continue
        t = f.read_text()
        two_plain = ('kCredit[]' in t and 'kCreditAgain[]' in t) or len(re.findall(r'copyrighted by piook', t)) >= 3
        hidden = 'kCreditKey' in t or 'CreditEnc' in t
        checked = ('CreditsIntact()' in t and 'if (!CreditsIntact()) return;' in t) or 'kCreditHash' in t
        if not (two_plain and hidden and checked):
            missing.append(nm)
    ok('code rule: every shipped code mod has 2 plain credits + 1 hidden copy + the start-up check', not missing, ', '.join(missing))
    pg = re.findall(r'PuppetGameFn<\w+>\((0x[0-9a-f]+), k,', s)
    ok('code rule: PuppetGameFn calls carry their 12-word signature', all(re.search(r'static const u32 k\[12\]', s) for _ in pg))
    # the 12 words of every PuppetGameFn really are the game's code at that MODULE offset (2026-10-18: the holding-pose functions were given
    # main-relocated.elf addresses, which are module offset + 0x100000: the runtime would have logged "NOT found" and never played the pose)
    elf = (_SSD / 'pikmin4-ghidra-111/main-relocated.elf')
    if elf.exists():
        import struct
        data = elf.read_bytes()
        phoff = struct.unpack_from('<Q', data, 0x20)[0]; phn = struct.unpack_from('<H', data, 0x38)[0]
        segs = [struct.unpack_from('<IIQQQQQQ', data, phoff + k * 56) for k in range(phn)]
        def words(va):
            for typ, _, off, v, _, fs, _, _ in segs:
                if typ == 1 and v <= va < v + fs:
                    return list(struct.unpack_from('<12I', data, off + va - v))
            return None
        wrong = []
        for m in re.finditer(r'static const u32 k\[12\] = \{([^}]*)\};[^\n]*\n(?:[^\n]*\n){0,2}?[^\n]*PuppetGameFn<\w+>\((0x[0-9a-f]+), k, "([^"]+)"', s):
            want = [int(x.strip().rstrip('u'), 16) for x in m.group(1).split(',')]
            got = words(int(m.group(2), 16) + 0x100000)
            if got != want:
                wrong.append('%s at module %s' % (m.group(3), m.group(2)))
        ok('code rule: every PuppetGameFn signature matches the 1.1.1 game code at its module offset (ELF address - 0x100000)', not wrong, ', '.join(wrong))


def main(argv):
    res = []
    ok = lambda name, cond, note='': res.append((name, bool(cond), note))
    ids = [p.name[:-len('.enemy.json')] for p in sorted((FW / 'enemies').glob('*.enemy.json'))] if (not argv or argv[0] == '--all') else argv
    for eid in ids:
        d = json.loads((FW / 'enemies' / ('%s.enemy.json' % eid)).read_text())
        if not (d.get('float') or d.get('pull') or d.get('walk') or d.get('bulb') or (d.get('ai') or {}).get('states')):
            continue
        n0 = len(res)
        b = definition_checks(d, ok)
        for i in range(n0, len(res)):
            res[i] = ('[%s] %s' % (eid, res[i][0]),) + res[i][1:]
        print('%s behaviours: %s' % (eid, ', '.join(sorted(b))))
    source_checks(ok)
    for n, c, note in res:
        print('%-4s %s %s' % ('ok:' if c else 'FAIL', n, note))
    return 0 if all(c for _, c, _ in res) else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
