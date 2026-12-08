"""p4kit save: look at and change a Pikmin 4 story save (single.sav) (free-rein project 2026-11-20).

    python3 -m p4kit save show single.sav
    python3 -m p4kit save set  single.sav [--sparklium N] [--raw-material N] [--glow-seeds N]
                                          [--pikmin COLOUR=LEAF[,BUD,FLOWER] ...] [--out FILE]

single.sav is one save slot's story file (Ryujinx: .../bis/user/save/<id>/0/A/single.sav for slot A; the other files of the slot are not
touched). `set` writes a copy of the original next to it first (single.sav.bak, or .bak2 ... if that exists), then the changed save, and
reads it back to check. Close the game (or at least go to the title screen) before changing a save, and keep your own backup.
COLOUR: red blue yellow rock wing purple white ice glow. Values (from the save's own fields):
  sparklium     FamePoint                          raw material   PiecesNum[1] (index 1 holds the count in real saves; 0 stays 0)
  glow seeds    PhotonBallNum                      Pikmin limit   StorySummary.MaxPikmins (shown only)
  Onion Pikmin  StorySummary.OnyonPikminNum[colour].Num[0..2] = leaf, bud, flower (colours in EPikminColor order)
"""
import argparse, shutil, sys
from pathlib import Path
from . import gvas

COLOURS = ['red', 'blue', 'yellow', 'rock', 'wing', 'purple', 'white', 'ice', 'bean', 'glow']      # EPikminColor 0..9 (bean: cut type)


def _prop(holder, name):
    for p in holder.props:
        if p.name == name:
            return p
    raise KeyError(name)


def _onion(save):
    ss = _prop(save, 'StorySummary').value
    return _prop(ss, 'OnyonPikminNum').value.items                 # [colour] -> StructValue with Num (array of 4 ints)


def read(save):
    ss = _prop(save, 'StorySummary').value
    out = {'day': _prop(ss, 'Day').value, 'sparklium': _prop(save, 'FamePoint').value,
           'raw_material': _prop(save, 'PiecesNum').value.items[1], 'glow_seeds': _prop(save, 'PhotonBallNum').value,
           'pikmin_limit': _prop(ss, 'MaxPikmins').value, 'onion': {}}
    for i, c in enumerate(COLOURS):
        nums = _prop(_onion(save)[i], 'Num').value.items
        out['onion'][c] = list(nums[:3])
    return out


def show(info):
    print('day %d   sparklium %d   raw material %d   glow seeds %d   Pikmin limit %d' %
          (info['day'], info['sparklium'], info['raw_material'], info['glow_seeds'], info['pikmin_limit']))
    print('Pikmin in the Onions (leaf / bud / flower):')
    for c, (l, b, f) in info['onion'].items():
        if c == 'bean' and not (l or b or f):
            continue
        print('  %-7s %5d %5d %5d   (%d)' % (c, l, b, f, l + b + f))


def main(argv=None):
    ap = argparse.ArgumentParser(prog='python3 -m p4kit save', description='Look at / change a Pikmin 4 story save (single.sav).')
    ap.add_argument('what', choices=['show', 'set'])
    ap.add_argument('file')
    ap.add_argument('--sparklium', type=int)
    ap.add_argument('--raw-material', type=int)
    ap.add_argument('--glow-seeds', type=int)
    ap.add_argument('--pikmin', action='append', default=[], help='COLOUR=LEAF[,BUD,FLOWER], e.g. red=100 or blue=0,0,50')
    ap.add_argument('--out', help='write here instead of over the file')
    a = ap.parse_args(argv)
    f = Path(a.file).expanduser()
    raw = f.read_bytes()
    save = gvas.Save(raw)
    if a.what == 'show':
        show(read(save))
        return
    changed = []
    if a.sparklium is not None:
        _prop(save, 'FamePoint').value = max(0, a.sparklium); changed.append('sparklium')
    if a.raw_material is not None:
        _prop(save, 'PiecesNum').value.items[1] = max(0, a.raw_material); changed.append('raw material')
    if a.glow_seeds is not None:
        _prop(save, 'PhotonBallNum').value = max(0, a.glow_seeds); changed.append('glow seeds')
    for spec in a.pikmin:
        if '=' not in spec:
            raise SystemExit('--pikmin wants COLOUR=LEAF[,BUD,FLOWER], got %s' % spec)
        c, v = spec.split('=', 1)
        c = c.strip().lower()
        if c not in COLOURS:
            raise SystemExit('unknown colour %s (one of %s)' % (c, ', '.join(COLOURS)))
        vals = [max(0, int(x)) for x in v.split(',')]
        nums = _prop(_onion(save)[COLOURS.index(c)], 'Num').value.items
        for k, x in enumerate(vals[:3]):
            nums[k] = x
        changed.append('%s Pikmin' % c)
    if not changed:
        raise SystemExit('nothing to change (see --help)')
    new = save.bytes()
    check = read(gvas.Save(new))                                       # read it back before writing anything
    out = Path(a.out).expanduser() if a.out else f
    if out == f:
        bak = f.with_name(f.name + '.bak'); k = 2
        while bak.exists():
            bak = f.with_name(f.name + '.bak%d' % k); k += 1
        shutil.copy2(f, bak)
        print('original kept as %s' % bak)
    out.write_bytes(new)
    print('changed: %s -> %s' % (', '.join(changed), out))
    show(check)


if __name__ == '__main__':
    main()
