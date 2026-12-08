"""Pack edited legacy assets into a Pikmin 4 mod folder for Ryujinx.

    python3 -m p4kit.build_mod <edited-assets-dir> <mod-name>

<edited-assets-dir> mirrors the game layout (Carrot4/Content/Carrot4/...) and
holds only the .uasset/.uexp files you changed. The result is written to
mods/<mod-name>/romfs/Carrot4/Content/Paks/Carrot4-Switch_P.{utoc,ucas,pak};
copy mods/<mod-name> into Ryujinx's mods/contents/0100B7C00933A000/ folder.
The "_P" suffix makes the game load these files over its own copies.
"""
import argparse
import shutil
import subprocess
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
RETOC = KIT / 'tools/retoc_cli-aarch64-apple-darwin/retoc'
try:                                   # the platform's own retoc (Mac or Windows build, PATH, P4_RETOC): p4kit.merge's finder
    from .merge import RETOC as _R
    RETOC = _R or RETOC
except ImportError:
    pass


def build(assets, name, pak='Carrot4-Switch_P'):
    """pak: container name; must end in _P. Use distinct names so several data mods can be active."""
    paks = KIT / 'mods' / name / 'romfs/Carrot4/Content/Paks'
    tmp = paks.with_name('Paks.building')
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    # build into a temporary folder first, so a failed build leaves the old mod untouched
    subprocess.run([str(RETOC), 'to-zen', '--version', 'UE4_26', str(assets),
                    str(tmp / (pak + '.utoc'))], check=True)
    if paks.exists():
        shutil.rmtree(paks)
    tmp.rename(paks)
    return paks


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('assets', type=Path)
    parser.add_argument('name')
    args = parser.parse_args()
    print('Mod written to', build(args.assets, args.name))


if __name__ == '__main__':
    main()
