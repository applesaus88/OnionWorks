"""Paths and constants of the Pikmin 4 map editor (SSD layout by default; settings.json / environment variables move them, see SETTINGS_FILE)."""
import json, os, platform, shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
EDITOR = HERE.parent                                   # .../pikmin4-modkit/map-editor (program files; may be read-only in a shared copy)
KIT = EDITOR.parent                                    # .../pikmin4-modkit (p4kit, tools/, apex-framework/ next to the editor; a shared copy has the same layout)
SSD = KIT.parent                                       # the drive that holds the modkit (the SSD)

# settings.json (optional; ROADMAP_V3 P1, user 2026-10-21 "make it shareable"): where the game data and the user's own files are.
# P4_SETTINGS (set by the app to its user folder) or map-editor/settings.json. Nothing set = the original SSD layout below.
#   "work":      one folder for everything the editor makes (game/ unpacked data, cache/, projects/, hacks/, builds/, trash/, release/)
#   "game_paks": the game's Paks folder (v1.1.1 romfs: Carrot4/Content/Paks with global.utoc)
#   "legacy" / "assets_json" / "sdk" / "release": single folders, when they are somewhere else
SETTINGS_FILE = Path(os.environ.get('P4_SETTINGS') or EDITOR / 'settings.json')
try:
    SETTINGS = json.load(open(SETTINGS_FILE))
except Exception:
    SETTINGS = {}


def _set(key, env, default):
    v = os.environ.get(env) or SETTINGS.get(key)
    return Path(v).expanduser() if v else default


# the editor's files always live in the editor's own folder (user 2026-12-03: "have the mod folder always be in the folder of the editor. And remove
# the option to change this"): a 'work' choice in settings.json is not read any more. The original SSD layout (unpacked game in the modkit's work/)
# keeps WORK = None; a shared copy uses its map-editor folder (game/ unpacked data, cache/, projects/, hacks/, builds/, trash/, release/).
# P4_WORK stays for the tests (an empty folder = a first start).
WORK = Path(os.environ['P4_WORK']).expanduser() if os.environ.get('P4_WORK') else (None if (KIT / 'work/legacy111').exists() else EDITOR)
DATA = WORK or EDITOR                                  # the user's own files: projects/, hacks/, builds/, trash/, cache/
GAME_PAKS = _set('game_paks', 'P4_GAME_PAKS', SSD / 'pikmin4-project/update111/romfs_paks')
ASSETS_JSON = _set('assets_json', 'P4_ASSETS_JSON', WORK / 'game/assets_json' if WORK else next(        # the game's 1.1.1 data (what players run;
    (p for p in (KIT / 'work/assets_json111', SSD / 'pikmin4-decompile/assets_json') if p.is_dir()), KIT / 'work/assets_json111'))   # 1.0 only as fallback)
MAPS_ROOT = ASSETS_JSON / 'Carrot4/Content/Carrot4/Maps'
LEGACY = _set('legacy', 'P4_LEGACY', WORK / 'game/legacy111' if WORK else KIT / 'work/legacy111')   # v1.1.1 .uasset/.uexp tree (retoc to-legacy)
SDK = _set('sdk', 'P4_SDK', next((p for p in (SSD / 'pikmin4-decompile/sdk111/reflection.json', SSD / 'pikmin4-decompile/sdk/reflection.json', KIT / 'data/reflection.json') if p.exists()),
                                  KIT / 'data/reflection.json'))   # class / field names and types of the game (Game Data editor)
RELEASE = _set('release', 'P4_RELEASE', WORK / 'release' if WORK else KIT / 'release')
CACHE = DATA / 'cache'
PROJECTS = DATA / 'projects'                           # maps that are in no hack
HACKS = DATA / 'hacks'                                 # one folder per hack: hacks/<hack>/hack.json + maps/<map>/ + build/ (user 2026-10-19)
BUILDS = DATA / 'builds'
TRASH = DATA / 'trash'


def trash_spot(name):
    """a free place in the bin for <name> (user 2026-12-06: a map binned while one of the same name is already there): <name>, else <name>-2, -3 ...;
    nothing in the bin is ever overwritten"""
    TRASH.mkdir(parents=True, exist_ok=True)
    p, i = TRASH / name, 2
    while p.exists():
        stem, dot, ext = name.partition('.') if '.' in name and not name.startswith('.') else (name, '', '')
        p = TRASH / ('%s-%d%s%s' % (stem, i, dot, ext)); i += 1
    return p
BACKUPS = WORK / 'backups' if WORK else SSD / '_backups/2026-10-18 map editor release'


def save_settings(**kw):
    """write keys into settings.json (None removes a key); takes effect after a restart of the backend"""
    cur = dict(SETTINGS)
    for k, v in kw.items():
        if v is None:
            cur.pop(k, None)
        else:
            cur[k] = str(v)
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = SETTINGS_FILE.with_suffix('.tmp')
    tmp.write_text(json.dumps(cur, indent=1))
    tmp.replace(SETTINGS_FILE)
    SETTINGS.clear(); SETTINGS.update(cur)
    return cur

# temporary work folders (unpacked game data, test maps, model exports) go to the SSD, not the Mac's own temp folder (user 2026-10-20: "it is clogging up
# my computer and it should be on my SSD") - the tests and tools left 900 folders / 24 GB there. Anything older than 2 hours is cleared here.
TMP = Path(os.environ.get('P4_TMP', DATA / 'cache/tmp'))        # on the SSD, inside the editor (not the SSD's top level)


def _use_ssd_tmp():
    import tempfile, time
    try:
        TMP.mkdir(parents=True, exist_ok=True)
    except OSError:
        return                                         # SSD not there: leave the system default
    tempfile.tempdir = str(TMP)
    os.environ['TMPDIR'] = str(TMP)                    # tools started from here (retoc, dotnet, Electron tests) too
    if os.name == 'nt':
        os.environ['TMP'] = os.environ['TEMP'] = str(TMP)          # Windows tools read TMP / TEMP, not TMPDIR
    old = time.time() - 2 * 3600
    for d in TMP.iterdir():
        try:
            if d.stat().st_mtime < old:
                shutil.rmtree(d) if d.is_dir() and not d.is_symlink() else d.unlink()
        except OSError:
            pass


_use_ssd_tmp()


def project_dir(name):
    """where a map's folder is: inside its hack (hacks/<hack>/maps/<name>) or, in no hack, projects/<name>"""
    if HACKS.exists():                                 # the hack's folder first (an older editor still running may have left a copy in projects/)
        for h in HACKS.iterdir():
            m = h / 'maps' / name
            if m.exists():
                return m
    return PROJECTS / name


def all_project_dirs():
    out = []
    if HACKS.exists():
        for h in sorted(HACKS.iterdir()):
            if (h / 'maps').is_dir():
                out += [d for d in sorted((h / 'maps').iterdir()) if d.is_dir()]
    inhack = {d.name for d in out}
    if PROJECTS.exists():
        out += [d for d in sorted(PROJECTS.iterdir()) if d.is_dir() and d.name not in inhack]
    return out
UI = EDITOR / 'ui'
WINDOWS = os.name == 'nt'                              # 2026-11-10 user: "make it work for windows" (shared copy P4MapEditor-Windows)
EXE = '.exe' if WINDOWS else ''
RETOC = next((p for p in (KIT / 'tools/retoc_cli-x86_64-pc-windows-msvc/retoc.exe', KIT / 'tools/retoc_cli-aarch64-apple-darwin/retoc') if p.exists()),
             KIT / ('tools/retoc_cli-x86_64-pc-windows-msvc/retoc.exe' if WINDOWS else 'tools/retoc_cli-aarch64-apple-darwin/retoc'))
# repak: the shared copy's own (tools/repak), else this Mac's cargo install (the shared copy never had ~/.cargo: text / treasure / enemy edits failed there)
REPAK = next((p for p in (KIT / ('tools/repak/repak' + EXE), Path.home() / ('.cargo/bin/repak' + EXE)) if p.exists()), KIT / ('tools/repak/repak' + EXE))
UASSET_EDIT = KIT / 'tools/uasset-edit'
DOTNET = KIT / ('tools/dotnet10/dotnet' + EXE)
MESHEXPORT = KIT / 'tools/meshexport'
# the code extras (hack Build tab): one prebuilt exlaunch module with every extra, switched by flag bytes (backend/extras.py) - no compiler needed
EXTRAS_DIR = EDITOR / 'extras'
# the user's own ExeFS (Ryujinx: Extract Data > ExeFS): only its main.npdm is used, for the Switch-ready npdm of code extras (setup, optional)
GAME_EXEFS = _set('game_exefs', 'P4_GAME_EXEFS', None)
# settings.json also takes {"ue_root": ..., "blender": ..., "ryujinx_mods": ...} - anything not set is looked for in the usual places
def _first(*cands):
    for c in cands:
        if c and Path(c).expanduser().exists():
            return Path(c).expanduser()
    first = next((c for c in cands if c), None)          # nothing found: the first candidate that was given (so 'not found' shows a path)
    return Path(first).expanduser() if first else None
UE_ROOT = _first(SETTINGS.get('ue_root'), os.environ.get('P4_UE_ROOT'), SSD / 'UnrealEngine/UE_4.26',
                 *(('C:/Program Files/Epic Games/UE_4.26', 'D:/Program Files/Epic Games/UE_4.26', 'C:/Epic Games/UE_4.26') if os.name == 'nt' else ('/Users/Shared/Epic Games/UE_4.26',)))
# the Unreal project the cook uses: this SSD's ue/Carrot4, else one the editor makes itself in the work folder (ensure_ue_project; only the
# .uproject + a small config - everything in Content/ is written by the builds: stub materials, imported meshes, the maps)
UE_PROJECT = next((p for p in (KIT / 'ue/Carrot4/Carrot4.uproject',) if p.exists()), DATA / 'ue/Carrot4/Carrot4.uproject')
UE_CMD = UE_ROOT / ('Engine/Binaries/Win64/UE4Editor-Cmd.exe' if WINDOWS else 'Engine/Binaries/Mac/UE4Editor-Cmd') if UE_ROOT else None
_UPROJECT = """{
	"FileVersion": 3,
	"EngineAssociation": "4.26",
	"Category": "",
	"Description": "Pikmin 4 modding project (same name as the game so asset paths match: /Game/Carrot4/...)",
	"Plugins": [
		{ "Name": "PythonScriptPlugin", "Enabled": true },
		{ "Name": "EditorScriptingUtilities", "Enabled": true }
	]
}
"""
_UE_INI = '[/Script/EngineSettings.GameMapsSettings]\nEditorStartupMap=\n[/Script/Engine.RendererSettings]\nr.DefaultFeature.AutoExposure=False\n'


def ensure_ue_project():
    """make the cook's Unreal project when there is none (a shared copy): the same two files as this SSD's ue/Carrot4; True when it is there"""
    if UE_PROJECT.exists():
        return True
    try:
        (UE_PROJECT.parent / 'Config').mkdir(parents=True, exist_ok=True)
        (UE_PROJECT.parent / 'Content').mkdir(exist_ok=True)
        ini = UE_PROJECT.parent / 'Config/DefaultEngine.ini'
        if not ini.exists():
            ini.write_text(_UE_INI)
        UE_PROJECT.write_text(_UPROJECT)
        return True
    except OSError:
        return False
_RYU = {'Darwin': Path.home() / 'Library/Application Support/Ryujinx', 'Windows': Path(os.environ.get('APPDATA', Path.home())) / 'Ryujinx'}.get(platform.system(), Path.home() / '.config/Ryujinx')
RYUJINX = _first(SETTINGS.get('ryujinx'), os.environ.get('P4_RYUJINX'), _RYU)
RYUJINX_MODS = _first(SETTINGS.get('ryujinx_mods'), RYUJINX / 'mods/contents/0100b7c00933a000')
# another emulator / any folder chosen in the setup (backend/install.py): the installed-mod scans (mod enemies, conflicts, code slots) read there too
if SETTINGS.get('install_kind') in ('emulator', 'folder') and SETTINGS.get('install_dir'):
    RYUJINX_MODS = Path(SETTINGS['install_dir']).expanduser()
# Blender (optional: only for giving a custom enemy its own 3D model)
BLENDER = _first(SETTINGS.get('blender'), os.environ.get('P4_BLENDER'), None if WINDOWS else '/Applications/Blender.app/Contents/MacOS/Blender', shutil.which('blender'),
                 *sorted((str(p) for p in Path('C:/Program Files/Blender Foundation').glob('Blender*/blender.exe')), reverse=True) if WINDOWS else (),
                 'C:/Program Files/Blender Foundation/Blender 4.2/blender.exe', 'C:/Program Files/Blender Foundation/Blender 3.6/blender.exe')
def has_ue():
    return bool(UE_ROOT and UE_ROOT.exists())
def has_blender():
    return bool(BLENDER and BLENDER.exists())
GAME_VERSION = '1.1.1'
TITLE_ID = '0100B7C00933A000'

UNIT_CM = 1.0          # the game works in Unreal units = centimetres
# Pikmin 4 gameplay dimensions in Unreal units (used by the walkability checks). Estimates, editable per project.
AGENTS = {
    'pikmin':  {'radius': 20.0,  'height': 45.0,  'max_slope_deg': 50.0, 'step': 25.0},
    'captain': {'radius': 45.0,  'height': 140.0, 'max_slope_deg': 45.0, 'step': 40.0},
    'oatchi':  {'radius': 90.0,  'height': 150.0, 'max_slope_deg': 55.0, 'step': 60.0},
}
MAX_MESH_VERTS = 65535          # the game's meshes use 16-bit index buffers
SWITCH_BUDGET = {'triangles': 2_500_000, 'texture_mb': 600, 'draw_calls': 3500}
