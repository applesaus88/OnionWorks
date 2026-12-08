#!/usr/bin/env python3
"""P4 Mod Merger launcher. With arguments it is the command line (python3 p4merge.py --help); without, it asks for the folders
(drag them into the window) and remembers the game folder for next time."""
import json, shlex, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from p4kit import merge  # noqa: E402

SETTINGS = HERE / 'p4merge-settings.json'


def _path(text):
    text = text.strip()
    if not text:
        return None
    for t in (text, text.strip('"\'')):                    # a pasted path with plain spaces
        if Path(t).expanduser().exists():
            return Path(t).expanduser()
    try:
        parts = shlex.split(text, posix=(sys.platform != 'win32'))   # a dragged path may be quoted or have escaped spaces
    except ValueError:
        parts = [text]
    return Path(parts[0].strip('"')).expanduser() if parts else None


def ask():
    try:
        st = json.loads(SETTINGS.read_text())
    except (OSError, ValueError):
        st = {}
    print('P4 Mod Merger: makes mods that change the same game files work together.\n')
    game = Path(st['game_paks']) if st.get('game_paks') else None
    if game and (game / 'global.utoc').exists():
        a = input('Game folder: %s\n  Press Enter to use it, or drag another folder here: ' % game)
        game = _path(a) or game
    else:
        game = _path(input('Drag the folder with the game\'s own global.utoc and Carrot4-Switch.utoc here, then press Enter:\n  '))
    if not game or not (game / 'global.utoc').exists():
        sys.exit('No global.utoc in that folder.')
    mods = []
    print('\nDrag each mod folder here (one per line). Press Enter on an empty line when done.')
    while True:
        p = _path(input('  mod %d: ' % (len(mods) + 1)))
        if p is None:
            break
        if not p.exists():
            print('    not found: %s' % p)
            continue
        mods.append(p)
    if len(mods) < 2:
        sys.exit('Give at least two mods.')
    out = mods[0].parent / 'merged'
    a = input('\nThe result goes to %s\n  Press Enter, or drag another folder here: ' % out)
    out = _path(a) or out
    try:
        SETTINGS.write_text(json.dumps({'game_paks': str(game)}))
    except OSError:
        pass
    print()
    r = merge.run([str(m) for m in mods], str(game), out=str(out))
    print()
    print(merge.format_report(r))
    print('Report saved as %s' % (out / 'merge-report.txt'))
    print('Install the folder "%s" as one more mod and keep the others enabled.' % out.name)


if __name__ == '__main__':
    if len(sys.argv) > 1:
        merge.main()
    else:
        try:
            ask()
        finally:
            if sys.stdin.isatty():
                input('\nPress Enter to close.')
