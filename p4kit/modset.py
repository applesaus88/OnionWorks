"""Mod switchboard for Ryujinx: switch a mod together with the mods it needs, keep rival modes off, save and load named sets.

Ryujinx keeps which mods are on in .../Ryujinx/games/<title>/mods.json. This tool edits only that list (never a mod folder); a copy of
the list is kept next to it as mods.json.before-modset before every change. Close Ryujinx first, or restart the game afterwards.

    python3 -m p4kit modset show                       which mods are on (and known pairs that are only half on)
    python3 -m p4kit modset list                       every battle mode and main install, on or off
    python3 -m p4kit modset use bounty-hunt            switch it on with its data mod; other battle modes off
    python3 -m p4kit modset off bounty-hunt            switch it and its data mod off
    python3 -m p4kit modset save "battle night"        remember the mods that are on now under a name
    python3 -m p4kit modset load "battle night"        switch exactly that set on (everything else off)
    python3 -m p4kit modset sets                       the saved sets
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

TITLE = '0100b7c00933a000'
# a mod -> the mods it needs (data halves of the free-rein modes)
NEEDS = {'wild-battles': ['wild-creatures', 'wild-shared'], 'wild-nights': ['wild-creatures', 'wild-shared'], 'wild-world': ['wild-creatures', 'wild-shared', 'wild-variants'], 'wild-garden': ['wild-creatures', 'wild-shared'], 'boss-garden': ['wild-creatures', 'wild-shared'], 'wild-caves': ['wild-creatures', 'wild-shared'], 'wild-variants': ['wild-creatures', 'wild-shared'], 'picnic-raid': ['wild-creatures', 'wild-shared'], 'party-box': ['wild-creatures', 'wild-shared'], 'sky-raid': ['dirigibug', 'dirigibug-model'], 'powder-keg': ['wild-creatures', 'wild-shared'], 'bomb-bay': ['dirigibug', 'dirigibug-model'], 'dirigibug': ['dirigibug-model'], 
    'battle-pack': ['pack-arenas'], 'bingo-battle': ['bingo-arenas'], 'tug-of-war': ['tug-arenas'], 'ctf': ['flag-arenas'],
    'last-squad': ['survival-arenas'], 'boss-rush': ['rush-arenas'], 'wild-boss-rush': ['boss-rush', 'wild-rush-arenas', 'wild-creatures', 'wild-shared'],
}
# only one of these at a time: they all change Dandori Battle (code) or its spawn tables (data)
BATTLE = ['battle-pack', 'bingo-battle', 'tug-of-war', 'ctf', 'last-squad', 'dandori-race', 'king-of-the-hill', 'raid-battle',
          'tag-battle', 'boss-rush', 'wild-boss-rush', 'bloom-race', 'bounty-hunt', 'closing-ring', 'hot-potato', 'knockout-battle', 'domination', 'horde-battle']
# challenge levels: they all replace Last-Frost Cavern - one at a time
CHALLENGES = ['boss-garden', 'boot-room', 'picnic-blanket', 'homework-desk', 'garage-workbench', 'front-hallway', 'under-the-sink', 'shelf-climb', 'gutter-run', 'fireplace-hearth', 'games-night', 'train-set', 'rainy-doorstep', 'vegetable-patch', 'garden-wall', 'soil-heap', 'rain-barrel', 'strawberry-tower', 'bird-table', 'ball-pit-maze', 'doll-house', 'block-city', 'toy-chest', 'sandcastle', 'tide-pools', 'boardwalk', 'building-site', 'paint-shop', 'scaffold', 'wild-garden', 'random-challenge', 'bomb-bay', 'powder-keg', 'party-box', 'picnic-raid']
# new battle arenas: each replaces a DIFFERENT arena's map, all can be on together
ARENAS = ['patio-clash', 'sandpit-showdown', 'toy-room-rumble', 'flowerbed-fray', 'stove-top-duel', 'tile-floor-finale']
# the random arenas (samples/make_random_arena.py): random-arena-N replaces the same game arena as the N-th themed arena above
# (2026-11-21: groups, not pairs - Sky Raid also replaces Trial Run, as patio-clash and random-arena-1)
EXTRA_ARENAS = {'sky-raid': 'patio-clash'}         # extra arena mod -> the themed arena whose game arena it replaces too
_groups = [[_n, 'random-arena-%d' % (_k + 1)] + [x for x, y in EXTRA_ARENAS.items() if y == _n] for _k, _n in enumerate(ARENAS)]
SAME_ARENA = {m: [o for o in g if o != m] for g in _groups for m in g}
ARENAS = ARENAS + ['random-arena-%d' % (_k + 1) for _k in range(6)] + list(EXTRA_ARENAS)
# the Fun Pack holds these one-by-one mods: running both doubles their effect
SAME_SLOT = {'wild-mode': ['wild-creatures', 'wild-chaos'], 'wild-creatures': ['wild-mode', 'wild-chaos'], 'wild-chaos': ['wild-creatures', 'wild-mode']}   # code mods in the same exefs slot (subsdk2): one at a time
# 2026-11-23: every code mod in the same exefs slot is one-at-a-time, worked out from tools/release_codemods.py (Battle Pack shared subsdk2
# with the Wild family; Elite Creatures shares subsdk4 with Dandori Race / Tag / King of the Hill / Last Squad) + the mods not released there
_EXTRA_SLOTS = {'bean-pikmin': 2, 'unlock-npcs': 6, 'build-unlock': 3, 'raw-material-100': 4, 'pikmin-advance': 7, 'drone-freecam': 7, 'aim-fix': 8,
                'mud-footprints': 3, 'base-items': 4, 'glow-pikmin-v1.5': 9}
def _slot_groups():
    import importlib.util, os
    slots = dict(_EXTRA_SLOTS)
    try:
        f = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools', 'release_codemods.py')
        spec = importlib.util.spec_from_file_location('_rc', f); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        for rel, (code, slot, _data, _v, _t) in m.MODS.items():
            if code and slot:
                slots[code] = slot
    except Exception:
        pass
    by = {}
    for n, sl in slots.items():
        by.setdefault(sl, []).append(n)
    for n, sl in slots.items():
        SAME_SLOT.setdefault(n, [])
        SAME_SLOT[n] = sorted(set(SAME_SLOT[n]) | {o for o in by[sl] if o != n})
_slot_groups()
FUN_PACK_HAS = ['chaos-mode', 'practice-kit', 'big-head', 'size-party', 'pikmin-chatter', 'health-bars']


def ryujinx_root():
    home = Path.home()
    for c in (home / 'Library/Application Support/Ryujinx', home / '.config/Ryujinx', home / 'AppData/Roaming/Ryujinx'):
        if (c / 'games' / TITLE / 'mods.json').exists():
            return c
    return None


def load_list(p):
    return json.loads(Path(p).read_text())


def write_list(p, data):
    p = Path(p)
    shutil.copy2(p, p.with_name('mods.json.before-modset'))
    p.write_text(json.dumps(data, indent=2))


def family(name):
    return [name] + NEEDS.get(name, [])


def set_on(data, names, on, folder):
    have = {m['name']: m for m in data['mods']}
    done = []
    for n in names:
        if n not in have:
            if not (Path(folder) / n).is_dir():
                print('  %s: no such mod folder - skipped' % n)
                continue
            have[n] = {'name': n, 'path': str(Path(folder) / n), 'enabled': False}
            data['mods'].append(have[n])
        if have[n].get('enabled') != on:
            have[n]['enabled'] = on
            done.append(n)
    return done


def main(argv=None):
    ap = argparse.ArgumentParser(prog='python3 -m p4kit modset', description=__doc__.split('\n\n')[0])
    ap.add_argument('action', choices=['show', 'list', 'use', 'off', 'save', 'load', 'sets', 'next'])
    ap.add_argument('name', nargs='?')
    ap.add_argument('--ryujinx', help='the Ryujinx data folder (found by itself on Mac, Linux and Windows)')
    a = ap.parse_args(argv)
    root = Path(a.ryujinx).expanduser() if a.ryujinx else ryujinx_root()
    if not root:
        raise SystemExit('Ryujinx data folder with a Pikmin 4 mods.json not found; pass --ryujinx <folder>')
    mj = root / 'games' / TITLE / 'mods.json'
    folder = root / 'mods' / 'contents' / TITLE
    sets_file = root / 'games' / TITLE / 'p4kit-modsets.json'
    data = load_list(mj)
    on = sorted(m['name'] for m in data['mods'] if m.get('enabled'))

    if a.action == 'show':
        print('switched on (%d):' % len(on))
        for n in on:
            print('  ' + n)
        for n in on:
            for need in NEEDS.get(n, []):
                if need not in on:
                    print('WARNING: %s is on but the mod it needs, %s, is off (python3 -m p4kit modset use %s)' % (n, need, n))
        modes = [n for n in on if n in BATTLE]
        if len(modes) > 1:
            print('WARNING: more than one battle mode on: %s - they fight over Dandori Battle' % ', '.join(modes))
        ch = [n for n in on if n in CHALLENGES]
        if len(ch) > 1:
            print('WARNING: more than one challenge level on: %s - they all replace Last-Frost Cavern' % ', '.join(ch))
        for n in on:
            for o in SAME_ARENA.get(n, []):
                if o in on and n < o:
                    print('WARNING: %s and %s are both on - they replace the same game arena' % (n, o))
        if 'fun-pack' in on:
            both = [n for n in on if n in FUN_PACK_HAS]
            if both:
                print('WARNING: the Fun Pack already holds %s - switch those off' % ', '.join(both))
        return
    if a.action == 'list':                                            # the battle modes and the main installs, on or off, and installed or not
        here = {d.name for d in folder.iterdir() if d.is_dir()} if folder.is_dir() else set()
        for title, names in (('Battle modes (one at a time)', BATTLE), ('Main installs', ['fun-pack', 'endless-descent']),
                             ('Single fun mods (inside the Fun Pack too)', FUN_PACK_HAS), ('Challenge levels (one at a time)', CHALLENGES), ('Battle arenas (one per game arena: random-arena-N pairs with the N-th)', ARENAS)):
            print(title)
            for n in names:
                state = 'ON ' if n in on else 'off'
                extra = (' + ' + ', '.join(NEEDS[n])) if n in NEEDS else ''
                print('  %s %s%s%s' % (state, n, extra, '' if n in here else '   (not installed)'))
        return
    if a.action == 'sets':
        sets = json.loads(sets_file.read_text()) if sets_file.exists() else {}
        for k, v in sets.items():
            print('%s: %s' % (k, ', '.join(v)))
        if not sets:
            print('no saved sets yet (python3 -m p4kit modset save <name>)')
        return
    if a.action == 'next':                                            # step through the challenge levels: the one that is on goes off, the next comes on
        here = {d.name for d in folder.iterdir() if d.is_dir()} if folder.is_dir() else set()
        ring = [c for c in CHALLENGES if c in here]
        if not ring:
            raise SystemExit('no challenge level installed')
        cur = [c for c in ring if c in on]
        nxt = ring[(ring.index(cur[0]) + 1) % len(ring)] if cur else ring[0]
        print('challenge %d of %d: %s' % (ring.index(nxt) + 1, len(ring), nxt))
        a.name, a.action = nxt, 'use'
    if not a.name:
        raise SystemExit('give a mod or set name')
    if a.action == 'use':
        offs = []
        if a.name in BATTLE:
            for b in BATTLE:
                if b != a.name:
                    offs += family(b)
        if a.name in CHALLENGES:
            offs += [c for c in CHALLENGES if c != a.name]
        if a.name in SAME_ARENA:
            offs += SAME_ARENA[a.name]
        if a.name == 'fun-pack':
            offs += FUN_PACK_HAS
        if a.name in FUN_PACK_HAS:
            offs.append('fun-pack')
        for n in family(a.name):
            offs += SAME_SLOT.get(n, [])
        offs = [n for n in offs if n not in family(a.name)]
        off_done = set_on(data, offs, False, folder)
        on_done = set_on(data, family(a.name), True, folder)
        write_list(mj, data)
        print('on: %s' % (', '.join(on_done) or '(already on)'))
        if off_done:
            print('off (would fight with it): %s' % ', '.join(off_done))
    elif a.action == 'off':
        done = set_on(data, family(a.name), False, folder)
        write_list(mj, data)
        print('off: %s' % (', '.join(done) or '(already off)'))
    elif a.action == 'save':
        sets = json.loads(sets_file.read_text()) if sets_file.exists() else {}
        sets[a.name] = on
        sets_file.write_text(json.dumps(sets, indent=1))
        print('saved %r: %d mods' % (a.name, len(on)))
        return
    elif a.action == 'load':
        sets = json.loads(sets_file.read_text()) if sets_file.exists() else {}
        if a.name not in sets:
            raise SystemExit('no set %r (python3 -m p4kit modset sets)' % a.name)
        want = set(sets[a.name])
        for m in data['mods']:
            m['enabled'] = m['name'] in want
        write_list(mj, data)
        print('loaded %r: %d mods on, everything else off' % (a.name, len(want)))
    print('Restart the game in Ryujinx for this to take effect.')


if __name__ == '__main__':
    main(sys.argv[1:])
