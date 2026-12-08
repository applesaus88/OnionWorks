"""Extract a Pikmin 3 Deluxe enemy into a work folder: raw files, geometry + skeleton (bfresdump), animations (bfresanim + evaluator),
textures (bntx), parsed parameter files. Everything the definition's `source` section needs."""
import json, subprocess, sys, shutil
from pathlib import Path
from . import szs, p3text
_SSD = __import__('pathlib').Path(__file__).resolve().parents[3]      # the drive / folder that holds pikmin4-modkit

FW = Path(__file__).resolve().parent.parent
DOTNET = FW.parent / 'tools/dotnet10/dotnet'
BFRESDUMP = FW / 'tools/bfresdump/out/bfresdump.dll'
BFRESANIM = FW / 'tools/bfresanim/out/bfresanim.dll'
P3_ROMFS = (_SSD / 'pikmin3/romfs/CMCmn')
BNTX = (_SSD / 'pikmin3/tools/bntx.py')


def _dn(*args, log=print):
    import os
    env = dict(os.environ, DOTNET_CLI_HOME='/tmp/dn', DOTNET_NOLOGO='1', DOTNET_SYSTEM_GLOBALIZATION_INVARIANT='1', LC_ALL='C')   # invariant culture: '0.5', never the Dutch '0,5' (material colours were unreadable lists)
    r = subprocess.run([str(DOTNET)] + [str(a) for a in args], capture_output=True, text=True, env=env)
    if r.returncode:
        raise RuntimeError('dotnet failed: %s\n%s' % (args[0], (r.stdout + r.stderr)[-600:]))
    return r.stdout


def extract(archive: str, work: Path, log=print):
    """archive e.g. 'crystal_frog' (romfs/CMCmn/enemy/<archive>.szs and <archive>_indirect.szs), or '<folder>/<name>' for another romfs folder
    (e.g. 'object/pull_plant', the Flukeweed). Returns dict of paths + parsed data."""
    work.mkdir(parents=True, exist_ok=True)
    raw = work / 'raw'
    raw.mkdir(exist_ok=True)
    folder, _, archive = archive.rpartition('/')
    read = []
    for suffix in ('', '_indirect'):
        p = P3_ROMFS / (folder or 'enemy') / (archive + suffix + '.szs')
        if not p.exists():
            if suffix == '':
                raise FileNotFoundError(p)
            continue
        read.append('CMCmn/%s/%s%s.szs' % (folder or 'enemy', archive, suffix))
        for name, data in szs.read_szs(p).items():
            dst = raw / Path(name).name
            dst.write_bytes(data)
    (work / 'source.json').write_text(json.dumps({'archives': read}))      # p3content: the archives behind this work folder (no-Pikmin-3-data release)
    bfres = raw / 'model.bfres'
    if not bfres.exists():
        raise FileNotFoundError('no model.bfres in ' + archive)
    out = {'work': str(work), 'raw': str(raw)}
    geo = work / 'geo.json'
    anims = work / 'anims.json'
    pose = work / 'pose.json'
    if not geo.exists():
        log('  p3: dumping geometry + skeleton')
        _dn(BFRESDUMP, bfres, geo)
    mat = work / 'matanims.json'
    if not mat.exists():                                      # material (texture SRT / shader parameter) animations, e.g. the Phosbat eyelid per clip
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td) / 'g.json'
            _dn(BFRESDUMP, bfres, tmp)
            mat.write_text(json.dumps(json.loads(tmp.read_text()).get('matAnimData') or []))
        log('  p3: material animations dumped (%s)' % mat.name)
    if not anims.exists():
        log('  p3: dumping animation curves')
        _dn(BFRESANIM, bfres, anims)
    if not pose.exists():
        from . import p3anim
        p3anim.evaluate(anims, pose)
    tex = work / 'tex'
    if not tex.exists() or not any(tex.glob('*.png')):
        log('  p3: decoding textures')
        tex.mkdir(exist_ok=True)
        r = subprocess.run([sys.executable, str(BNTX), str(bfres), str(tex)], capture_output=True, text=True)
        if r.returncode:
            log('  p3: texture decode warning: ' + (r.stdout + r.stderr)[-300:])
    out.update(geo=str(geo), anims=str(anims), pose=str(pose), tex=str(tex))
    out['params'] = {}
    for f in raw.glob('*.txt'):
        try:
            out['params'][f.stem] = p3text.flatten(p3text.parse_file(f))
        except Exception as ex:
            log('  p3: could not parse %s: %s' % (f.name, ex))
    json.dump(out['params'], open(work / 'params_flat.json', 'w'), indent=1)
    return out
