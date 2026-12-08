"""'Made with OnionWorks' in every mod the editor builds (user 2026-12-08: "have every mod say that it was made with OnionWorks in their code"):
  - the code extras module: kMadeWith line, logged "[OnionWorks] ..." at game start (share/make_extras_module.py)
  - every map container: the small .pak next to the .utoc / .ucas (retoc writes it empty: V11, mount ../../../, 0 files) is written again
    with repak, same version and mount point, holding Carrot4/Content/OnionWorks/MadeWithOnionWorks.txt - the game never opens it
  - release zips: the zip comment"""
import re, shutil, subprocess
from pathlib import Path
from . import config

MAKERS = 'Piook8, Applesaus88 and K'


def version():
    try:
        return re.search(r"^VERSION = '([^']+)'", (config.EDITOR / 'share/make_share.py').read_text(), re.M).group(1)
    except Exception:
        return ''


def text():
    v = version()
    return 'Made with OnionWorks%s by %s' % ((' ' + v) if v else '', MAKERS)


def mark_pak(paks: Path, pak: str, log=print):
    """the container's .pak again, with the marker file; on any problem the empty .pak retoc made stays (the mod works the same)"""
    stub = paks / (pak + '.pak')
    if not stub.exists():
        return False
    work = paks.parent / ('_madewith_' + pak)
    try:
        shutil.rmtree(work, ignore_errors=True)
        d = work / pak / 'Carrot4/Content/OnionWorks'
        d.mkdir(parents=True)
        (d / 'MadeWithOnionWorks.txt').write_text(text() + '\n')
        r = subprocess.run([str(config.REPAK), 'pack', '--version', 'V11', '--mount-point', '../../../', '-q', str(work / pak)],
                           capture_output=True, text=True, timeout=60)
        made = work / (pak + '.pak')
        if r.returncode != 0 or not made.exists():
            log('  note: the "made with OnionWorks" mark was not added (%s)' % ((r.stderr or r.stdout).strip()[:200]))
            return False
        shutil.move(str(made), str(stub))
        return True
    except Exception as ex:
        log('  note: the "made with OnionWorks" mark was not added (%s)' % ex)
        return False
    finally:
        shutil.rmtree(work, ignore_errors=True)
