"""Hack extras (user 2026-10-27: "input some code mods into the editor ... a menu that just bakes the extra code mods into one file and releases it in
the same hack"): a hack ticks extras in its Build tab (hack.json 'extras': {id: {on, ...options}}); the hack build then
  - code extras: the PREBUILT module extras/extras-<test|release>.nso (share/make_extras_module.py: every code extra in one exlaunch module,
    each switched on by a flag byte) with the ticked extras' bytes set -> exefs/subsdk<N>, N = a slot no other ENABLED Ryujinx mod uses;
    + exefs/main.npdm for real Switch hardware, made from the user's own game npdm (setup: ExeFS folder) - Ryujinx runs without it
  - data extras: row edits (extras/<patch>.json) added to the hack's first map (its own data pak), no extra pak
2026-11-10 (user: Extras in the standalone editor, Mac + Windows): no compiler on the user's computer any more - was: compiled from
codemod/mods_src on this Mac. Release zips use the release module (APEX_RELEASE=1, no log text). Everything GAME-untested together."""
import hashlib, json, os, re, shutil, struct
from pathlib import Path
from . import config

DIR = config.EXTRAS_DIR                                          # extras-test.nso, extras-release.nso, extras.json, <patch>.json, source/
MAGIC = b'P4XTRAS1'


# id, name, kind, what it does (shown in the Build tab), source / patch, separate Ryujinx mod folder with the same thing (warned about)
CATALOG = [
    # 'hidden' (user 2026-12-07): not in the Extras list. big-oatchi: the Test window's Oatchi size is the option now - an old tick is not built;
    # test-level / new-levels ('auto'): the build switches them on by itself (Test this level / a mod with a new level), an old tick is ignored
    {'id': 'big-oatchi', 'name': 'Bigger Oatchi', 'kind': 'data', 'patch': 'big-oatchi.json', 'twin': 'big-oatchi', 'hidden': True,
     'about': 'Oatchi is grown from the start (Oatchi size table DT_HappySkillGroup).',
     'options': {'size': {'label': 'Size', 'values': [['stage2', 'stage 2 (as the separate mod)'], ['full', 'full grown (stage 3)']], 'default': 'stage2'}}},
    {'id': 'no-type-limit', 'name': 'No type limit', 'kind': 'code', 'src': 'no-type-limit.cpp', 'twin': 'no-type-limit',
     'about': 'More than 3 Pikmin types can come out of the Onion and stay out.'},     # 2026-11-08: 1.1.1 port (v2 lifts the game's one type-limit switch)
    {'id': 'pikmin100', 'name': '100 Pikmin', 'kind': 'code', 'src': 'pikmin100.cpp', 'twin': 'pikmin100',
     'about': 'The party limit is 100 and the Onion always holds at least 100 Red Pikmin.'},
    {'id': 'raw-material-100', 'name': 'Infinite raw materials', 'kind': 'code', 'src': 'raw-material-100.cpp', 'twin': 'raw-material-100',
     'about': 'Raw material is topped up to 100 whenever the game reads it, so it never runs out.'},
    # (id kept: mods that ticked it keep it) 2026-12-07 user: "should be only the unlock all oatchi skills" - building is "Building lock off"
    {'id': 'build-unlock', 'name': 'Oatchi has every skill', 'kind': 'code', 'src': 'oatchi-skills.cpp', 'twin': 'build-unlock',
     'about': 'Every Oatchi skill is unlocked and on: ride, jump, swim, dive and every level step.'},
    # user 2026-12-07: "full backpack unlocked and 99 of each item", then "the gear and items will be separate button when mod is made"
    {'id': 'gear-items', 'name': 'All gear and 99 items', 'kind': 'code', 'src': 'gear-items.cpp', 'twin': None,
     'about': 'Every gear piece (suits, lamp, whistles, flags, treasure sensor, Oatchi gear, carry arm), 99 of every item in the bag (topped up again after you use one) and the bag opened up to 24 kinds x 99 each. Works in any save.'},
    {'id': 'aim-fix', 'name': 'Aim fix', 'kind': 'code', 'src': 'aim-fix.cpp', 'twin': 'aim-fix',
     'about': 'The cursor finds the ground up to 3 m below the Captain (lock-on works on slopes and lower ground).'},
    {'id': 'unlock-npcs', 'name': 'All NPCs unlocked', 'kind': 'code', 'src': 'unlock-npcs.cpp', 'twin': 'unlock-npcs',
     'about': 'Every base NPC is there from the start (quest NPCs stay as they are).'},
    # 2026-11-30 (user: new levels in their own slot): the game finds a level only in a list it builds from its asset registry; this adds the
    # hack's new scenes (rom:/newlevels/<mod>.txt) to that list. On by itself in a hack with a new level.
    # 2026-11-30 (user: "a test this level ... on the main menu you get a test level button that brings you to that exact level"): only in a
    # 'Test this level' build (hacks.build opts.testMap writes rom:/testlevel/level.txt); never in a normal build or a release
    {'id': 'test-level', 'name': 'Test this level', 'kind': 'code', 'src': 'test-level.cpp', 'twin': None, 'auto': 'testlevel', 'hidden': True,
     'about': 'Only in a "Test this level" build: the title screen\'s main button says "Test: <your level>", and after your save loads you are taken to that level.'},
    {'id': 'new-levels', 'name': 'New levels', 'kind': 'code', 'src': 'new-levels.cpp', 'twin': None, 'auto': 'newlevels', 'hidden': True,
     'about': 'Levels made as a new slot (not replacing a game level) can be entered: their warps find them. On by itself in a hack with a new level.'},
    # user 2026-12-06: "Always ship the game with the building lock off as an option" - in every mod unless unticked ('default': on when the
    # mod's list does not mention it); only the lock, nothing else of build-unlock
    {'id': 'build-lock-off', 'name': 'Building lock off', 'kind': 'code', 'src': 'build-lock-off.cpp', 'twin': None, 'default': True,
     'about': 'Bridges, walls and slopes can be built from the start: no waiting for the story (Russ) or, in New Game+, for 3 rescued castaways. Raw material is still needed. On in every mod unless you untick it.'},
]
BY_ID = {e['id']: e for e in CATALOG}


def for_this_game(e):
    """a mod written for another game version hooks the wrong code: No type limit (game 1.0) crashed 1.1.1 25 s after start (user 2026-10-28)"""
    return e.get('game', config.GAME_VERSION) == config.GAME_VERSION


def _module_ids():
    try:
        return json.loads((DIR / 'extras.json').read_text())['ids']
    except Exception:
        return []


def catalog():
    ids = _module_ids()
    return [dict(e, available=for_this_game(e) and ((e['kind'] == 'data' and (DIR / e['patch']).exists()) or (e['kind'] == 'code' and e['id'] in ids)))
            for e in CATALOG]


def chosen(h):
    """[(catalog entry, settings)] of the ticked extras of a hack"""
    out = []
    ex = dict(h.get('extras') or {})
    for e in CATALOG:                                              # on by default (build-lock-off) unless the mod's list says otherwise
        if e.get('default') and e['id'] not in ex and (e['kind'] != 'code' or e['id'] in _module_ids()):
            ex[e['id']] = {'on': True}
    for k, v in ex.items():
        if k in BY_ID and BY_ID[k].get('hidden') and not BY_ID[k].get('auto'):
            continue                                               # hidden and not automatic (big-oatchi): never built
        if k in BY_ID and for_this_game(BY_ID[k]) and (v is True or (isinstance(v, dict) and v.get('on'))):
            out.append((BY_ID[k], v if isinstance(v, dict) else {'on': True}))
    return out


# ---------------------------------------------------------------- data extras
def data_edits(h):
    """row edits of the ticked data extras, in the editor's dataEdits format (asset without 'Carrot4/Content/')"""
    out = []
    for e, st in chosen(h):
        if e['kind'] != 'data':
            continue
        p = json.load(open(DIR / e['patch']))
        eds = [dict(x, asset=x['asset'].replace('Carrot4/Content/', '', 1)) for x in p.get('edits', [])]
        if e['id'] == 'big-oatchi' and (st.get('size') or 'stage2') == 'full':
            # full grown: the pup rows (1, 2) get the full-grown row's values (row 3: Scale 1.0, Size 3, IdlePlayPikminNum 15) - the separate mod's
            # first version; the rows' other fields stay
            full = {'Scale': 1.0, 'MoveSpeedScale': 1.0, 'IdlePlayPikminNum': 15, 'Size': 3, 'PullGuruGuruSpeed': 25.0}
            eds = [dict(eds[0], row=r, prop=k, value=v) for r in ('1', '2') for k, v in full.items()]
        out += eds
    return out


# ---------------------------------------------------------------- code extras
def _wrap(eid, src):
    """one mod's source as a namespace: its includes go to the top, its exl_main becomes Install(), its own exception entry and
    exl::hook::Initialize() go (the combined module has one of each), its C-linkage credit texts get the mod's name (they would clash)"""
    ns = 'x_' + re.sub(r'[^A-Za-z0-9]', '_', eid)
    inc = re.findall(r'^\s*#include\s+["<][^">]+[">]\s*$', src, re.M)
    body = re.sub(r'^\s*#include\s+["<][^">]+[">]\s*$', '', src, flags=re.M)
    body = re.sub(r'extern\s+"C"\s+NORETURN\s+void\s+exl_exception_entry\s*\(\s*\)\s*\{[^}]*\}', '', body)
    if not re.search(r'extern\s+"C"\s+void\s+exl_main\s*\(', body):
        raise RuntimeError('%s: no exl_main found' % eid)
    body = re.sub(r'extern\s+"C"\s+void\s+exl_main\s*\(', 'void Install(', body)
    body = re.sub(r'^\s*exl::hook::Initialize\(\);\s*$', '', body, flags=re.M)
    body = re.sub(r'\bkCreditAgain\b', 'kCreditAgain_' + ns, body)
    body = re.sub(r'\bkCredit\b', 'kCredit_' + ns, body)
    return ns, inc, 'namespace %s {\n%s\n}  // namespace %s\n' % (ns, body, ns)


def ryujinx_slots(skip=()):
    """{slot: [mod names]} used by ENABLED Ryujinx mods (mods.json), leaving out the folders in skip (the hack's own)"""
    used = {}
    mj = config.RYUJINX / 'games/0100b7c00933a000/mods.json' if hasattr(config, 'RYUJINX') else None
    enabled = None
    from . import install as INS
    try:
        if INS.kind() == 'ryujinx':                        # mods.json is Ryujinx's list of switched-on mods: elsewhere every mod folder counts as on
            enabled = {Path(e['path']).name for e in json.load(open(mj))['mods'] if e.get('enabled')}
    except Exception:
        pass
    roots = [config.RYUJINX_MODS] if INS.kind() != 'sdcard' else []      # + Ryujinx's sdcard atmosphere folder (Ryujinx loads mods from both; 2026-11-10: a no-type-limit
    for tid in (config.TITLE_ID, config.TITLE_ID.lower()) if INS.kind() == 'ryujinx' else ():   # there took subsdk9 and the extras were put on the same slot)
        r = config.RYUJINX / 'sdcard/atmosphere/contents' / tid
        if r.exists() and not any(q.exists() and os.path.samefile(q, r) for q in roots):     # macOS / Windows: one folder, two spellings
            roots.append(r)
    for d in [x for root in roots if root.exists() for x in root.iterdir()]:
            if not d.is_dir() or d.name in skip or (enabled is not None and d.name not in enabled):
                continue
            for f in (d / 'exefs').glob('subsdk*') if (d / 'exefs').exists() else []:
                try:
                    used.setdefault(int(f.name[6:]), []).append(d.name)
                except ValueError:
                    pass
    # a Switch SD card (Atmosphere): every mod shares one exefs/ - count the files that are not ours
    if INS.kind() == 'sdcard' and INS.mods_root() and (INS.mods_root() / 'exefs').exists():
        own = set().union(*[INS.own_files(m) for m in skip]) if skip else set()
        for f in (INS.mods_root() / 'exefs').glob('subsdk*'):
            if 'exefs/' + f.name not in own:
                try:
                    used.setdefault(int(f.name[6:]), []).append('another mod on the SD card')
                except ValueError:
                    pass
    return used, enabled


def twins_enabled(h, mod):
    """ticked extras that are ALSO enabled as their own Ryujinx mod (they would run twice)"""
    _, enabled = ryujinx_slots(skip=(mod,))
    return [(e['name'], e['twin']) for e, _ in chosen(h) if enabled and e.get('twin') in enabled]


# ---------------------------------------------------------------- the prebuilt module
def nso_segment_of(data, off):
    """index of the NSO segment (0 text, 1 read-only, 2 data) that holds file offset off, when that segment is stored uncompressed; else None"""
    if off < 0 or data[:4] != b'NSO0':
        return None
    flags = struct.unpack_from('<I', data, 0xc)[0]
    for i in range(3):
        foff = struct.unpack_from('<I', data, 0x10 + i * 0x10)[0]
        size = struct.unpack_from('<I', data, 0x60 + i * 4)[0]        # size in the file (compressed size when compressed)
        if foff <= off < foff + size:
            return None if flags & (1 << i) else i
    return None


def patch_module(data, ids_on):
    """the module with the flag bytes of ids_on set (others 0) and the segment hash written again"""
    ids = _module_ids()
    d = bytearray(data)
    at = d.find(MAGIC)
    seg = nso_segment_of(d, at)
    if at < 0 or d.find(MAGIC, at + 1) >= 0 or seg is None:
        raise RuntimeError('the extras module is damaged (flag bytes not found): reinstall the editor')
    if d[at + 8] != len(ids):
        raise RuntimeError('the extras module does not match extras.json (%d vs %d extras): reinstall the editor' % (d[at + 8], len(ids)))
    for i, eid in enumerate(ids):
        d[at + 9 + i] = 1 if eid in ids_on else 0
    foff, _, size = struct.unpack_from('<III', d, 0x10 + seg * 0x10)
    d[0xa0 + seg * 0x20:0xa0 + seg * 0x20 + 0x20] = hashlib.sha256(bytes(d[foff:foff + size])).digest()
    return bytes(d)


# ---------------------------------------------------------------- main.npdm for real Switch hardware
def switch_npdm(src):
    """the game's main.npdm with the system calls exlaunch needs (codemod/make_switch_npdm.py, same bytes): svc 0x40/0x43 added to mask 2,
    a new mask 4 entry with 0x74/0x75 (svcMap/UnmapProcessMemory) in ACID and ACI0; on hardware the game is killed without them (svc 0x74)"""
    d = bytearray(src)
    if d[:4] != b'META':
        raise ValueError('not a main.npdm')
    aci_off, aci_sz, acid_off, acid_sz = struct.unpack_from('<IIII', d, 0x70)
    if d[acid_off + 0x200:acid_off + 0x204] != b'ACID' or d[aci_off:aci_off + 4] != b'ACI0':
        raise ValueError('main.npdm without ACID / ACI0')
    add2 = (1 << (0x40 - 0x30)) | (1 << (0x43 - 0x30))
    new4 = (1 << (0x74 - 0x60)) | (1 << (0x75 - 0x60))
    parts = {}
    for name, base, hoff, size in (('ACID', acid_off, 0x220, acid_sz), ('ACI0', aci_off, 0x20, aci_sz)):
        ko, ks = struct.unpack_from('<II', d, base + hoff + 0x10)
        if ko + ks != size:
            raise ValueError('main.npdm: KAC is not the last block')
        words = list(struct.unpack('<%dI' % (ks // 4), bytes(d[base + ko:base + ko + ks])))
        done = False
        for i, w in enumerate(words):
            if (w & 0x1f) == 0x0f and (w >> 29) == 2:
                words[i] = (2 << 29) | ((((w >> 5) & 0xffffff) | add2) << 5) | 0x0f
                done = True
        if not done or any((w & 0x1f) == 0x0f and (w >> 29) == 4 for w in words):
            raise ValueError('main.npdm: unexpected system call masks (already patched?)')
        words.append((4 << 29) | (new4 << 5) | 0x0f)
        blk = bytearray(d[base:base + size])
        blk[ko:ko + ks] = struct.pack('<%dI' % len(words), *words)
        struct.pack_into('<I', blk, hoff + 0x14, ks + 4)
        if name == 'ACID':
            struct.pack_into('<I', blk, 0x204, struct.unpack_from('<I', blk, 0x204)[0] + 4)
        parts[name] = bytes(blk)
    if aci_off - (acid_off + acid_sz) < 4:
        raise ValueError('main.npdm: no room after ACID')
    res = bytearray(d[:aci_off])
    res[acid_off:acid_off + len(parts['ACID'])] = parts['ACID']
    res += parts['ACI0']
    struct.pack_into('<I', res, 0x74, aci_sz + 4)
    struct.pack_into('<I', res, 0x7c, acid_sz + 4)
    return bytes(res)


def game_npdm():
    """the user's own game main.npdm: the ExeFS folder from the setup, else an exefs/ folder next to the game files (Ryujinx Extract Data puts
    RomFS and ExeFS side by side); None when there is none"""
    cands = []
    if config.GAME_EXEFS:
        cands.append(config.GAME_EXEFS / 'main.npdm')
    p = config.GAME_PAKS
    for _ in range(6):
        if p is None or p == p.parent:
            break
        p = p.parent
        cands += [p / 'exefs/main.npdm', p / 'ExeFS/main.npdm', p / 'Exefs/main.npdm']
    return next((c for c in cands if c.is_file()), None)


BUNDLED_NPDM = DIR / 'switch-main.npdm'          # 2026-12-02 (user: "cant npdm be bundled with the editor"): the game's main.npdm with exlaunch's 4 system
                                                 # calls - no code, the same 1560 bytes for every Pikmin 4 1.1.1 (= release/switch/main.npdm, which every code
                                                 # mod release already ships); used when the player's own ExeFS is not there


def npdm_bytes():
    """the Switch-ready main.npdm: made from the player's own ExeFS when it is there, else the one that comes with the editor; None when neither"""
    src = game_npdm()
    if src:
        try:
            return switch_npdm(src.read_bytes())
        except ValueError:
            pass
    return BUNDLED_NPDM.read_bytes() if BUNDLED_NPDM.is_file() else None


def npdm_status():
    """the Switch main.npdm a build uses: the player's own when it works, else the one that comes with the editor (no setup step since 2026-12-02)"""
    src = game_npdm()
    if src:
        try:
            switch_npdm(src.read_bytes())
            return {'ok': True, 'path': str(src), 'text': 'Switch main.npdm from ' + str(src)}
        except ValueError:
            pass
    if BUNDLED_NPDM.is_file():
        return {'ok': True, 'path': str(BUNDLED_NPDM), 'text': 'Switch main.npdm comes with the editor (Pikmin 4 1.1.1)'}
    return {'ok': False, 'text': 'No Switch main.npdm in this copy of the editor: code extras run on emulators only'}


def build_code(h, mod, mod_dir: Path, log, release=False, same_mod=()):
    ids = [e['id'] for e, _ in chosen(h) if e['kind'] == 'code']
    if not ids:
        return None
    used, _ = ryujinx_slots(skip=(mod,) + tuple(same_mod))         # same_mod: the full mod / its tests (only one of them is on)
    want = h.get('extrasSlot')
    free = [s for s in (9, 8, 6, 5, 2, 1, 3, 4, 7) if s not in used]          # never 0: the game's own subsdk0
    slot = int(want) if want is not None and str(want) != '' else (free[0] if free else None)
    if slot is None:
        raise RuntimeError('no free code slot (subsdk1-9 are all used by enabled emulator mods): turn one off in the emulator')
    if slot == 0:
        raise RuntimeError('code slot subsdk0 is the game\'s own: pick 1-9')
    if slot in used:
        log('  NOTE: code slot subsdk%d is also used by %s (enabled in the emulator): only one of them can run' % (slot, ', '.join(used[slot])))
    src = DIR / ('extras-%s.nso' % ('release' if release else 'test'))
    if not src.exists():
        raise RuntimeError('the code extras module is missing (%s): reinstall the editor' % src.name)
    missing = [i for i in ids if i not in _module_ids()]
    if missing:
        raise RuntimeError('these extras are not in the extras module: %s' % ', '.join(missing))
    ex = mod_dir / 'exefs'
    ex.mkdir(parents=True, exist_ok=True)
    (ex / ('subsdk%d' % slot)).write_bytes(patch_module(src.read_bytes(), set(ids)))
    np = npdm_bytes()
    note = ''
    if np:
        (ex / 'main.npdm').write_bytes(np)
        note = ' + main.npdm for a real Switch'
    else:
        note = ' (no main.npdm: runs in emulators; a real Switch needs it)'
    log('  code extras: %s -> exefs/subsdk%d%s%s' % (', '.join(BY_ID[i]['name'] for i in ids), slot, ' (release: no log text)' if release else '', note))
    return {'slot': slot, 'mods': ids, 'file': 'exefs/subsdk%d' % slot, 'npdm': bool(np)}
