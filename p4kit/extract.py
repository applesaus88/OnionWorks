"""Get game files (or a mod's copy of them) as plain .uasset/.uexp files, to read with `dump` or change with `patch`.

    python3 -m p4kit extract --game-paks DIR DT_TekiParameter DT_OtakaraParameter --out work/game
    python3 -m p4kit extract --game-paks DIR --mod path/to/some-mod DT_TekiParameter --out work/that-mod

NAME is a file name without extension (DT_TekiParameter) or a longer piece of its path (Core/GActor/DT_TekiParameter); every game file
whose path contains '/NAME.' is written. --game-paks: the folder with the game's own global.utoc/.ucas and Carrot4-Switch.utoc/.ucas from
your own dump. --mod: take the mod's copy where it has one (its containers are read next to the game's).
"""
import shutil, tempfile
from pathlib import Path

from . import merge as M
from . import zenfix


def extract(names, game_paks, out, mod=None, log=print):
    if M.RETOC is None:
        raise SystemExit('retoc not found (tools/ next to p4kit, PATH, or P4_RETOC)')
    game_paks, out = Path(game_paks), Path(out)
    if not (game_paks / 'global.utoc').exists():
        raise SystemExit('no global.utoc in %s' % game_paks)
    work = M._workdir(game_paks)
    tmps = [work]
    try:
        for f in ('global.utoc', 'global.ucas', 'Carrot4-Switch.utoc', 'Carrot4-Switch.ucas'):
            M._link(game_paks / f, work / f)
        if mod:
            for u in sorted(Path(mod).rglob('*.utoc')):
                if not u.with_suffix('.ucas').exists():
                    continue
                ru, t = zenfix.readable(u, M.RETOC, log)
                if t:
                    tmps.append(t)
                M._link(ru, work / ru.name)
                M._link(ru.with_suffix('.ucas'), work / ru.with_suffix('.ucas').name)
        out.mkdir(parents=True, exist_ok=True)
        got = []
        for n in names:
            before = set(out.rglob('*.uasset')) | set(out.rglob('*.umap'))
            p = M._run([M.RETOC, 'to-legacy', '--version', 'UE4_26', '--no-shaders', '-f', '/%s.' % n.strip('/'), work, out])
            new = sorted((set(out.rglob('*.uasset')) | set(out.rglob('*.umap'))) - before)
            if new:
                got += new
                for f in new:
                    log('  ' + f.relative_to(out).as_posix())
            else:
                log('  %s: not found (%s)' % (n, ((p.stderr or p.stdout).strip().splitlines() or [''])[-1][:120]))
        return got
    finally:
        for t in tmps:
            shutil.rmtree(t, ignore_errors=True)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog='python3 -m p4kit extract', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('names', nargs='+')
    ap.add_argument('--game-paks', required=True)
    ap.add_argument('--mod')
    ap.add_argument('--out', required=True)
    a = ap.parse_args(argv)
    got = extract(a.names, a.game_paks, a.out, a.mod)
    print('%d files written under %s' % (len(got), a.out))


if __name__ == '__main__':
    main()
