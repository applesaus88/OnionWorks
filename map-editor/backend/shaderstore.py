"""Saved shaders of imported mods (user 2026-11-10: "Can we save the shaders somewhere when it got imported into the editor?").

Every import of a mod that brings its own shader library (a tsuchi / Kadan map with its own base materials) keeps a copy here, outside the
project, so it survives when the project is deleted and other projects can use it:

  <work folder>/shaders/<mod id>/
      index.json                         mod, name, version, imported, the libraries (shader maps each) and the materials (class, parent)
      <ShaderArchive-...-GLSL_SWITCH.ushaderbytecode>
      Carrot4/Content/...                the mod's materials and the textures they use (plain .uasset / .uexp / .ubulk files)

A build that needs the shaders of a mod (tsuchi.build_step) takes them from its project, else from here."""
import json, re, shutil, sys, time
from pathlib import Path
from . import config

if str(config.KIT) not in sys.path:
    sys.path.insert(0, str(config.KIT))

ROOT = config.DATA / 'shaders'
MATERIAL_CLASSES = ('Material', 'MaterialInstanceConstant', 'MaterialFunction', 'MaterialParameterCollection')
TEXTURE_CLASSES = ('Texture2D', 'TextureCube', 'Texture2DArray', 'LightMapTexture2D')


def _safe(s):
    """one folder name: no slashes, never '.' or '..' (leading / trailing dots go)"""
    return re.sub(r'[^A-Za-z0-9_.-]', '_', s or 'mod').strip('.') or 'mod'


def _class_of(f: Path):
    from p4kit.uasset import Package
    try:
        p = Package.load(f)
        return p.exports[0]['class'].split('.')[-1] if p.exports else None, p
    except Exception:
        return None, None


def save(files: Path, mod_id, name=None, version=None, log=print):
    """copy the shader libraries + materials + textures found in an imported mod's plain files (files = folder with Carrot4/Content/...,
    tsuchi/...); returns the index, or None when the mod has no shader library of its own"""
    from . import shaderlib
    libs = sorted(files.rglob('*.ushaderbytecode'))
    if not libs:
        return None
    dst = ROOT / _safe(mod_id)
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    index = {'mod': mod_id, 'name': name or mod_id, 'version': version, 'imported': time.strftime('%F %T'), 'libraries': [], 'materials': [], 'textures': 0}
    for f in libs:
        shutil.copy2(f, dst / f.name)
        try:
            n = len(shaderlib.Library(f.read_bytes()).maps)
        except ValueError as ex:
            n = None
            log('  note: shader library %s could not be read: %s' % (f.name, ex))
        index['libraries'].append({'file': f.name, 'shaderMaps': n, 'size': f.stat().st_size})
    content = next((p for p in files.rglob('Content') if p.is_dir() and p.parent.name == 'Carrot4'), None)
    if content:
        for f in sorted(content.rglob('*.uasset')):
            cls, pkg = _class_of(f)
            if cls not in MATERIAL_CLASSES + TEXTURE_CLASSES:
                continue
            rel = f.relative_to(files)
            for part in (f, f.with_suffix('.uexp'), f.with_suffix('.ubulk')):
                if part.exists():
                    (dst / rel).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(part, dst / rel.with_suffix(part.suffix))
            if cls in TEXTURE_CLASSES:
                index['textures'] += 1
                continue
            parent = None
            try:
                from p4kit import properties as PR
                b = PR.decode_export(pkg, pkg.exports[0])
                pp = next((x for x in (b.props or []) if x.name == 'Parent'), None)
                parent = pkg.object_path(pp.value.index) if pp is not None else None
            except Exception:
                pass
            game_path = '/Game/' + rel.relative_to('Carrot4/Content').with_suffix('').as_posix()
            index['materials'].append({'path': game_path, 'class': cls, 'parent': parent})
    (dst / 'index.json').write_text(json.dumps(index, indent=1))
    own = [m for m in index['materials'] if m['class'] == 'Material']
    log('  shaders saved: %s (%d shader maps, %d own base material%s, %d material instances, %d textures) -> %s' % (
        ', '.join(l['file'] for l in index['libraries']), sum(l['shaderMaps'] or 0 for l in index['libraries']), len(own), '' if len(own) == 1 else 's',
        len(index['materials']) - len(own), index['textures'], dst))
    return index


def listing():
    out = []
    if ROOT.exists():
        for d in sorted(ROOT.iterdir()):
            try:
                ix = json.loads((d / 'index.json').read_text())
            except Exception:
                continue
            ix['folder'] = str(d)
            ix['size'] = sum(f.stat().st_size for f in d.rglob('*') if f.is_file())
            out.append(ix)
    return out


def libraries(mod_id):
    """the saved shader library files of a mod ([] when none are saved)"""
    d = ROOT / _safe(mod_id)
    return [str(f) for f in sorted(d.glob('*.ushaderbytecode'))] if d.exists() else []


def remove(mod_id):
    d = ROOT / _safe(mod_id)
    if d.exists():
        shutil.rmtree(d)
        return {'removed': True}
    return {'removed': False}
