"""p4kit: Pikmin 4 (1.1.1, UE 4.26) file tools.

    python3 -m p4kit extract   game files (or a mod's copy) as plain .uasset/.uexp
    python3 -m p4kit dump      a package as readable JSON (properties, data-table rows)
    python3 -m p4kit patch     change values with a small JSON patch file and pack the result as a mod
    python3 -m p4kit merge     make mods that change the same game files work together
    python3 -m p4kit text      a text table (.locres) as JSON
    python3 -m p4kit doctor    find mods that get in each other's way (code slots, containers, same game files)
    python3 -m p4kit save      look at / change a story save (Sparklium, raw material, glow seeds, Onion Pikmin)
    python3 -m p4kit modset    switch a mod on with the mods it needs (Ryujinx), keep rival modes off, named mod sets

`python3 -m p4kit <command> --help` for each one.
"""
import sys


def text_main(argv):
    import argparse, json
    from pathlib import Path
    from . import locres as L
    ap = argparse.ArgumentParser(prog='python3 -m p4kit text', description='Print a .locres text table as JSON: {namespace: {key: text}}')
    ap.add_argument('file')
    a = ap.parse_args(argv)
    t = L.Locres(Path(a.file).read_bytes())
    print(json.dumps({ns: {k[0]: k[2] for k in keys} for ns, keys in t.ns}, indent=1, ensure_ascii=False))


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ('-h', '--help', 'help'):
        print(__doc__)
        return
    cmd, rest = sys.argv[1], sys.argv[2:]
    if cmd == 'extract':
        from .extract import main as m
        m(rest)
    elif cmd == 'dump':
        from .dump import main as m
        m(rest)
    elif cmd == 'patch':
        from . import patch
        sys.argv = ['python3 -m p4kit patch'] + rest
        patch.main()
    elif cmd == 'save':
        from .save import main as m
        m(rest)
    elif cmd == 'modset':
        from .modset import main as m
        m(rest)
    elif cmd == 'doctor':
        from .doctor import main as m
        m(rest)
    elif cmd == 'merge':
        from . import merge
        sys.argv = ['python3 -m p4kit merge'] + rest
        merge.main()
    elif cmd == 'text':
        text_main(rest)
    else:
        print('unknown command %r\n' % cmd)
        print(__doc__)
        sys.exit(2)


if __name__ == '__main__':
    main()
