"""Custom UI/game text (en-US + en-GB only): browse the game's locres tables, override or add entries, pack into a plain pak."""
import re, subprocess, shutil
from pathlib import Path
from functools import lru_cache
from . import config
from .treasures import GAME_PAK, REPAK, LANGS, _text_with_meta
import sys
if str(config.KIT) not in sys.path:
    sys.path.insert(0, str(config.KIT))
from p4kit import locres as LOC      # noqa: E402


_META = re.compile(r'^\[UE:Meta[^\]]*\]')


@lru_cache(maxsize=1)
def tables():
    p = subprocess.run([str(REPAK), 'list', str(GAME_PAK)], capture_output=True, text=True)
    return sorted({l.split('/')[3] for l in p.stdout.splitlines() if l.startswith('Carrot4/Content/Localization/') and '/en-US/' in l and l.endswith('.locres')})


def _rel(table, lang='en-US'):
    return 'Carrot4/Content/Localization/%s/%s/%s.locres' % (table, lang, table)


@lru_cache(maxsize=512)          # every table stays loaded: searching all dialogue (2026-11-16) reads all 251
def _load(table):
    data = subprocess.run([str(REPAK), 'get', str(GAME_PAK), _rel(table)], capture_output=True).stdout
    return LOC.Locres(data)


def entries(table, q='', limit=200):
    L = _load(table)
    q = q.lower()
    out = []
    for ns, keys in L.ns:
        for k, h, t in keys:
            if q and q not in k.lower() and q not in t.lower():
                continue
            out.append({'key': k, 'text': _META.sub('', t)})
            if len(out) >= limit:
                return out
    return out


def export(proj, paks_dir: Path, work: Path, log):
    texts = [t for t in proj.get('texts', []) if t.get('table') and t.get('key')]
    if not texts:
        return {}
    stage = work / 'texts'
    if stage.exists():
        shutil.rmtree(stage)
    by_table = {}
    for t in texts:
        by_table.setdefault(t['table'], []).append(t)
    for table, lst in by_table.items():
        for lang in LANGS:
            data = subprocess.run([str(REPAK), 'get', str(GAME_PAK), _rel(table, lang)], capture_output=True).stdout
            L = LOC.Locres(data)
            for t in lst:
                done = False
                for ns, keys in L.ns:
                    for e in keys:
                        if e[0] == t['key']:
                            mm = _META.match(e[2]); meta = mm.group(0) if mm else ''
                            e[2] = meta + t['text'].replace('\n', '\r\n'); e[1] = LOC.ue_text_hash(t['text']); done = True
                if not done:
                    L.ns[0][1].append([t['key'], LOC.ue_text_hash(t['text']), _text_with_meta(t['text'])])
            dst = stage / _rel(table, lang)
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(L.save())
    idx = int(proj.get('build', {}).get('pakIndex', 20)) + 3            # +2 is the enemy pak (same number replaced it and its sounds)
    pak = paks_dir / ('Carrot4-Switch_%d_P.pak' % idx)
    subprocess.run([str(REPAK), 'pack', '--version', 'V11', str(stage), str(pak)], check=True, capture_output=True)
    log('  text overrides: %d entries in %d tables -> %s' % (len(texts), len(by_table), pak.name))
    return {'texts': len(texts), 'pak': pak.name}
