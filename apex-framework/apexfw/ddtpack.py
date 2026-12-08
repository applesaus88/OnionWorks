"""The mod's ddt/ folder: what Dandori Desktop needs to place this creature (proposed format, version 1).

  ddt/creature.json   id, name, class path, the game creature it is built on, file list
  ddt/template.json   one placement (ActorGenerator, P4UassetEditor JSON) of the creature: a real game placement of the base creature,
                      class path swapped - its saved component data fits because the class is a copy of the base class
  ddt/entity.json     the same placement as one entry of DDT's src/api/entityData.json (field -> [value]), so DDT can use it as it is
  ddt/rows.json       the creature's rows for the game tables DDT packs (DT_TekiParameter, DT_ActorTexture), P4UassetEditor JSON
  ddt/icon.png        256 x 256 map / menu icon (DDT's creature icon format)

Decoding uses a copy of DDT's encoder (tools/ddt/encoder, DDT's bundled object list) through Wine; the raw packages are taken with
retoc `get` (package id = CityHash64 of the lowercase UTF-16 path)."""
import json, shutil, subprocess
from pathlib import Path
_SSD = __import__('pathlib').Path(__file__).resolve().parents[3]      # the drive / folder that holds pikmin4-modkit

FW = Path(__file__).resolve().parent.parent
ENC = FW.parent / 'tools/ddt/encoder/P4UassetEditor'
RETOC = FW.parent / 'tools/retoc_cli-aarch64-apple-darwin/retoc'
GAME = (_SSD / 'pikmin4-project/update111/romfs_paks/Carrot4-Switch.utoc')
WINEPREFIX = str(_SSD / 'DandoriDesktop-mac/wineprefix')
TABLES = ('Core/GActor/DT_TekiParameter', 'Core/GActor/DT_ActorTexture')


def _get(utoc, rel, out):
    import cityhash
    cid = cityhash.CityHash64(('/game/carrot4/' + rel).lower().encode('utf-16le')).to_bytes(8, 'little').hex() + '00000002'
    out.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([str(RETOC), 'get', str(utoc), cid, str(out)], capture_output=True, text=True)
    if r.returncode or not out.exists() or not out.stat().st_size:
        raise RuntimeError('retoc get %s from %s failed: %s' % (rel, utoc, r.stderr[-200:]))


def _decode(jobs):
    """jobs: [(utoc, relative package path)] -> {relative path: decoded JSON}"""
    for d in (ENC / '_INPUT/Carrot4', ENC / '_EDIT/Carrot4'):
        shutil.rmtree(d, ignore_errors=True)
    for utoc, rel in jobs:
        _get(utoc, rel, ENC / '_INPUT/Carrot4' / (rel + '.uasset'))
    env = dict(__import__('os').environ, WINEPREFIX=WINEPREFIX, WINEDEBUG='-all', MVK_CONFIG_LOG_LEVEL='0')
    r = subprocess.run(['wine', 'main.exe', 'decode'], cwd=str(ENC / 'P4UassetEditor'), env=env, capture_output=True, text=True)
    out = {rel: json.loads((ENC / '_EDIT/Carrot4' / (rel + '.json')).read_text()) for _, rel in jobs}
    shutil.rmtree(ENC / '_INPUT/Carrot4', ignore_errors=True); shutil.rmtree(ENC / '_EDIT/Carrot4', ignore_errors=True)
    return out


def _icon(src, dst):
    from PIL import Image
    im = Image.open(src).convert('RGBA')
    im.thumbnail((256, 256), Image.LANCZOS)
    canvas = Image.new('RGBA', (256, 256), (0, 0, 0, 0))
    canvas.paste(im, ((256 - im.width) // 2, (256 - im.height) // 2), im)
    canvas.save(dst)


def write(d, mod_folder, class_path, cid, log=print):
    """d: enemy definition (needs d['ddt'] = {base, template, icon}); mod_folder: the built mod; writes mod_folder/ddt/"""
    cfg = d.get('ddt') or {}
    if not cfg:
        return None
    mod_folder = Path(mod_folder)
    out = mod_folder / 'ddt'
    shutil.rmtree(out, ignore_errors=True); out.mkdir(parents=True)
    paks = sorted((mod_folder / 'romfs/Carrot4/Content/Paks').glob('*.utoc'))
    dec = _decode([(GAME, cfg['template'])] + [(paks[0], t) for t in TABLES])
    base_path = '/Game/Carrot4/Placeables/Teki/G%s.G%s_C' % (cfg['base'], cfg['base'])
    gen = next(g for g in dec[cfg['template']]['Content'][0]['ActorGeneratorList'] if g['SoftRefActorClass']['AssetPathName'] == base_path)
    gen['SoftRefActorClass']['AssetPathName'] = class_path
    for k in ('InitTransform', 'Transform'):
        gen[k]['Translation'] = {'X': 0.0, 'Y': 0.0, 'Z': 0.0}
    game_id = gen['GenerateInfo']['DebugUniqueId']           # the game placement's own id: DDT keeps ids as long digit strings and only turns those back into numbers
    gen['GenerateInfo']['DebugUniqueId'] = 0                 # the editor gives every new placement its own id
    (out / 'template.json').write_text(json.dumps(gen, indent=2))
    asp = gen['ActorSerializeParameter']
    entity = {'ExploreRateType': [gen['ExploreRateType']], 'OutlineFolderPath': [gen['OutlineFolderPath']],
              'DebugUniqueId': [str(game_id)], 'CheckComp': [asp['CheckComp']],
              'GenerateFlags': [gen['GenerateFlags']], 'SaveFlag': [gen['RebirthInfo']['SaveFlag']],
              'GeneratorVersion': [gen['GeneratorVersion']], 'AssetVersion': [gen['AssetVersion']],
              'OriginalPhysicsRadiusZ': [gen['OriginalPhysicsRadiusZ']]}
    entity.update({k: [{'Static': v.get('Static', []), 'Dynamic': v.get('Dynamic', [])}] for k, v in asp.items() if isinstance(v, dict) and ('Static' in v or 'Dynamic' in v)})
    (out / 'entity.json').write_text(json.dumps(entity, indent=2))
    rows = {}
    for t in TABLES:
        r = [x['Rows'] for x in dec[t]['Content'] if 'Rows' in x][0]
        if cid not in r:
            raise RuntimeError('%s has no row %s' % (t, cid))
        rows[t.split('/')[-1]] = {cid: r[cid]}
    (out / 'rows.json').write_text(json.dumps(rows, indent=2))
    files = {'template': 'template.json', 'entity': 'entity.json', 'rows': 'rows.json'}
    if cfg.get('icon'):
        _icon(FW / 'enemies' / cfg['icon'], out / 'icon.png'); files['icon'] = 'icon.png'
    cid_name = class_path.rsplit('.', 1)[-1][1:-2]          # GTekP4crushblat_C -> TekP4crushblat
    (out / 'creature.json').write_text(json.dumps({
        'format': 'dandori-creature', 'version': 1,
        'id': cid_name, 'name': d['name'], 'classPath': class_path, 'cid': cid,
        'base': cfg['base'], 'category': 'Creature', 'files': files}, indent=2))
    log('  ddt/: creature %s (template from %s, %d table rows%s)' % (cid_name, cfg['template'].split('/')[-1], len(rows), ', icon' if cfg.get('icon') else ''))
    return out
