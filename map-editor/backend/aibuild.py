"""W6 AI build kit (user 2026-10-26: "asking an AI to design it is both easier and faster" - direction 'Both': the AI builds the first version,
then the user keeps building in the editor). A build script (samples/make_<level>.py) uses this so the map arrives as an editor project the user
can work on: every object in a named group (Outliner > By group: select / hide a whole castle), the dressing made from the editor's scenery sets
(the same weighted mixes the Props brush paints), boundaries as lines of props instead of walls, ready-made set pieces, and named work heights
(the editor's Work height panel jumps to them: 'castle deck 4.2 m').

    from backend import aibuild as AB
    kit = AB.Kit(floor_at, seed=7, ok=lambda x, y: walkable(x, y))     # floor_at(x, y) -> cm; ok: where dressing may go
    with kit.group('west beach'):
        kit.scenery_set('beach', [(-3000, -3000), (-500, -3000), (-500, 0), (-3000, 0)])   # cm polygon
        kit.prop_line('beach-edge', [(-3100, -3100), (-3100, 3100)])
        kit.set_piece('Rock outcrop', -1800, -1500, turn=40)
    kit.add(my_entity, group='castle')                                  # the script's own objects get a group too
    kit.work_height('castle deck', 420)
    kit.finish(proj)                                                    # entities + workHeights + aiBuilt into the project dict

All positions in Unreal cm. Nothing here is game-tested beyond what the editor's own placement does (the props are the same game models)."""
import json, math, random, re, time
from contextlib import contextmanager
from pathlib import Path
from . import config, gamemeshes as GM, project as P

_SETS = None


def sets():
    """{key: set} of the editor's scenery sets (backend/data/scenery_sets.json resolved to real props)"""
    global _SETS
    if _SETS is None:
        _SETS = {s['key']: s for s in GM.scenery_sets()}
    return _SETS


def set_picks(key):
    """the weighted picks of a set (same weights as the editor's Props brush: each part gets its share, ui/js/scenery_math.js setPicks)"""
    st = sets().get(key)
    if not st:
        raise KeyError('no scenery set %r (have: %s)' % (key, ', '.join(sets())))
    out = []
    for pt in st['parts']:
        for it in pt['items']:
            out.append(dict(it, wt=pt.get('w', 1) / len(pt['items']), size=pt.get('size') or [80, 120], turn=pt.get('turn'), part=pt['label']))
    return out


def pivot_for(x, y, off, yaw, sc):
    """where the pivot goes so the mesh lands at (x, y): 1261 game models were built in place in their level (mesh 10 - 60 m from the pivot)"""
    if not off:
        return x, y
    a = math.radians(yaw); ox, oy = off[0] * sc, off[1] * sc
    return x - (ox * math.cos(a) - oy * math.sin(a)), y - (ox * math.sin(a) + oy * math.cos(a))


def inside(poly, x, y):
    c = False
    for i in range(len(poly)):
        (x1, y1), (x2, y2) = poly[i], poly[i - 1]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


class Kit:
    def __init__(self, floor_at, seed=1, ok=None):
        self.floor_at, self.ok = floor_at, ok or (lambda x, y: True)
        self.rng = random.Random(seed)
        self.entities, self.heights, self._group = [], [], None
        self.landmarks = []                                  # giant focal structures placed (name, x, y, height, size)
        self.edge_ids = set()                                # props of prop lines (edges may be taller than the focal structure)
        self.dress = []                                      # (x, y, r cm) of every prop placed through the kit: props keep room by size

    # ------------------------------------------------------------ groups
    @contextmanager
    def group(self, name):
        old, self._group = self._group, name
        try:
            yield
        finally:
            self._group = old

    def add(self, e, group=None):
        """an entity of the script itself (a game object, a prop, a mesh) into the project, with a group (editor-only: e['group'])"""
        g = group or self._group
        if g:
            e['group'] = g
        self.entities.append(e)
        return e

    def work_height(self, name, z):
        """a named height the editor's Work height panel jumps to (a deck, a ledge, an upper floor), z in cm"""
        self.heights.append({'name': name, 'z': round(float(z), 1)})

    # ------------------------------------------------------------ props
    def _prop(self, it, x, y, sc, yaw):
        px, py = pivot_for(x, y, it.get('off'), yaw, sc)
        e = {'id': P.new_id(), 'kind': 'prop', 'meshPkg': it['pkg'], 'name': it['label'], 'category': 'Prop',
             'pos': [round(px, 1), round(py, 1), round(float(self.floor_at(x, y)) - ((it.get('off') or [0, 0, 0])[2:3] or [0])[0] * sc, 1)], 'yaw': round(yaw % 360, 1), 'scale': [round(sc, 3)] * 3, 'props': {}}
        if it.get('pose'):
            e['tilt'] = [it['pose']['pitch'], it['pose']['roll']]; e['pos'][2] = round(e['pos'][2] - it['pose']['sink'] * sc, 1)
        return self.add(e)

    def _choose(self, picks):
        tot = sum(p['wt'] for p in picks); r = self.rng.random() * tot
        for p in picks:
            r -= p['wt']
            if r < 0:
                break
        return p, self.rng.uniform(*p['size']) / 100

    def _fits(self, x, y, r, gap=0.0):
        return all(math.hypot(x - a, y - b) >= max(gap, 0.6 * (r + rb)) for a, b, rb in self.dress)

    def scenery_set(self, key, poly, per100=None, spacing=None, max_n=3000):
        """dress the area (cm polygon) with a scenery set: so many props per 100 m2 (the set's own number unless given), weighted by the set,
        each keeping room by its real size; only where ok(x, y). Returns the new props."""
        st, picks = sets()[key], set_picks(key)
        if self.landmarks:      # L3 tall pieces: never taller than the focal structure allows (it stays 1.2x the tallest; build it first)
            cap = max(l['height'] for l in self.landmarks) / 1.25 / 100
            picks = [dict(p, size=[p['size'][0], min(p['size'][1], cap / max(p['h'], 0.01) * 100)]) for p in picks if p['h'] * p['size'][0] / 100 <= cap] or picks
        per100 = st.get('per100', 3) if per100 is None else per100
        gap = (st.get('spacing', 0.5) if spacing is None else spacing) * 100
        xs, ys = [p[0] for p in poly], [p[1] for p in poly]
        area = 0.5 * abs(sum(poly[i - 1][0] * poly[i][1] - poly[i][0] * poly[i - 1][1] for i in range(len(poly)))) / 1e4
        want, out, tries = min(max_n, int(area * per100 / 100)), [], 0
        while len(out) < want and tries < want * 20:
            tries += 1
            x, y = self.rng.uniform(min(xs), max(xs)), self.rng.uniform(min(ys), max(ys))
            if not inside(poly, x, y) or not self.ok(x, y):
                continue
            it, sc = self._choose(picks); r = it['w'] * 50 * sc
            if not self._fits(x, y, r, gap):
                continue
            self.dress.append((x, y, r)); out.append(self._prop(it, x, y, sc, self.rng.uniform(0, 360)))
        return out

    def prop_line(self, key, pts, gap=20.0, wiggle=50.0):
        """a boundary of props along a polyline (cm): side by side by their length, fence / driftwood / bricks turned along it - instead of a wall"""
        picks = set_picks(key)
        segs, total = [], 0.0
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            L = math.hypot(x1 - x0, y1 - y0)
            if L > 0:
                segs.append((x0, y0, (x1 - x0) / L, (y1 - y0) / L, total, L)); total += L
        out, s = [], 0.0
        while segs:
            it, sc = self._choose(picks); r = max(it['w'] * 50 * sc, 15)
            s += r
            if s > total + r * 0.5:
                break
            g = next((q for q in segs if s <= q[4] + q[5]), segs[-1]); t = min(g[5], max(0.0, s - g[4]))
            side = self.rng.uniform(-1, 1) * wiggle
            x, y = g[0] + g[2] * t - g[3] * side, g[1] + g[3] * t + g[2] * side
            ang = math.degrees(math.atan2(g[3], g[2]))
            yaw = ang + (90 if it.get('ax') == 'y' else 0) + self.rng.choice((0, 180)) + self.rng.uniform(-8, 8) if it.get('turn') == 'along' else self.rng.uniform(0, 360)
            self.dress.append((x, y, r)); out.append(self._prop(it, x, y, sc, yaw)); self.edge_ids.add(out[-1]['id'])
            s += r + gap
        return out

    def set_piece(self, name, x, y, turn=0.0, scale=1.0, group=None):
        """a ready-made or saved set piece (share/pieces or the user's pieces, kind 'set') at (x, y) turned and sized; its own group unless inside a
        group. A rigid piece (a landmark) keeps its pieces' heights to each other: all stand on the floor height at the centre."""
        d = None
        for folder in (config.DATA / 'pieces', config.EDITOR / 'share' / 'pieces'):
            f = folder / (name + '.json')
            if f.exists():
                d = json.loads(f.read_text()); break
        if not d or d.get('kind') != 'set':
            raise KeyError('no set piece %r' % name)
        a = math.radians(turn); c, s = math.cos(a), math.sin(a); out = []
        g = group or self._group or self._fresh(name)
        z0 = float(self.floor_at(x, y)) if d.get('rigid') else 0.0
        for o in d['objs']:
            e = json.loads(json.dumps(o['e'])); e['id'] = P.new_id()
            dx, dy = o['dx'] * scale, o['dy'] * scale
            px, py = x + dx * c - dy * s, y + dx * s + dy * c
            e['pos'] = [round(px, 1), round(py, 1), round((z0 if d.get('rigid') else float(self.floor_at(px, py))) + o['dz'] * scale, 1)]
            e['yaw'] = round(((e.get('yaw') or 0) + turn) % 360, 3)
            if scale != 1.0:
                e['scale'] = [round(v * scale, 4) for v in (e.get('scale') or [1, 1, 1])]
            out.append(self.add(e, group=g))
        self.dress.append((x, y, d.get('radius', 300) * 0.7 * scale))
        if d.get('landmark'):
            self.landmarks.append({'name': name, 'group': g, 'x': x, 'y': y, 'height': d.get('height', 0) * scale, 'size': [v * scale for v in d.get('size', [0, 0])]})
        return out

    def landmark(self, name, x, y, turn=0.0, scale=1.0, group=None):
        """one of Nintendo's own giant structures (the sand castle, the grill ...) as the map's focal point, copied piece for piece (rigid)"""
        return self.set_piece(name, x, y, turn, scale, group=group or name)

    def _fresh(self, base):
        used = {e.get('group') for e in self.entities}; k = 1
        while '%s %d' % (base, k) in used:
            k += 1
        return '%s %d' % (base, k)

    # ------------------------------------------------------------ into the project
    def focal(self, group, height, size):
        """declare a giant structure the script composed itself (a group) as the map's focal point: height and size across in cm"""
        self.landmarks.append({'name': group, 'group': group, 'x': None, 'y': None, 'height': float(height), 'size': [float(size), float(size)]})

    def report_big(self):
        """L3 (user 2026-10-26, the AI overworlds looked empty): prints the share of scenery 3 m or taller. Nintendo's areas: 10 - 14 % of their props,
        100+ per area, about 2 per 100 m2 of playable ground; the AI maps that looked empty had 1 - 3 %. The editor's checklist ('Big features') judges it."""
        sz = GM.prop_sizes(); n = big = 0
        for e in self.entities:
            if e.get('kind') != 'prop' or e['id'] in self.edge_ids:
                continue
            s_ = sz.get(e['meshPkg'].split('/')[-1])
            if s_:
                n += 1
                big += s_[2] * abs((e.get('scale') or [1, 1, 1])[2]) >= 3
        if n:
            print('kit: %d of %d props are 3 m or taller (%.0f %%; Nintendo 10 - 14 %%)%s' % (big, n, 100 * big / n, '' if big >= n * 0.08 else
                  ' - TOO FEW: add rocks, logs, hills, junk heaps and other big landforms, or the map reads as empty floor'))
        return big, n

    def finish(self, proj, script='', require_focal=True):
        """the kit's entities after the project's own, the named work heights, and a note that an AI script built it (the editor shows it).
        Refuses a map without a giant focal structure (user 2026-10-26): kit.landmark(...) or kit.focal(group, height, size), 4 m+ high, 6 m+ across."""
        if require_focal:
            big = [l for l in self.landmarks if l['height'] >= 400 and max(l['size']) >= 600]
            if not big:
                raise ValueError('no giant focal structure: place one with kit.landmark(name, x, y, turn, scale) or build one and declare it with '
                                 'kit.focal(group, height_cm, size_cm) - at least 4 m high and 6 m across (have: %s)' % (self.landmarks or 'none'))
            # it must be the tallest thing in the play area: 1.2x every other prop (edge lines may be taller: they frame the map; L3 2026-10-26:
            # was 1.5x, which pushed AI maps to keep every other piece small - Nintendo's areas have 100+ pieces of 3 m or more)
            names = {l.get('group') or l['name'] for l in self.landmarks}
            sz = GM.prop_sizes(); tallest, what = 0.0, None
            for e in self.entities:
                if e.get('kind') != 'prop' or e.get('group') in names or e['id'] in self.edge_ids or re.search(r'\b(edge|line)\b', e.get('group') or '', re.I):
                    continue
                s_ = sz.get(e['meshPkg'].split('/')[-1])
                if s_:
                    h = s_[2] * 100 * abs((e.get('scale') or [1, 1, 1])[2])
                    if h > tallest:
                        tallest, what = h, (e.get('name'), e.get('group'))
            top = max(l['height'] for l in big)
            if tallest * 1.2 > top:
                raise ValueError('the focal structure (%.1f m) is not clearly the tallest thing: %s in group %s is %.1f m (it must be 1.2x taller than '
                                 'everything in the play area; edge lines may be taller)' % (top / 100, what[0], what[1], tallest / 100))
        self.report_big()
        ids = {e['id'] for e in proj.get('entities', [])}
        proj['entities'] = list(proj.get('entities', [])) + [e for e in self.entities if e['id'] not in ids]
        if self.heights:
            proj['workHeights'] = self.heights
        groups = sorted({e['group'] for e in proj['entities'] if e.get('group')})
        proj['aiBuilt'] = {'script': script, 'date': time.strftime('%Y-%m-%d %H:%M'), 'groups': groups, 'focal': [l['name'] for l in self.landmarks]}
        return proj
