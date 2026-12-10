"""Pictures of the game's maps for the pickers: the game's own photo of an area / cave floor (UI/Common/Thumbnail) and its radar map
(UI/InGame/RadarMap), cut down to small JPEGs in cache/mappics.

  pic_path(level, kind, mode)   level = 'Area003' / 'Cave004_F01' / a map id; kind 'photo' | 'radar'; mode 'night' / 'hero' picks that photo
"""
import re
from pathlib import Path
from PIL import Image

from . import config, modeltex as MT

OUT = config.CACHE / 'mappics'


def _photo_names(base, mode):
    m = re.match(r'(Area\d+)$', base)
    if m:
        first = {'night': 'T10', 'hero': 'T01'}.get(mode or '', 'T00')
        return ['T_ui_Thumbnail_%s_%s_%02d_D' % (base, t, i) for t in (first, 'T00', 'T10', 'T01') for i in range(4)]
    m = re.match(r'(Cave\d+)_F(\d+)$', base)
    if m:
        cave, fl = m.group(1), int(m.group(2))
        return ['T_ui_Thumbnail_%s_F%02d_%02d_D' % (cave, f, i) for f in (fl, 0, 1) for i in range(3)]
    if re.match(r'DDB_AI\d+$', base):                     # Dandori Battle arenas
        return ['T_ui_Thumbnail_%s_%02d_D' % (base, i) for i in range(3)]
    return []


# the pictures are game textures: exported from the unpacked game the first time one is missing (2026-12-03: they lived only in the cache - a
# fresh setup, or a lost cache, showed broken pictures in the mod list). One run for all of them (first photo of every area / cave floor /
# arena + every floor's radar map, about 200), then remembered, so a picture the game does not have is not asked for again.
import threading
_LOCK = threading.Lock()
_DONE = OUT / '.exported-v1'


def _game_pics():
    ui = config.LEGACY / 'Carrot4/Content/Carrot4/UI'
    out = []
    th = ui / 'Common/Thumbnail'
    for d in ('Area', 'Cave', 'DDB_AI'):
        if (th / d).is_dir():
            out += ['/Game/Carrot4/UI/Common/Thumbnail/%s/%s' % (d, f.stem) for f in sorted((th / d).glob('T_ui_Thumbnail_*_00_D.uasset'))]
    rm = ui / 'InGame/RadarMap/UMG/Map'
    if rm.is_dir():
        for d in sorted(rm.iterdir()):
            if (d / ('T_ui_Map_%s_D.uasset' % d.name)).exists():
                out.append('/Game/Carrot4/UI/InGame/RadarMap/UMG/Map/%s/T_ui_Map_%s_D' % (d.name, d.name))
    return out


_TRIED = {'n': False}


def export_all(progress=None):
    """export every map picture the cache does not have yet (once); returns how many were made. progress(done, total) per batch (the setup's
    "Getting the map pictures" step, user 2026-12-10: "Load them in the unpacking phase").
    'Done' is only remembered when pictures were made (2026-12-10: on Windows the export made none, the note was written anyway and the map
    pictures never came, even after the fix); a failed try is not repeated in the same session."""
    with _LOCK:
        if _DONE.exists() or _TRIED['n']:
            return 0
        n = 0
        try:
            want = _game_pics()
            if not want:
                return 0                                   # no unpacked game yet: try again after setup
            _TRIED['n'] = True
            for i in range(0, len(want), 80):              # 80 per tool run, as export_textures does: progress after each run
                n += MT.export_textures(want[i:i + 80])
                if progress:
                    progress(min(i + 80, len(want)), len(want))
        except Exception:
            pass
        if n:
            OUT.mkdir(parents=True, exist_ok=True)
            _DONE.write_text('%d' % n)
        return n


def pic_path(level, kind='photo', mode=None):
    base = str(level).rstrip('/').split('/')[-1]
    names = _photo_names(base, mode) if kind == 'photo' else ['T_ui_Map_%s_D' % base]
    if names and not any(MT.tex_path(n).exists() for n in names) and not _DONE.exists():
        export_all()
    for n in names:
        src = MT.tex_path(n)
        if not src.exists():
            continue
        OUT.mkdir(parents=True, exist_ok=True)
        dst = OUT / (n + '.jpg')
        if not dst.exists() or dst.stat().st_mtime < src.stat().st_mtime:
            im = Image.open(src).convert('RGBA')
            im.thumbnail((480, 480))
            bg = Image.new('RGB', im.size, (24, 30, 38))
            bg.paste(im, (0, 0), im)
            bg.save(dst, quality=82)
        return dst
    return None


_RADAR = None


def radar_info(level):
    """where the game's radar map lies in the world (DT_UIRadarTextureParameter): {size, off: [x, y], angle, img} or None"""
    global _RADAR
    import json
    if _RADAR is None:
        f = config.ASSETS_JSON / 'Carrot4/Content/Carrot4/Core/UI/DT_UIRadarTextureParameter.uasset.json'
        _RADAR = {}
        try:
            for e in json.load(open(f))['exports']:
                _RADAR.update(e.get('rows') or {})
        except Exception:
            pass
    base = str(level).rstrip('/').split('/')[-1]
    r = _RADAR.get(base)
    if not r or not pic_path(base, 'radar'):
        return None
    o = r.get('PositionOffset') or {}
    return {'size': r.get('CaptureSize', 12000.0), 'off': [o.get('X', 0.0), o.get('Y', 0.0)], 'angle': r.get('DefaultAngle', 0.0), 'level': base}
