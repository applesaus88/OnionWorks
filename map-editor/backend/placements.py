"""Write a project's entities into the placement (AP_*) files of the replaced game map.
Every entity is a deep copy of a real generator entry of the same class (so the opaque ActorSerializeParameter stays valid),
with transform / count / radius / time-of-day / respawn / birth condition changed."""
import copy, hashlib, math, re, sys
from pathlib import Path
from . import config, gameindex

if str(config.KIT) not in sys.path:
    sys.path.insert(0, str(config.KIT))
from p4kit.uasset import Package, NameStr          # noqa: E402
from p4kit import properties as P                    # noqa: E402

LEGACY_MAPS = lambda: config.LEGACY / 'Carrot4/Content/Carrot4/Maps'
_pkg_cache = {}


def clone(o):
    """Deep copy that turns every NameStr into a plain str (name-table references are per package)."""
    if isinstance(o, NameStr):
        return str(o)
    if isinstance(o, (str, int, float, bytes, bool)) or o is None:
        return o
    if isinstance(o, list):
        return [clone(x) for x in o]
    if isinstance(o, tuple):
        return tuple(clone(x) for x in o)
    if isinstance(o, dict):
        return {clone(k): clone(v) for k, v in o.items()}
    slots = []
    for klass in type(o).__mro__:
        slots += list(getattr(klass, '__slots__', ()))
    n = object.__new__(type(o))
    for s_ in slots:
        if hasattr(o, s_):
            setattr(n, s_, clone(getattr(o, s_)))
    if hasattr(o, '__dict__'):
        for k, v in o.__dict__.items():
            setattr(n, k, clone(v))
    return n


sanitize = clone


def _load(path: Path):
    key = str(path)
    if key not in _pkg_cache:
        _pkg_cache[key] = Package.load(path).parse_exports()
    return _pkg_cache[key]


def _gen_list_prop(pkg):
    for e in pkg.exports:
        if e['body'].raw is None and getattr(e['body'], 'props', None):
            for p in e['body'].props:
                if p.name == 'ActorGeneratorList':
                    return p
    raise KeyError('ActorGeneratorList')


_slot_tpl = {}


def _slot_template(slot, cls, files=None):
    """the placement entry of this class that the map being replaced itself contains (same sublevel, same serialised parameters), or None.
    Only from the map's files of the mode being edited (files = the project's slot files, e.g. Objects / Teki_Day): an Olimar's Shipwreck Tale ('Hero')
    or cutscene copy carries other drops / settings (user 2026-10-21: a Man-at-Legs placed on Sun-Speckled Terrace by Day dropped the Chronos Reactor of
    the Hero-mode one instead of its swords)"""
    key = (slot, cls, tuple(files) if files else None)
    if key in _slot_tpl:
        return _slot_tpl[key]
    found = None
    for f in sorted((LEGACY_MAPS() / slot / 'ActorPlacementInfo').glob('AP_*.uasset')):
        if f.name.startswith('APL_'):
            continue
        suffix = f.stem.split('_P_', 1)[1] if '_P_' in f.stem else ''
        if files is not None and suffix not in files:
            continue
        if files is None and re.match(r'(Hero_|Demo)', suffix):
            continue
        try:
            for it in _gen_list_prop(_load(f)).value.items:
                if str(_prop(it, 'SoftRefActorClass').value.asset) == cls:
                    found = clone(it)
                    break
        except Exception:
            continue
        if found is not None:
            break
    _slot_tpl[key] = found
    return found


GLOW_BUD = '/Game/Carrot4/Placeables/Objects/Pongashi/GPongashiGlow.GPongashiGlow_C'      # class added by the Glow Pikmin mod (needs that mod enabled)
GLOW_BUD_TEMPLATE = '/Game/Carrot4/Placeables/Gimmicks/NoraSpawner/GNoraSpawnerPongashiLock.GNoraSpawnerPongashiLock_C'     # a real, valid generator entry to start from


def _empty_components(v):
    """drop every saved component blob of a template that belongs to another class: the object starts from its own class defaults"""
    for q in getattr(v, 'props', []):
        if hasattr(q.value, 'items') and q.name in ('Static', 'Dynamic'):
            q.value.items = []
        else:
            _empty_components(q.value)


_ENEMY_DROP = {}


def _enemy_drop(cls):
    """(flags, territory bytes) for a new drop that is an enemy, as the game writes them (eggs, Waddlequaff, the fishing line ...):
    flags = what the game uses when it drops this enemy (else 0, its most common value for enemies; the editor's 269 is the item value),
    territory = own territory on, centre / half height / radius from this enemy type's placed default (user 2026-10-20: dropped enemies did not
    attack and could not be targeted)"""
    import struct
    if '/Placeables/Teki/' not in (cls or ''):
        return None
    if cls not in _ENEMY_DROP:
        from . import params as PA
        flags = next((c['flags'] for c in PA.drop_choices() if c['cls'] == cls), 0)
        terr = (0.0, 0.0, 0.0, 50.0, 200.0)
        try:
            b = PA.blocks_of_struct(template_struct(cls)).get(('AI', 'Static'))
            if b and len(b) >= 20:
                t = struct.unpack_from('<5f', b, 0)
                if t[4] > 0:
                    terr = t
        except Exception:
            pass
        _ENEMY_DROP[cls] = (flags, struct.pack('<i5f', 1, *terr))
    return _ENEMY_DROP[cls]


def geyser_landing(project, e):
    """a geyser's landing offset in its own frame, as the game keeps it: 3 floats in its AI static data just before a fixed tail
    (i32 0, f32 1000, u8 1, f32 30, f32 50); the same spot the build writes a picked landing (props.linkB) into. None when not found"""
    from . import params as PA
    import struct as _gs
    pr = e.get('props') or {}
    s = source_struct(pr['_source'], project) if pr.get('_source') else template_struct(e['cls'], 0)
    b = PA.blocks_of_struct(s).get(('AI', 'Static'))
    k = b.rfind(_gs.pack('<fBff', 1000.0, 1, 30.0, 50.0)) if b else -1
    if k < 16:
        return None
    v = list(_gs.unpack_from('<fff', b, k - 16))
    return [round(x, 1) for x in v] if all(abs(x) < 1e6 for x in v) and any(abs(x) > 1 for x in v) else None


def template_struct(cls: str, need_slots: int = 0):
    from . import treasures, enemies, placefx
    if cls == GLOW_BUD:
        s = clone(_template_struct(GLOW_BUD_TEMPLATE))
        _prop(s, 'SoftRefActorClass').value.asset = cls
        _set(s, 'OriginalPhysicsRadiusZ', 16.0)
        _prop(_prop(s, 'GenerateInfo').value, 'GenerateNum').value = 1
        _empty_components(_prop(s, 'ActorSerializeParameter').value)
        return s
    gates = __import__('backend.gates', fromlist=['x'])
    base = treasures.CUSTOM_CLASS.get(cls) or enemies.CUSTOM_CLASS.get(cls) or gates.CUSTOM_CLASS.get(cls)
    if not base and cls not in gameindex.catalog_lookup():          # an Apex creature: its class -> host class mapping comes from its definition file
        from . import library
        library.apex_creatures()
        library.extra_items()                                     # treasures the game only drops: placed from a placed treasure's entry
        base = enemies.CUSTOM_CLASS.get(cls) or gates.CUSTOM_CLASS.get(cls) or treasures.CUSTOM_CLASS.get(cls)
    own = _slot_template(_ctx['slot'], base or cls, _ctx.get('files')) if _ctx.get('slot') else None
    if need_slots and (own is None or len(placefx.class_slots(own)) < need_slots):
        own = placefx.slot_template(base or cls, need_slots) or own      # an instance of the class that really has that many contents slots
    s = clone(own) if own is not None else _template_struct(base or cls)
    if base:
        _prop(s, 'SoftRefActorClass').value.asset = cls
    return s


def _template_struct(cls: str):
    c = gameindex.catalog_lookup().get(cls)
    if not c:
        raise KeyError('unknown class ' + cls)
    t = c['template']
    path = LEGACY_MAPS() / t['map'] / 'ActorPlacementInfo' / (t['file'] + '.uasset')
    pkg = _load(path)
    item = _gen_list_prop(pkg).value.items[t['index']]
    return clone(item)


_birth_template = {}


def birth_cond_item(cond_int: int):
    """A BirthCond struct entry (NightAdventurePattern, CondInt) cloned from a real night placement."""
    if 'item' not in _birth_template:
        for f in sorted(LEGACY_MAPS().rglob('AP_*Teki_Night.uasset')):
            pkg = _load(f)
            for it in _gen_list_prop(pkg).value.items:
                ri = _prop(it, 'RebirthInfo').value
                bc = _prop(ri, 'BirthCond')
                if bc.value.items:
                    _birth_template['item'] = clone(bc.value.items[0])
                    _birth_template['inner'] = clone(bc.value.inner)
                    break
            if 'item' in _birth_template:
                break
    it = clone(_birth_template['item'])
    _prop(it, 'CondInt').value = int(cond_int)
    return it


# ---- generic placement conditions ("script" of the game: when an object appears / disappears / wakes / sleeps)
COND_ENUM = {'birth': 'EActorPlacementCondition', 'erase': 'EActorPlacementCondition', 'wake': 'EActorPlacementAppearanceCondition', 'sleep': 'EActorPlacementAppearanceCondition'}
_cond_templates = {}


def _find_cond_template(kind):
    if kind in _cond_templates:
        return _cond_templates[kind]
    holder, fld = {'birth': ('RebirthInfo', 'BirthCond'), 'erase': ('RebirthInfo', 'EraseCond'), 'wake': ('GenerateInfo', 'WakeCond'), 'sleep': ('GenerateInfo', 'SleepCond')}[kind]
    for f in sorted(LEGACY_MAPS().rglob('AP_*.uasset')):
        try:
            pkg = _load(f)
            for it in _gen_list_prop(pkg).value.items:
                arr = _prop(_prop(it, holder).value, fld)
                if arr.value.items:
                    _cond_templates[kind] = clone(arr.value.items[0])
                    return _cond_templates[kind]
        except Exception:
            continue
    raise KeyError('no template for ' + kind + ' conditions')


def cond_item(kind, cond, cond_int=0, name='None', color='Undef'):
    """one condition struct, cloned from a real one of the game and filled in. cond = enum member without prefix, e.g. 'MorePikminNumber'."""
    from p4kit import properties as PR
    it = clone(_find_cond_template(kind))
    enum = COND_ENUM[kind]
    for p in it.props:
        if p.name == 'Condition':
            p.value = PR.NameValue('%s::%s' % (enum, cond))
        elif p.name == 'CondInt':
            p.value = int(cond_int)
        elif p.name == 'CondName':
            p.value = PR.NameValue(str(name or 'None'))
        elif p.name == 'CondPikminColor':
            p.value = PR.NameValue('EPikminColor::%s' % color)
    return it


def apply_conditions(s, props):
    """props['conds'] = {birth:[{c,i,n,col}], erase:[...], wake:[...], sleep:[...]} -> the struct's arrays (appended to the ones already set)"""
    cd = (props or {}).get('conds') or {}
    for kind, (holder, fld) in {'birth': ('RebirthInfo', 'BirthCond'), 'erase': ('RebirthInfo', 'EraseCond'), 'wake': ('GenerateInfo', 'WakeCond'), 'sleep': ('GenerateInfo', 'SleepCond')}.items():
        lst = cd.get(kind) or []
        if not lst:
            continue
        arr = _prop(_prop(s, holder).value, fld)
        arr.value.items = list(arr.value.items) + [cond_item(kind, c['c'], c.get('i', 0), c.get('n', 'None'), c.get('col', 'Undef')) for c in lst]


def _prop(struct, name):
    for p in struct.props:
        if p.name == name:
            return p
    raise KeyError(name)


def _set(struct, name, value):
    p = _prop(struct, name)
    if isinstance(p.value, P.NameValue):
        p.value = P.NameValue(str(value))
    else:
        p.value = value


def unique_id(project: str, entity_id: str) -> int:
    d = hashlib.blake2b((project + '/' + entity_id).encode(), digest_size=8).digest()
    return 0x5000000000000000 | (int.from_bytes(d, 'little') & 0x0FFFFFFFFFFFFFFF)


TAG = b'switch00'


def _scan_tag_templates():
    """Vanilla placements whose serialized parameters contain the link tag 'switch00' (switch <-> fence/door/floor links are name based):
    class path -> (map, file, index)."""
    import json, re
    cache = config.CACHE / 'tag_templates.json'
    if cache.exists():
        return json.loads(cache.read_text())
    out = {}
    root = config.ASSETS_JSON / 'Carrot4/Content/Carrot4/Maps'
    for f in sorted(root.glob('*/*/*/*/ActorPlacementInfo/AP_*_Objects.uasset.json')) + sorted(root.glob('*/*/*/ActorPlacementInfo/AP_*_Objects.uasset.json')):
        try:
            d = json.load(open(f))
        except Exception:
            continue
        for e in d['exports']:
            for v in (e.get('properties') or {}).values():
                if not isinstance(v, list):
                    continue
                for i, it in enumerate(v):
                    if not isinstance(it, dict) or 'ActorSerializeParameter' not in it:
                        continue
                    cls = it['SoftRefActorClass']['soft']
                    if cls in out:
                        continue
                    for vv in it['ActorSerializeParameter'].values():
                        if isinstance(vv, dict) and TAG in bytes(vv.get('Static') or []):
                            out[cls] = [f.parent.parent.relative_to(root).as_posix(), f.name[:-len('.uasset.json')], i]
                            break
    config.CACHE.mkdir(exist_ok=True)
    cache.write_text(json.dumps(out))
    return out


def link_tag_struct(cls, tag: str):
    """Template of `cls` taken from a vanilla placement that carries a link tag, with the tag replaced (same length: 'switchNN')."""
    t = _scan_tag_templates().get(cls)
    if t is None:
        raise KeyError('no linkable vanilla example of ' + cls)
    pkg = _load(LEGACY_MAPS() / t[0] / 'ActorPlacementInfo' / (t[1] + '.uasset'))
    item = clone(_gen_list_prop(pkg).value.items[t[2]])
    new = tag.encode()
    asp = _prop(item, 'ActorSerializeParameter').value
    for p in asp.props:
        if isinstance(p.value, P.StructValue if hasattr(P, 'StructValue') else object):
            for q in getattr(p.value, 'props', []):
                if q.name == 'Static' and getattr(q.value, 'items', None):
                    raw = bytes(int(x) for x in q.value.items)
                    if TAG in raw:
                        q.value.items = list(raw.replace(TAG, new))
    return item


_ctx = {'sublevel': None, 'slot': None}      # base name of the map being written (every placement of a map carries it as SubLevelName)


def move_portal_trigger(s, old_pos, old_yaw, new_pos, new_yaw):
    """A cave entrance / exit / hole keeps the trigger where 'enter?' shows as a WORLD position at the end of its PortalTrigger Static data.
    Moving or copying the object must move that point with it (S73, user 2026-10-22: a copied entrance showed up but never offered to enter:
    its trigger was still at the original's spot). Returns the new point or None (no portal trigger)."""
    import struct as _st
    from . import ddtlayout as DL
    try:
        asp = _prop(s, 'ActorSerializeParameter').value
        pt = next(q for q in asp.props if q.name == 'PortalTrigger').value
        st = next(q for q in pt.props if q.name == 'Static')
    except (KeyError, AttributeError, StopIteration):
        return None
    raw = bytearray(int(x) for x in st.value.items)
    try:
        f = {x['label']: x for x in DL.portal(bytes(raw))[0]}
        off = f['Trigger position (world) X']['off']
    except Exception:
        return None
    t = _st.unpack_from('<3f', raw, off)
    a = math.radians(float(new_yaw) - float(old_yaw)); c, sn = math.cos(a), math.sin(a)
    dx, dy, dz = t[0] - old_pos[0], t[1] - old_pos[1], t[2] - old_pos[2]
    new = [new_pos[0] + dx * c - dy * sn, new_pos[1] + dx * sn + dy * c, new_pos[2] + dz]
    _st.pack_into('<3f', raw, off, *new)
    st.value.items = list(raw)
    return new


def is_copy(e):
    """a duplicated / pasted game object: it carries the original's _source, but not the id the import gave the original ('Objects_19_gbridgeflexi')"""
    src = (e.get('props') or {}).get('_source')
    return bool(src) and not re.match(r'^.+_%d_[a-z0-9]{0,12}$' % int(src.get('index', -1)), e.get('id') or '')


def _edits_fit(s, edits):
    from . import params
    blocks = params.blocks_of_struct(s)
    for ed in edits:
        b = blocks.get((ed['sec'], ed['part']))
        old = bytes.fromhex(ed.get('old') or '')
        if b is None or b[int(ed['off']):int(ed['off']) + len(old)] != old:
            return False
        if ed.get('blen') and len(b) != int(ed['blen']):
            return False        # 2026-12-03: made on a copy with another layout (a water box's name 6 letters shorter): the old bytes matched by accident
    return True


def _fitting_template(e, s, need=0):
    """a new object with saved edits: the game copy those edits were made on. The editor shows (and the user edits) one copy, older builds used another
    (user 2026-10-21: a copied clay bridge built 7 sections instead of 30 - its length edit no longer fitted the copy the build picked)"""
    edits = (e.get('props') or {}).get('blobEdits') or []
    if _edits_fit(s, edits):
        return s
    from . import treasures, enemies
    gates = __import__('backend.gates', fromlist=['x'])
    cls = e['cls']; base = treasures.CUSTOM_CLASS.get(cls) or enemies.CUSTOM_CLASS.get(cls) or gates.CUSTOM_CLASS.get(cls) or cls
    cands = []
    try:
        cands.append(_template_struct(base))                             # the catalog copy (what the Parameters panel shows)
    except Exception:
        pass
    if _ctx.get('slot'):                                                 # every copy of this class in the map being replaced, in file order (older builds)
        for f in sorted((LEGACY_MAPS() / _ctx['slot'] / 'ActorPlacementInfo').glob('AP_*.uasset')):
            if f.name.startswith('APL_'):
                continue
            try:
                cands += [clone(it) for it in _gen_list_prop(_load(f)).value.items if str(_prop(it, 'SoftRefActorClass').value.asset) == base]
            except Exception:
                continue
    for c in cands:
        if _edits_fit(c, edits):
            if base != cls:
                _prop(c, 'SoftRefActorClass').value.asset = cls
            return c
    # the copy can come from any game map (2026-10-30: a water box's switch name on the Allotment was made on a Hero's Hideaway copy and was never
    # built - 'set it again in the editor'): every copy of the class in the game's areas and caves, first that fits (74 water boxes: 2 s)
    try:
        from . import placefx
        loaded = {}
        for f, k in placefx._all_items().get(base, []):
            if f not in loaded:
                loaded[f] = _gen_list_prop(_load(f)).value.items
            if _edits_fit(loaded[f][k], edits):
                c = clone(loaded[f][k])
                if base != cls:
                    _prop(c, 'SoftRefActorClass').value.asset = cls
                return c
    except Exception:
        pass
    return s


def build_entry(proj_name: str, e: dict, pair_ids=None, link_tags=None):
    pr0 = e.get('props') or {}
    need = (max(int(k) for k in pr0['contents']) + 1) if pr0.get('contents') else 0
    src = pr0.get('_source')
    if pr0.get('_template') is not None:
        s = clone(pr0['_template'])                                      # a prepared entry (the dig spot of a buried treasure)
    elif src:
        s = source_struct(src, (_ctx.get('project') or proj_name))      # imported from a game map / a mod: the exact original entry
        if pr0.get('_clsSwapped') and str(_prop(s, 'SoftRefActorClass').value.asset) != e['cls']:
            _prop(s, 'SoftRefActorClass').value.asset = e['cls']          # same family, same settings layout (e.g. a red gate made blue: opens on OFF)
        elif str(_prop(s, 'SoftRefActorClass').value.asset) != e['cls']:
            # M132 (2026-11-21): a game object's class changed in the project WITHOUT props._clsSwapped is NOT written - the game keeps its own
            # creature (Wild Variants / Wild Caves swaps were silently dropped). Said loudly so it cannot pass unnoticed again.
            (_ctx.get('log') or print)('  WARNING: %s: class change to %s ignored (set props._clsSwapped for a same-layout swap)' % (e.get('id'), e['cls'].split('.')[-1]))
    elif link_tags and e['id'] in link_tags:
        s = link_tag_struct(e['cls'], link_tags[e['id']])
    else:
        s = template_struct(e['cls'], need)
        if pr0.get('blobEdits'):
            s = _fitting_template(e, s, need)
    pos, sc = e['pos'], e.get('scale') or [1, 1, 1]
    tilt = e.get('tilt')                                                 # [pitch, roll]: a pin stuck to a paper bag, a tilted fan (user 2026-10-19: tilts were lost)
    if tilt is None and src:                                             # projects made before tilts were read: keep the tilt of the game's own entry
        try:
            p0, _, r0 = quat_to_rot(list(_prop(_prop(s, 'Transform').value, 'Rotation').value.values))
            tilt = [p0, r0]
        except (KeyError, AttributeError, StopIteration):
            tilt = None
    tilt = tilt or [0.0, 0.0]
    quat = rot_to_quat(float(tilt[0]), float(e.get('yaw') or 0.0), float(tilt[1]))
    drop = float((e.get('props') or {}).get('dropHeight') or 0)          # 'falls in from above': spawns this many cm above its floor point (LastNavPos stays on the floor)
    o = pr0.get('_orig') if src else None
    otilt = ((o or {}).get('tilt') or [0.0, 0.0]) if 'tilt' in e else tilt      # no tilt in the project = the game's own tilt: never a change
    moved = not o or any(abs(float(a) - float(b)) > 0.01 for a, b in zip(list(pos) + [e.get('yaw') or 0] + list(sc) + list(tilt),
                                                                          list(o['pos']) + [o.get('yaw') or 0] + list(o.get('scale') or [1, 1, 1]) + list(otilt))) or drop
    old_tr = None                                                        # where the entry stood before (for portal triggers kept in world space)
    if moved:
        try:
            t0 = _prop(s, 'Transform').value
            old_tr = (list(_prop(t0, 'Translation').value.values), quat_to_rot(list(_prop(t0, 'Rotation').value.values))[1])
        except (KeyError, AttributeError, StopIteration, ValueError):
            old_tr = None
    for tn in (('InitTransform', 'Transform') if moved else ()):        # an imported object that was not moved keeps its exact original transform (tilt included)
        tr = _prop(s, tn).value
        _prop(tr, 'Rotation').value.values[:] = quat
        _prop(tr, 'Translation').value.values[:] = [float(pos[0]), float(pos[1]), float(pos[2]) + drop]
        _prop(tr, 'Scale3D').value.values[:] = [float(sc[0]), float(sc[1]), float(sc[2])]
    if _ctx.get('sublevel') and not (src and src.get('map') == _ctx.get('slot')):      # templates come from other maps: the placement must belong to THIS map's sublevel
        try:
            _set(s, 'SubLevelName', _ctx['sublevel'])
        except KeyError:
            pass
    try:                                              # the game also keeps the last navmesh position of the object: it must follow the move (else the
        if moved:                                     # pod sinks / the exit hovers at the vanilla height)
            _prop(s, 'LastNavPos').value.values[:] = [float(pos[0]), float(pos[1]), float(pos[2])]
    except (KeyError, AttributeError, StopIteration):
        pass
    gi = _prop(s, 'GenerateInfo').value
    pr = e.get('props') or {}
    if not src or is_copy(e):                         # imported objects keep their own id (the save game links collected / killed objects to it); a COPY of one
        _set(gi, 'DebugUniqueId', unique_id(proj_name, e['id']))      # needs its own (user 2026-10-20: a copied clay bridge shared the built bridge's id - not buildable)
    _set(gi, 'GenerateNum', max(1, int(pr.get('num', 1))))
    _set(gi, 'GenerateRadius', float(pr.get('radius', 300.0)))
    ri = _prop(s, 'RebirthInfo').value
    _set(ri, 'ActivityTime', pr.get('activity', 'EActivityTime::Allday'))
    _set(ri, 'RebirthType', pr.get('rebirth', 'ERebirthType::NoRebirth'))
    _set(ri, 'CurrNum', max(1, int(pr.get('num', 1))))
    if pair_ids and e['id'] in pair_ids:
        _set(ri, 'MyID', pair_ids[e['id']][0]); _set(ri, 'RefID', pair_ids[e['id']][1])      # paired objects (Hariuo, Amembo ...) reference each other's ID
    bc = _prop(ri, 'BirthCond')
    if not src:
        if any('Night' in str(c) for c in (pr.get('birthCond') or [])):
            bc.value.items = [birth_cond_item(pr.get('nightMission', 0))]
        else:
            bc.value.items = []
    if not src:
        for holder, fld in (('RebirthInfo', 'EraseCond'), ('GenerateInfo', 'WakeCond'), ('GenerateInfo', 'SleepCond')):     # the template instance's own quest gating must not leak into yours
            try:
                _prop(_prop(s, holder).value, fld).value.items = []
            except (KeyError, AttributeError):
                pass
    if src and pr.get('conds') is not None:                  # imported object with edited rules: the editor list replaces the original conditions
        for holder, fld in (('RebirthInfo', 'BirthCond'), ('RebirthInfo', 'EraseCond'), ('GenerateInfo', 'WakeCond'), ('GenerateInfo', 'SleepCond')):
            try:
                _prop(_prop(s, holder).value, fld).value.items = []
            except (KeyError, AttributeError):
                pass
    if not src or pr.get('conds') is not None:
        apply_conditions(s, pr)
    if src and pr.get('_birthEdited'):                         # night toggle / pattern of an imported object: only its NightAdventurePattern entry changes
        keep = [it for it in bc.value.items if 'NightAdventurePattern' not in str(getattr(_prop(it, 'Condition').value, 'text', ''))]
        night = any('Night' in str(c) for c in (pr.get('birthCond') or []))
        bc.value.items = keep + ([birth_cond_item(pr.get('nightMission', 0))] if night else [])
    if pr.get('contents'):
        from . import placefx
        placefx.apply_contents(s, pr['contents'])                  # what the object releases (egg / pot / jelly / spawner ... slots)
    if pr.get('_buried'):                                             # treasure under a dig spot: vanilla flags + 'initialise its location' like the original buried treasures
        _prop(s, 'GenerateFlags').value = 1
        ci = _prop(s, 'CarriedInfo').value
        _prop(ci, 'bEnableInitializeLocation').value = True
        _prop(ci, 'InitializeInterval').value = 3
    if pr.get('_flags') is not None:
        _prop(s, 'GenerateFlags').value = int(pr['_flags'])
    if pr.get('pullItem') is not None or pr.get('pullNeed') is not None:   # Apex Flukeweed (map editor fields): held item index + Pikmin needed (0 = the item's weight)
        pr = dict(pr, _aiDynFloat=(12, -1.0 - (int(pr.get('pullItem') or 0) + 4096 * max(0, min(100, int(pr.get('pullNeed') or 0))))))      # 4096: the Flukeweed list is every item of the game (apexfw/flukeitems.py)
    if pr.get('_aiDynFloat'):                                          # a float in the object's per-instance AI data (e.g. an Apex Flukeweed's held item)
        import struct as _st
        off, val = pr['_aiDynFloat']
        asp = _prop(s, 'ActorSerializeParameter').value
        blob = next(q for q in asp.props if q.name == 'AI')
        dyn = next(q for q in blob.value.props if q.name == 'Dynamic')
        raw = bytearray(int(x) for x in dyn.value.items)
        if len(raw) < off + 4:
            raise KeyError('AI dynamic data has %d bytes, no float at %d' % (len(raw), off))
        raw[off:off + 4] = _st.pack('<f', float(val))
        dyn.value.items = list(raw)
    if pr.get('switchId'):                                             # the SwitchID in the object's per-instance AI data (buttons, switch gates, the Apex Phosbat bulb)
        s = _set_switch_id(s, str(pr['switchId']))
    if pr.get('blobEdits'):                                            # typed edits of the object's saved component data (Parameters section)
        from . import params
        params.apply_struct(s, pr['blobEdits'], _ctx.get('log'))
    if '/GGeyser' in (e.get('cls') or '') and pr.get('linkB') and len(pr['linkB']) >= 3:
        # where the geyser launches the Captain (user 2026-10-28: 'the geyser doesnt launch me to the place i picked'): 3 floats in its AI static data,
        # the landing offset in its own frame - on all 43 game geysers they equal the end of its nav link (Area001: -765 / 225 / -55). They sit just
        # before a fixed tail (i32 0, f32 1000, u8 1, f32 30, f32 50); earlier optional points shift the offset, so the tail is searched
        from . import params as PA
        import struct as _gs
        b = PA.blocks_of_struct(s).get(('AI', 'Static'))
        k = b.rfind(_gs.pack('<fBff', 1000.0, 1, 30.0, 50.0)) if b else -1
        if k >= 16:
            o = k - 16
            PA.apply_struct(s, [{'sec': 'AI', 'part': 'Static', 'off': o + 4 * c, 'type': 'f32', 'old': b[o + 4 * c:o + 4 * c + 4].hex(), 'value': float(pr['linkB'][c])} for c in range(3)], _ctx.get('log'))
        elif _ctx.get('log'):
            _ctx['log']('  geyser %s: its landing data was not found, it keeps the game\'s landing' % (e.get('name') or e.get('id')))
    if old_tr:
        move_portal_trigger(s, old_tr[0], old_tr[1], [float(pos[0]), float(pos[1]), float(pos[2]) + drop], float(e.get('yaw') or 0.0))
    if 'BridgeFlexible' in (e.get('cls') or '') and (pr.get('_bridgeN') or OL_changed(e, _ctx.get('slot'))):   # a clay bridge's length is always written, by field name,
        try:                                                             # whatever game copy it starts from (user 2026-10-21: "the bridge lengths aren't built every time?");
            from . import objlinks as OL                                 # its path start / end = the same points as its baked path (objlinks.bridge_path,
            n = OL.bridge_sections(e, _ctx.get('slot'))                  # user 2026-10-22: "Pikmin don't walk on the new bridge")
            _, _, la, lb = OL.bridge_path(e, _ctx.get('slot'))
            _patch_blob(s, 'AI', 'Static', 'BridgeFlexible', {'Sections to build': n, 'Path start (offset) X': la[0], 'Path start (offset) Y': la[1], 'Path start (offset) Z': la[2],
                                                             'Path end (offset) X': lb[0], 'Path end (offset) Y': lb[1], 'Path end (offset) Z': lb[2]})
        except Exception as ex:
            if _ctx.get('log'):
                _ctx['log']('  WARNING: length of clay bridge "%s" not written (%s)' % (e.get('name'), ex))
    if pr.get('numGate') and (e.get('cls') or '').endswith('/GTriggerDoor.GTriggerDoor_C'):     # S94: a numbered gate's list, counting box and wait time
        try:
            from . import numgate, params
            asp = _prop(s, 'ActorSerializeParameter').value
            st = next(q for q in next(q for q in asp.props if q.name == 'AI').value.props if q.name == 'Static')
            st.value.items = list(numgate.write(bytes(int(x) & 0xFF for x in st.value.items), pr['numGate']))
        except Exception as ex:
            if _ctx.get('log'):
                _ctx['log']('  WARNING: numbered gate "%s" not written (%s)' % (e.get('name'), ex))
    if pr.get('campGuard') and '/Camp/' in (e.get('cls') or ''):     # 2026-12-03: a landing spot that opens when the creatures of its list (inside its box) are defeated
        try:
            from . import campguard
            asp = _prop(s, 'ActorSerializeParameter').value
            st = next(q for q in next(q for q in asp.props if q.name == 'AI').value.props if q.name == 'Static')
            g = pr['campGuard']
            if g.get('ids') is not None and _ctx.get('proj'):
                g = campguard.resolve(_ctx['proj'], e)                    # the picked enemies -> their kinds + a box round where they stand now
            st.value.items = list(campguard.write(e['cls'], bytes(int(x) & 0xFF for x in st.value.items), {'cids': g.get('cids') or [], 'half': g.get('half') or [0, 0, 0]}))
            if _ctx.get('log'):
                _ctx['log']('  landing spot "%s": unlocks when %s are defeated' % (e.get('name'), ', '.join(g.get('cids') or []) or 'nothing (always open)')
                            + (' (%d picked enemies no longer in the map)' % len(g['missing']) if g.get('missing') else ''))
        except Exception as ex:
            if _ctx.get('log'):
                _ctx['log']('  WARNING: landing spot "%s": its enemy list was not written (%s)' % (e.get('name'), ex))
    if 'WallFlexible' in (e.get('cls') or '') and pr.get('_wallN'):    # S88: a climbing wall's height (sections) = the one its links and closed floor are made for
        try:
            from . import objlinks as OL
            _patch_blob(s, 'AI', 'Static', e['cls'].split('/')[-1].split('.')[0][1:], {'Sections to build': OL.wall_sections(e, _ctx.get('slot'))})
        except Exception as ex:
            if _ctx.get('log'):
                _ctx['log']('  WARNING: height of climbing wall "%s" not written (%s)' % (e.get('name'), ex))
    if pr.get('path'):                                                 # a path object (enemy path GSpline*, moving platform GMoveFloor*): new points, relative to the object
        from . import ddtlayout, params
        asp = _prop(s, 'ActorSerializeParameter').value
        sec, part = params.path_block(e['cls'])
        st = next(q for q in _prop(asp, sec).value.props if q.name == part)
        a = math.radians(e.get('yaw') or 0.0); c, sn = math.cos(a), math.sin(a)
        rel = [[(x - pos[0]) * c + (y - pos[1]) * sn, -(x - pos[0]) * sn + (y - pos[1]) * c, z - pos[2]] for x, y, z in pr['path']]
        if '/GMoveFloor' in e['cls'] and rel:
            rel[0] = [0.0, 0.0, 0.0]                                   # a platform's route starts at the platform itself (all game platforms)
        tg = md = None
        if '/GZipline' in e['cls'] and len(rel) >= 2:                  # S87: a wire starts at its block, carries its own tangents (game: modes 0, 1, 4 ...)
            from . import zipline
            rel[0] = [0.0, 0.0, 0.0]
            tg = zipline.tangents(rel); md = [0, 1] + [4] * (len(rel) - 2)
        st.value.items = list(ddtlayout.write_spline(bytes(int(x) & 0xFF for x in st.value.items), rel, tg, md))
    if pr.get('pathTag') and '/GSpline' in (e.get('cls') or ''):    # an enemy path with a name of its own (the editor gives one when its name is taken)
        from . import ddtlayout, params
        asp = _prop(s, 'ActorSerializeParameter').value
        sec, part = params.path_block(e['cls'])
        st = next(q for q in _prop(asp, sec).value.props if q.name == part)
        try:
            st.value.items = list(ddtlayout.write_spline_tag(bytes(int(x) & 0xFF for x in st.value.items), pr['pathTag']))
        except ValueError as ex:
            if _ctx.get('log'):
                _ctx['log']('  WARNING: path name of "%s" not written (%s)' % (e.get('name'), ex))
    if pr.get('wallNum') and ('VarGate' in (e.get('cls') or '') or 'TriggerDoor' in (e.get('cls') or '')):        # (2026-11-17 also switch doors and numbered gates: same byte, 39 + 17 game gates) a gate's length: AddWallNum = int32 at byte 63 of ActorParameter / Static (all 104 game gates)
        import struct as _st
        asp = _prop(s, 'ActorSerializeParameter').value
        stat = next(q for q in _prop(asp, 'ActorParameter').value.props if q.name == 'Static')
        raw = bytearray(int(x) & 0xFF for x in stat.value.items)
        if len(raw) == 71:
            _st.pack_into('<i', raw, 63, max(1, min(30, int(pr['wallNum']))))
            stat.value.items = list(raw)
        elif _ctx.get('log'):
            _ctx['log']('  length of %s not written: unexpected settings layout (%d bytes)' % (e.get('name'), len(raw)))
    if pr.get('drops') is not None:                                    # this enemy's own drop list (what it leaves behind)
        from . import ddtlayout
        asp = _prop(s, 'ActorSerializeParameter').value
        stat = next(q for q in _prop(asp, 'AI').value.props if q.name == 'Static')
        raw = bytes(int(x) & 0xFF for x in stat.value.items)
        try:
            base = ddtlayout.drop_base(raw)
            if base is None:
                raise ValueError('this object has no drop list')
            new = ddtlayout.write_drops(raw, pr['drops'], lambda i: unique_id(proj_name, '%s/drop%d' % (e['id'], i)), base, enemy_drop=_enemy_drop)
            stat.value.items = list(new)
        except Exception as ex:
            if _ctx.get('log'):
                _ctx['log']('  drops of %s not written: %s' % (e.get('name'), ex))
    return s


def source_tilts(project, proj):
    """{entity id: [pitch, roll]} for objects of a game map / mod that the game tilts, in projects made before tilts were read"""
    out, cache = {}, {}
    for e in proj.get('entities', []):
        src = (e.get('props') or {}).get('_source')
        if not src or 'tilt' in e:
            continue
        key = src.get('path') or (src['map'], src['file'])
        try:
            if key not in cache:
                path = config.project_dir(project) / src['path'] if src.get('path') else LEGACY_MAPS() / src['map'] / 'ActorPlacementInfo' / (src['file'] + '.uasset')
                cache[key] = _gen_list_prop(_load(path)).value.items
            it = cache[key][int(src['index'])]
            p, _, r = quat_to_rot(list(_prop(_prop(it, 'Transform').value, 'Rotation').value.values))
        except Exception:
            continue
        if abs(p) > 0.05 or abs(r) > 0.05:
            out[e['id']] = [round(p, 3), round(r, 3)]
    return out


def source_struct(src, project=None):
    """the original placement entry an imported entity came from: {'map', 'file', 'index'} (game) or {'path', 'index'} (a mod's file copied into the project)"""
    if src.get('path'):
        path = config.project_dir(project) / src['path']
    else:
        path = LEGACY_MAPS() / src['map'] / 'ActorPlacementInfo' / (src['file'] + '.uasset')
    return clone(_gen_list_prop(_load(path)).value.items[int(src['index'])])


def _set_switch_id(s, new_id):
    """replace the SwitchID FString (int32 length incl. NUL + ASCII) in the AI static data; the template's own id is the one string that names a switch"""
    import re as _re, struct as _st
    asp = _prop(s, 'ActorSerializeParameter').value
    blob = next(q for q in asp.props if q.name == 'AI')
    stat = next(q for q in blob.value.props if q.name == 'Static')
    raw = bytes(int(x) for x in stat.value.items)
    found = []
    for m in _re.finditer(rb'(?s)(....)([A-Za-z0-9_]{1,63})\x00', raw):
        n = _st.unpack('<i', m.group(1))[0]
        if n == len(m.group(2)) + 1 and m.group(2) != b'None' and _re.search(rb'(?i)switch|^sw', m.group(2)):
            found.append(m)
    if len(found) != 1:
        raise KeyError('switchId: expected one switch name in the template AI data, found %s' % [f.group(2) for f in found])
    m = found[0]
    nb = new_id.encode('ascii')
    raw = raw[:m.start()] + _st.pack('<i', len(nb) + 1) + nb + b'\x00' + raw[m.end():]
    stat.value.items = list(raw)
    return s


def explore_name(struct) -> str:
    try:
        return str(_prop(struct, 'ExploreRateType').value.text)
    except KeyError:
        return 'EExploreRateTargetType::None'


# which AP file suffix a category goes to
def _mode_suffix(suf, mode, owned, byfile):
    """the file a new object of kind suf (Teki / Objects / NPC / Sound / Teki_Night) goes into in a mode project"""
    if suf in owned:
        if mode == 'day' and suf in ('Teki', 'Objects') and suf + '_Day' in owned:
            return suf + '_Day'                               # 'Objects' is shared with the night: a new day object goes into the day file
        if mode == 'night' and suf in ('Teki', 'Objects') and suf + '_Night' in owned:
            return suf + '_Night'
        return suf
    base = suf.split('_')[0]
    tries = {'hero': ['Hero_' + base, 'Hero_Objects'], 'day': [base + '_Day', 'Objects_Day', 'Objects'], 'night': [base + '_Night', 'Objects_Night', 'Objects']}.get(mode, [])
    for t in tries:
        if t in owned and t in byfile:
            return t
    return next(iter(sorted(owned)))


def suffix_for(e: dict) -> str:
    c = e.get('category')
    if c == 'Enemy':
        return 'Teki'
    if c == 'NPC':
        return 'NPC'
    if c == 'Sound':
        return 'Sound'
    return 'Objects'


# editor volume type -> game gimmick class (all are 100 x 100 x 100 cm boxes scaled by Scale3D)
VOLUME_CLASS = {
    'water': 'GWaterBox', 'airwall': 'GAirWallBox', 'navmodifier': 'GNavMeshTrigger', 'killplane': 'GWaterBoxDeep',
    'camera': 'GNarrowSpaceBox', 'poison': None, 'lava': None, 'electric': None, 'fire': None, 'drone': None, 'sound': None, 'gas': None,
}


VENT_CLASS = {'lava': 'GHiba', 'poison': 'GHibaPoison', 'electric': 'GHibaDenki', 'gas': 'GHibaBubble', 'ice': 'GHibaIce'}


def volumes_to_entities(proj: dict, log):
    cat = {c['name']: c for c in gameindex.build_catalog()}
    out = []
    for v in proj.get('volumes', []):
        if v['type'] == 'fire' and 'GFireFloor350uu' in cat:
            # fire hazard = a grid of the game's 350 cm fire floor tiles
            c = cat['GFireFloor350uu']
            nx, ny = max(1, round(v['size'][0] / 350.0)), max(1, round(v['size'][1] / 350.0))
            if nx * ny > 144:
                log('  fire volume too large (%d tiles), capped to 12x12' % (nx * ny)); nx, ny = min(nx, 12), min(ny, 12)
            for i in range(nx):
                for j in range(ny):
                    out.append({'id': 'vol_%s_%d_%d' % (v['id'], i, j), 'kind': 'game', 'cls': c['cls'], 'name': 'GFireFloor350uu', 'category': c['category'],
                                'pos': [v['center'][0] + (i - (nx - 1) / 2) * 350.0, v['center'][1] + (j - (ny - 1) / 2) * 350.0, v['center'][2]], 'yaw': 0.0, 'scale': [1, 1, 1],
                                'props': {'num': 1, 'radius': 0.0, 'activity': 'EActivityTime::Allday', 'rebirth': 'ERebirthType::NoRebirth', 'birthCond': []}})
            continue
        if v['type'] in VENT_CLASS and VENT_CLASS[v['type']] in cat:
            # vent hazards (the game's "Hiba" objects: fire, poison, electric, bubble/gas vents) on a grid inside the volume
            c = cat[VENT_CLASS[v['type']]]
            nx, ny = max(1, round(v['size'][0] / 450.0)), max(1, round(v['size'][1] / 450.0))
            nx, ny = min(nx, 10), min(ny, 10)
            for i in range(nx):
                for j in range(ny):
                    out.append({'id': 'vol_%s_%d_%d' % (v['id'], i, j), 'kind': 'game', 'cls': c['cls'], 'name': VENT_CLASS[v['type']], 'category': c['category'],
                                'pos': [v['center'][0] + (i - (nx - 1) / 2) * v['size'][0] / nx, v['center'][1] + (j - (ny - 1) / 2) * v['size'][1] / ny, v['center'][2]], 'yaw': 0.0, 'scale': [1, 1, 1],
                                'props': {'num': 1, 'radius': 300.0, 'activity': 'EActivityTime::Allday', 'rebirth': 'ERebirthType::NoRebirth', 'birthCond': []}})
            continue
        if v['type'] == 'sound':
            # ambient sound = one of the game's BP_AmbientSound* actors at the volume centre (the actor's own attenuation defines the area)
            kind = (proj.get('slot') or {}).get('kind')
            cname = v.get('soundClass') or ('BP_AmbientSoundMulti_Cave' if kind == 'cave' else 'BP_AmbientSound_Area001')
            if cname in cat:
                c = cat[cname]
                out.append({'id': 'vol_' + v['id'], 'kind': 'game', 'cls': c['cls'], 'name': cname, 'category': c['category'], 'pos': list(v['center']), 'yaw': v.get('yaw', 0.0),
                            'scale': [1, 1, 1], 'props': {'num': 1, 'radius': 300.0, 'activity': 'EActivityTime::Allday', 'rebirth': 'ERebirthType::AlwaysRebirth', 'birthCond': []}})
                continue
        cname = VOLUME_CLASS.get(v['type'])
        if not cname or cname not in cat:
            log('  volume "%s" has no equivalent game object and is not exported' % v['type'])
            continue
        c = cat[cname]
        sx, sy, sz = [max(float(x), 1.0) / 100.0 for x in v['size']]
        out.append({'id': 'vol_' + v['id'], 'kind': 'game', 'cls': c['cls'], 'name': cname, 'category': c['category'],
                    'pos': [v['center'][0], v['center'][1], v['center'][2] + v['size'][2] / 2.0], 'yaw': v.get('yaw', 0.0), 'scale': [sx, sy, sz],
                    'props': {'num': 1, 'radius': 0.0, 'activity': 'EActivityTime::Allday', 'rebirth': 'ERebirthType::NoRebirth', 'birthCond': []}})
    if out:
        log('  %d volumes exported as game objects (%s)' % (len(out), ', '.join(sorted({e['name'] for e in out}))))
    return out


def OL_changed(e, slot=None):
    from . import objlinks as OL
    return OL.bridge_changed(e, slot)


def rot_to_quat(pitch, yaw, roll):
    """Unreal FRotator (degrees) -> FQuat [x, y, z, w] (FRotator::Quaternion)"""
    import math
    sp, cp = math.sin(math.radians(pitch) / 2), math.cos(math.radians(pitch) / 2)
    sy, cy = math.sin(math.radians(yaw) / 2), math.cos(math.radians(yaw) / 2)
    sr, cr = math.sin(math.radians(roll) / 2), math.cos(math.radians(roll) / 2)
    return [cr * sp * sy - sr * cp * cy, -cr * sp * cy - sr * cp * sy, cr * cp * sy - sr * sp * cy, cr * cp * cy + sr * sp * sy]


def quat_to_rot(q):
    """FQuat [x, y, z, w] -> (pitch, yaw, roll) degrees (FQuat::Rotator)"""
    import math
    x, y, z, w = q
    sing = z * x - w * y
    yaw = math.degrees(math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))
    if sing < -0.4999995:
        return -90.0, yaw, _norm(-yaw - 2 * math.degrees(math.atan2(x, w)))
    if sing > 0.4999995:
        return 90.0, yaw, _norm(yaw - 2 * math.degrees(math.atan2(x, w)))
    pitch = math.degrees(math.asin(max(-1.0, min(1.0, 2 * sing))))
    roll = math.degrees(math.atan2(-2 * (w * x + y * z), 1 - 2 * (x * x + y * y)))
    return pitch, yaw, roll


def _norm(a):
    a = (a + 180.0) % 360.0 - 180.0
    return a


def write_map_placements(proj: dict, stage: Path, log) -> dict:
    """Replace the placement lists of proj['slot']['map'] with the project's game entities. Returns a summary."""
    slot = proj['slot']['map']
    if not slot:
        raise ValueError('no game map chosen to replace (Build tab)')
    _ctx['sublevel'] = slot.rstrip('/').split('/')[-1]
    _ctx['slot'] = slot
    _ctx['files'] = list(proj['slot']['files']) if proj['slot'].get('files') else None
    mdir = LEGACY_MAPS() / slot / 'ActorPlacementInfo'
    files = {f.name.replace('.uasset', ''): f for f in sorted(mdir.glob('AP_*.uasset'))}
    byfile = {}
    for name in files:
        if name.startswith('APL_'):
            continue
        suffix = name.split('_P_', 1)[1] if '_P_' in name else name.rsplit('_', 1)[-1]
        byfile[suffix] = name
    append = bool(proj['slot'].get('append'))      # add to the map's existing placements instead of replacing them (enemy added to a vanilla area)
    owned = set(proj['slot']['files']) if proj['slot'].get('files') else None     # mode projects: only these files are written
    mode = proj['slot'].get('mode')
    ents = [e for e in proj['entities'] if e.get('kind') == 'game' and e.get('cls')] + volumes_to_entities(proj, log)
    ents = _expand_buried(proj, ents, log)
    ents = _expand_bridge_under(proj, ents, log)
    # (the No navmesh paint is baked into the navigation now - navbake.nonav_modifiers; the in-game blockers of _expand_nonav did nothing on a static floor)
    ents = _expand_ambush(proj, ents, log)
    ents = _unique_portals(proj, ents, slot, log)
    groups = {}
    _ctx['project'] = proj.get('name')
    _ctx['log'] = log
    for e in ents:
        suf = suffix_for(e)
        own = (e.get('props') or {}).get('_apFile')
        if own and own in byfile:
            groups.setdefault(own, []).append(e)
            continue
        if append and suf == 'Teki' and 'Teki' not in byfile and 'Teki_Day' in byfile:
            suf = 'Teki_Day'
        if e.get('props', {}).get('birthCond') and suf == 'Teki' and 'Teki_Night' in byfile:
            suf = 'Teki_Night'
        if owned is not None:                                  # a day / night / Shipwreck Tale project: new objects go into that mode's own file
            suf = _mode_suffix(suf, mode, owned, byfile)
        if suf not in byfile:
            fallback = 'Objects' if 'Objects' in byfile else next(iter(byfile))
            log('  note: map has no %s file; "%s" goes into %s' % (suf, e.get('name'), fallback))
            suf = fallback
        groups.setdefault(suf, []).append(e)
    pair_ids = {}
    nid = 100
    for l in proj.get('links', []):
        if l.get('kind') == 'pair':
            pair_ids[l['from']] = (nid, nid + 1); pair_ids[l['to']] = (nid + 1, nid); nid += 2
    if pair_ids:
        log('  %d paired objects (MyID/RefID)' % len(pair_ids))
    link_tags = {}
    ti = 0
    for l in proj.get('links', []):
        if l.get('kind') == 'trigger' and ti < 100:
            tag = 'switch%02d' % ti; ti += 1
            link_tags[l['from']] = tag; link_tags[l['to']] = tag
    if link_tags:
        log('  %d trigger links (shared link tags switch00..)' % ti)
    summary = {'files': {}, 'entities': len(ents)}
    explore = {}
    explore_g = {'main': {}, 'hero': {}, 'lvs': {}}                     # per explore-count file: APN_<map>_P (main game) / APN_<map>_P_Hero (Shipwreck Tale)
    replace = proj['slot'].get('replace') or {}              # {old class path: new class path}: every placement of the old class in this map becomes the new one
    clear = bool(proj['slot'].get('clearEnemies'))           # append mode: the map's own enemies (classes under /Placeables/Teki/) are left out
    for suf, name in byfile.items():
        if owned is not None and suf not in owned:
            continue                                          # another mode's file (night / day / Shipwreck Tale): untouched
        if append and not groups.get(suf) and not replace and not clear:
            continue                                          # untouched files stay exactly as in the game
        pkg = Package.load(files[name]).parse_exports()      # fresh copy, do not use the cache
        prop = _gen_list_prop(pkg)
        new_items = list(prop.value.items) if append else []
        if clear:
            keep = [it for it in new_items if '/Placeables/Teki/' not in str(_prop(it, 'SoftRefActorClass').value.asset)]
            if len(keep) != len(new_items):
                log('  %s: %d enemy placement(s) removed (%s)' % (name, len(new_items) - len(keep), ', '.join(sorted({str(_prop(it, 'SoftRefActorClass').value.asset).split('.')[-1]
                                                                                                              for it in new_items if it not in keep}))))
            ncleared = len(new_items) - len(keep)
            new_items = keep
        else:
            ncleared = 0
        nrep = 0
        limits = proj['slot'].get('replaceLimit') or {}                 # {class path: N}: only the first N placements of that class (file order) are replaced
        done = proj.setdefault('_replaced', {})
        for it in new_items:
            old = str(_prop(it, 'SoftRefActorClass').value.asset)
            only = (proj['slot'].get('replaceIn') or {}).get(old)          # {class path: text}: only in placement files whose name contains it
            at = (proj['slot'].get('replaceAt') or {}).get(old)            # {class path: [x, y]}: only the placement within 50 cm of that spot
            if at is not None:
                try:
                    tp = _prop(_prop(it, 'InitTransform').value, 'Translation').value
                    px, py = [float(_prop(tp, a).value) if hasattr(tp, 'props') else float(getattr(tp, a.lower())) for a in ('X', 'Y')]
                    if (px - at[0]) ** 2 + (py - at[1]) ** 2 > 50.0 ** 2:
                        continue
                except Exception as ex:
                    log('  %s: position of a %s not readable (%s): not replaced' % (name, old.split('.')[-1], ex)); continue
            if old in replace and (not only or only in name) and (old not in limits or done.get(old, 0) < limits[old]):
                done[old] = done.get(old, 0) + 1
                try:
                    tr = _prop(_prop(it, 'InitTransform').value, 'Translation').value
                    xyz = [round(float(getattr(tr, a, getattr(tr, a.upper(), 0))), 1) for a in ('x', 'y', 'z')] if not hasattr(tr, 'props') else [round(float(_prop(tr, a).value), 1) for a in ('X', 'Y', 'Z')]
                    log('  %s: %s #%d at %s -> %s' % (name, old.split('.')[-1], done[old], xyz, replace[old].split('.')[-1]))
                except Exception:
                    pass
                _prop(it, 'SoftRefActorClass').value.asset = replace[old]
                _empty_components(_prop(it, 'ActorSerializeParameter').value)        # the old class's saved component values do not apply to the new class
                nrep += 1
        if replace and nrep:
            log('  %s: %d placement(s) of %s replaced' % (name, nrep, ', '.join(k.split('.')[-1] for k in replace)))
        if append and not groups.get(suf) and not nrep and not ncleared:
            continue
        _ctx['proj'] = proj                                              # build_entry: a landing spot's picked enemies (campguard.resolve)
        for e in groups.get(suf, []):
            try:
                s = build_entry(proj['name'], e, pair_ids, link_tags)
            except KeyError as ex:
                log('  skipped %s (%s): %s' % (e.get('name'), e['cls'], ex)); continue
            new_items.append(s)
            n = explore_name(s)
            explore[n] = explore.get(n, 0) + 1
            eg = explore_g[_apn_group(suf)]
            eg[n] = eg.get(n, 0) + 1
        prop.value.items = new_items
        rel = files[name].relative_to(config.LEGACY)
        out = stage / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        pkg.save(out)
        summary['files'][name] = len(new_items)
        log('  %s: %d placements' % (name, len(new_items)))
    if not append:
        vanilla = None
        if proj['slot'].get('edit'):                # edit mode: the game's counts include things hidden in containers (a survivor in a pot):
            vanilla = {}                            # keep them and only add the difference of the placed objects
            vanilla_g = {'main': {}, 'hero': {}, 'lvs': {}}
            for suf, name in byfile.items():
                if owned is not None and suf not in owned:
                    continue                        # mode project: only its own files were rewritten, so only they count
                for it in _gen_list_prop(_load(files[name])).value.items:
                    n = explore_name(it)
                    vanilla[n] = vanilla.get(n, 0) + 1
                    vg = vanilla_g[_apn_group(suf)]
                    vg[n] = vg.get(n, 0) + 1
            _write_apn(slot, stage, explore, log, vanilla, explore_g, vanilla_g)
        else:
            _write_apn(slot, stage, explore, log, vanilla)
    return summary


BLOCKER = '/Game/Carrot4/Placeables/Gimmicks/NavMeshTrigger/GNavMeshTrigger.GNavMeshTrigger_C'


def _patch_blob(s, sec, part, short, values):
    """set named fields of one parameter block of a placement entry ({label: value}); the layout comes from ddtlayout like the Parameters panel"""
    from . import params as PA, ddtlayout as D
    b = PA.blocks_of_struct(s).get((sec, part))
    if b is None:
        raise KeyError('%s.%s' % (sec, part))
    f, _ = D.describe_named(short, sec, part, b)
    by = {x['label']: x for x in f}
    edits = [{'sec': sec, 'part': part, 'off': by[k]['off'], 'type': {'f32': 'f32', 'i32': 'i32', 's': 'str'}.get(by[k]['type'], by[k]['type']),
              'old': b[by[k]['off']:by[k]['off'] + by[k]['len']].hex(), 'value': v} for k, v in values.items()]
    PA.apply_struct(s, edits)


def _expand_nonav(proj, ents, log):
    """the No navmesh paint (user 2026-10-27: "a way to paint something that the navmesh doesnt go over it"): every painted patch becomes path blockers
    nothing opens - GNavMeshTrigger like the one under a low clay bridge (_expand_bridge_under): its nav collision box closes the floor inside it, its
    overlap box is 1 cm and 1 m under the ground so no leader ever walks into it. Boxes merged from 40 cm blocks (coarser when there are very many).
    GAME-untested (the same object and settings as the bridge blocker)."""
    import numpy as np
    from . import project as PRJ
    name, t = proj.get('name'), proj.get('terrain') or {}
    if not name or not t.get('n'):
        return ents
    try:
        m = PRJ.load_nonav(name, t['n'])
    except Exception:
        m = None
    if m is None:
        return ents
    n, cell, (ox, oy) = t['n'], float(t['cell']), t['origin']
    h = PRJ.load_height(name)
    for k in (2, 4, 8, 16):                                  # block size in cells: as fine as 300 boxes allow
        nb = -(-n // k)
        pad = np.zeros((nb * k, nb * k), bool); pad[:n, :n] = m
        blk = pad.reshape(nb, k, nb, k).any(axis=(1, 3))
        rects, open_ = [], {}
        for r in range(nb + 1):
            row = blk[r] if r < nb else np.zeros(nb, bool)
            d = np.diff(np.r_[0, row.astype(np.int8), 0]); runs = list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))
            nxt = {}
            for run in runs:
                nxt[run] = open_.pop(run, r)
            rects += [(c0, c1, r0, r) for (c0, c1), r0 in open_.items()]
            open_ = nxt
        if len(rects) <= 300:
            break
    out = list(ents)
    for q, (c0, c1, r0, r1) in enumerate(rects):
        i0, i1, j0, j1 = r0 * k, min(r1 * k, n) - 1, c0 * k, min(c1 * k, n) - 1
        hz = h[i0:i1 + 1, j0:j1 + 1]; zlo, zhi = float(hz.min()), float(hz.max()); mid = (zlo + zhi) / 2
        try:
            s = template_struct(BLOCKER)
            _patch_blob(s, 'NavMeshTrigger', 'Static', 'NavMeshTrigger', {
                'Overlap box extent X': 1.0, 'Overlap box extent Y': 1.0, 'Overlap box extent Z': 1.0,
                'Nav collision box extent X': (j1 - j0 + 1) * cell / 2, 'Nav collision box extent Y': (i1 - i0 + 1) * cell / 2,
                'Nav collision box extent Z': (zhi - zlo) / 2 + 160.0, 'Path blocker id': 'NoNav_%d' % q})
        except Exception as ex:
            log('  no-navmesh paint: no path blocker (%s)' % ex); return ents
        out.append({'id': 'nonav_%d' % q, 'kind': 'game', 'cls': BLOCKER, 'name': 'no navmesh (painted)', 'category': 'Gimmick',
                    'pos': [ox + (j0 + j1) / 2 * cell, oy + (i0 + i1) / 2 * cell, mid - 100.0], 'yaw': 0.0, 'scale': [1, 1, 1],
                    'props': {'num': 1, 'radius': 300.0, '_template': s, 'activity': 'EActivityTime::Allday', 'rebirth': 'ERebirthType::NoRebirth'}})
    log('  no-navmesh paint: %.0f m2 closed for the Pikmin floor with %d path blockers (%d cm blocks)' % (m.sum() * (cell / 100) ** 2, len(rects), k * cell))
    return out


def _expand_bridge_under(proj, ents, log):
    """a clay bridge with props.underBlock (user 2026-10-20: "set the underside of the sloped bridge as not walkable so Pikmin don't get stuck if it is too
    close to the ground"): a path blocker under the low part. A GNavMeshTrigger closes the floor inside its nav collision box until the leader walks into
    its OVERLAP box (OpenRule Enter) - that box is made 1 cm and put 1 m under the ground, so nothing ever opens it. GAME-untested."""
    out = []
    for e in ents:
        out.append(e)
        ub = (e.get('props') or {}).get('underBlock')
        if not ub or 'BridgeFlexible' not in (e.get('cls') or ''):
            continue
        try:
            s = template_struct(BLOCKER)
            y0, y1, gz = float(ub['y0']), float(ub['y1']), float(ub['gz'])
            _patch_blob(s, 'NavMeshTrigger', 'Static', 'NavMeshTrigger', {
                'Overlap box extent X': 1.0, 'Overlap box extent Y': 1.0, 'Overlap box extent Z': 1.0,
                'Nav collision box extent X': 110.0, 'Nav collision box extent Y': max(20.0, (y1 - y0) / 2 + 20), 'Nav collision box extent Z': 160.0,
                'Path blocker id': 'BridgeUnder_' + re.sub(r'[^A-Za-z0-9]', '', e['id'])[:12]})
        except Exception as ex:
            log('  clay bridge "%s": no blocker under it (%s)' % (e.get('name'), ex)); continue
        a = math.radians(e.get('yaw') or 0); ym = (y0 + y1) / 2
        x, y = e['pos'][0] - ym * math.sin(a), e['pos'][1] + ym * math.cos(a)
        out.append({'id': e['id'] + '_under', 'kind': 'game', 'cls': BLOCKER, 'name': 'path blocker under a bridge', 'category': 'Gimmick',
                    'pos': [x, y, gz - 100.0], 'yaw': e.get('yaw', 0), 'scale': [1, 1, 1],
                    'props': {'num': 1, 'radius': 300.0, '_template': s, 'activity': (e.get('props') or {}).get('activity'), 'rebirth': 'ERebirthType::NoRebirth'}})
        log('  clay bridge "%s": the floor under it is closed for %.1f m (a path blocker nothing opens)' % (e.get('name'), (y1 - y0) / 100.0))
    return out


SPAWNER = '/Game/Carrot4/Placeables/Gimmicks/ActorSpawner/GActorSpawner.GActorSpawner_C'


def _portal_number(s):
    """(Portal number, its field) of an entry's PortalTrigger data, or (None, None)"""
    from . import params as PA, ddtlayout as DL
    try:
        b = PA.blocks_of_struct(s).get(('PortalTrigger', 'Static'))
        f = next(x for x in DL.portal(b)[0] if x['label'] == 'Portal number') if b else None
    except Exception:
        return None, None
    return (f['value'], f) if f else (None, None)


def _unique_portals(proj, ents, slot, log):
    """S73 (user 2026-10-22: 'make sure that every new entrance gets merged with the portal logic and gets a unique number, so it becomes one working
    object'): a NEW portal object (a copy of a game entrance / exit / hole, or one placed from the library) gets the next free Portal number of the map
    when its number is taken (a copied entrance kept its original's number and never offered to enter), and a copy drops the original's spawn
    conditions unless you set your own (Sage Leaf's entrance waits for Olimar's Shipwreck Tale). Its trigger point follows it (move_portal_trigger).
    Returns the entity list with in-memory copies of the changed entities (the project is not changed)."""
    import json, struct as _st
    taken, out = set(), []
    for p in gameindex.load_placements(slot):                       # every portal number the game map uses, in all its files (day, night, Shipwreck Tale ...)
        try:
            n, _ = _portal_number(source_struct({'map': slot, 'file': p['file'], 'index': p['index']}))
        except Exception:
            n = None
        if n is not None:
            taken.add(int(n))
    for e in ents:
        pr = e.get('props') or {}
        new = not pr.get('_source') or is_copy(e)
        if not new or not e.get('cls'):
            out.append(e); continue
        try:
            s = source_struct(pr['_source'], proj.get('name')) if pr.get('_source') else template_struct(e['cls'])
        except Exception:
            out.append(e); continue
        n0, f = _portal_number(s)
        if n0 is None:
            out.append(e); continue
        ed = next((x for x in pr.get('blobEdits') or [] if x.get('sec') == 'PortalTrigger' and x.get('part') == 'Static' and int(x['off']) == f['off']), None)
        n = int(ed['value']) if ed else int(n0)
        e = json.loads(json.dumps(e)); pr = e.setdefault('props', {})
        if n in taken:
            k = 1
            while k in taken:
                k += 1
            pr['blobEdits'] = [x for x in pr.get('blobEdits') or [] if x is not ed and not (x.get('sec') == 'PortalTrigger' and x.get('part') == 'Static' and int(x['off']) == f['off'])] + [
                {'sec': 'PortalTrigger', 'part': 'Static', 'off': f['off'], 'type': f['type'], 'old': _st.pack('<i', int(n0)).hex(), 'value': k}]
            log('  portal "%s": number %d is taken in this map, it gets %d (its own portal)' % (e.get('name'), n, k))
            n = k
        taken.add(n)
        if pr.get('_source') and pr.get('conds') is None:
            c0 = conds_of(proj.get('name'), e)
            if any(c0.get(k) for k in ('birth', 'erase', 'wake', 'sleep')):
                pr['conds'] = {'birth': [], 'erase': [], 'wake': [], 'sleep': []}
                log('  portal "%s": the copy does not wait for the original conditions (%s): it is always there' % (e.get('name'), ', '.join(c['n'] if c.get('n') not in (None, 'None') else c['c'] for k in c0 for c in c0[k])))
        out.append(e)
    return out


def _expand_ambush(proj, ents, log):
    """an enemy with props.ambush {r, h} (cm) falls from above when the Captain comes within r (user 2026-10-21: "it didn't drop from the ceiling"):
    written as the game's own actor spawner in falling mode (as the game drops fleas): spawn mode FallStart, h cm above the spot, once, triggered by the
    Captain / Pikmin inside r. The enemy then has its type's normal settings (no own drops / territory). GAME-untested for big enemies."""
    out = []
    for e in ents:
        am = (e.get('props') or {}).get('ambush')
        if not am or e.get('category') != 'Enemy':
            out.append(e); continue
        try:
            s = template_struct(SPAWNER)
            r, hgt, vel = float(am.get('r') or 600), float(am.get('h') or 600), float(am.get('v') or 0)
            _patch_blob(s, 'AI', 'Static', 'ActorSpawner', {
                'Triggered by the Captain': 1, 'Triggered by Pikmin': 1, 'Triggered by Captain + Pikmin': 1,
                'Trigger area centre X': 0.0, 'Trigger area centre Y': 0.0, 'Trigger area centre Z': 0.0, 'Trigger half height': max(300.0, hgt),
                'Trigger radius': r, 'Trigger sphere radius': r, 'Spawn mode ("FallStart" = falls in)': 'FallStart',
                'Spawn location X': 0.0, 'Spawn location Y': 0.0, 'Spawn location Z': hgt, 'Spawn speed X': 0.0, 'Spawn speed Y': -vel, 'Spawn forever': 0,      # SpawnVel (FVector2D): start speed, downwards = faster fall (sign GAME-untested) 'Max at once': 1, 'Max total': 1,
                'Random rotation': 0, 'No drops': 0, 'Spawned object (class)': e['cls']})
        except Exception as ex:
            log('  "%s": no falling ambush (%s), placed normally' % (e.get('name'), ex)); out.append(e); continue
        pr = e.get('props') or {}
        out.append({'id': e['id'] + '_ambush', 'kind': 'game', 'cls': SPAWNER, 'name': 'falls in: ' + (e.get('name') or ''), 'category': 'Gimmick',
                    'pos': list(e['pos']), 'yaw': e.get('yaw', 0), 'scale': [1, 1, 1],
                    'props': {'num': 1, 'radius': 300.0, '_template': s, 'activity': pr.get('activity'), 'rebirth': pr.get('rebirth'), 'birthCond': pr.get('birthCond', [])}})
        log('  "%s" falls from %.1f m when the Captain comes within %.1f m (actor spawner, FallStart)' % (e.get('name'), hgt / 100, r / 100))
        if am.get('crush'):                                              # crushes the Pikmin it lands on: an invisible icicle falls with it (crush.py)
            from . import crush
            try:
                out.append(crush.icicle_entity(e, r, hgt, am['crush']))
            except Exception as ex:
                log('  "%s": no crushing landing (%s)' % (e.get('name'), ex))
    return out


def _expand_buried(proj, ents, log):
    """a treasure with props.buried becomes: dig spot at its position (size / mound look / ground tag from props) + the treasure just above or below it"""
    from . import placefx
    out, gcache = [], {}
    for e in ents:
        pr = e.get('props') or {}
        if e.get('category') == 'Treasure' and pr.get('hung') in ('Branch', 'Small') and not pr.get('buried'):
            # hanging treasure, written like the original ones (26 ropes measured): a rope object above (GRopeBranch +110 cm, GRopeBranchSmall +87 cm) and the treasure at the
            # same spot below it; the treasure carries the same 'initialise location' flags as buried treasures
            rn = 'GRopeBranch' if pr['hung'] == 'Branch' else 'GRopeBranchSmall'
            rope_cls = next((c['cls'] for c in gameindex.build_catalog() if c['name'] == rn), None)
            if rope_cls is None:
                log('  hanging treasure "%s": no rope class, placed unhung' % e.get('name')); out.append(e); continue
            x, y, z = e['pos']
            up = 110.0 if pr['hung'] == 'Branch' else 87.0
            rope = {'id': e['id'] + '_rope', 'kind': 'game', 'cls': rope_cls, 'name': rn, 'category': 'Obstacle', 'pos': [x, y, z + up], 'yaw': e.get('yaw', 0), 'scale': [1, 1, 1],
                    'props': {'num': 1, 'radius': 300.0, '_flags': 0, 'activity': pr.get('activity'), 'rebirth': pr.get('rebirth')}}
            t = dict(e, props=dict(pr, _buried=True))
            out += [rope, t]
            log('  hanging treasure "%s": %s %.0f cm above it' % (e.get('name'), rn, up))
        elif pr.get('buried') and placefx.bury_info(e.get('cls'), e.get('category')):
            dsize, own_dz = placefx.bury_info(e.get('cls'), e.get('category'))
            size = pr.get('digSize') or dsize
            theme = (proj.get('cave') or {}).get('theme')
            try:
                gm = placefx.mound_like_ground(proj, size, *e['pos'], cache=gcache) if pr.get('digLook') == 'ground' else None   # like the ground under it (copy: exporter)
                cls, it, dz = placefx.make_excavation(size, mound=(gm and gm[0]) or placefx.look_material(pr.get('digLook'), size) or placefx.map_dig_material(proj, size), theme=theme)   # chosen look (dirt / sand), else like the map's own dig spots
            except Exception as ex:
                log('  buried treasure "%s": no dig spot (%s), placed unburied' % (e.get('name'), ex)); out.append(e); continue
            x, y, z = e['pos']
            under = {'S': -6.0, 'M': -5.0, 'L': -7.6, 'Under': -7.8, 'UnderS': -5.7, 'Onyon': -5.3}.get(size, -5.0)
            if proj.get('terrain') and not (proj.get('slot') or {}).get('edit'):
                # your own ground (user 2026-10-29 screenshot: a mound floating 1.1 m up - it was put on the ORIGINAL map's floor, which is not there any
                # more): the editor puts a buried thing's point on the ground under it, so that is the floor
                z = round(z + under, 1)
            else:
                try:                                      # like the game's own dig spots: a few cm under the Pikmin floor right there (median of all game
                    from . import navroute                # maps: S -6, M -5, L -7.6, Under -7.8, UnderS -5.7, Onion -5.3; user 2026-10-21 "the spot isn't placed at the same height")
                    fz = navroute.floor_z((proj.get('slot') or {}).get('map'), x, y, z + 60) if (proj.get('slot') or {}).get('map') else None
                    if fz is not None and abs(fz - z) < 150:
                        z = round(fz + under, 1)
                except Exception:
                    pass
            if pr.get('digLook') == 'none' or (size.startswith('Under') and pr.get('digHidden')):   # no texture: the copy of the class whose mound is not drawn
                hc = placefx.hidden_dig_class(size)
                _prop(it, 'SoftRefActorClass').value.asset = hc; cls = hc
            dig = {'id': e['id'] + '_dig', 'kind': 'game', 'cls': cls, 'name': 'dig spot', 'category': 'Gimmick', 'pos': [x - 1.0, y + 1.0, z], 'yaw': e.get('yaw', 0), 'scale': [1, 1, 1],
                   'props': {'num': 1, 'radius': 300.0, '_template': it, '_flags': 2, 'activity': pr.get('activity'), 'rebirth': pr.get('rebirth')}}
            if own_dz is not None and size == dsize:
                dz = own_dz                               # an Onion / cave entrance ... sits as high over its dig spot as the game's own
            if not size.startswith('Under'):
                tl = e.get('tilt') or [0.0, 0.0]
                if pr.get('digDz') is not None:
                    dz = float(pr['digDz'])               # your own height over the dig spot (Inspector)
                elif size == 'M' and abs(math.cos(math.radians(float(tl[0] or 0))) * math.cos(math.radians(float(tl[1] or 0)))) < math.sqrt(0.5):
                    dz = 8.0                              # lying on its side: Nintendo's lying Tasty Shoots on medium spots sit 6 / 10 cm over them (entities.js LYING_DZ_M)
            if size.startswith('Under'):                  # deep: all of it under the ground - the editor measured its model's top; else the game's median
                dz = min(dz, float(pr['digDz']) if pr.get('digDz') is not None else {'Under': -50.8, 'UnderS': -24.8}[size])
            t = dict(e, pos=[x, y, z + dz], props=dict(pr, _buried=True))
            out += [dig, t]
            log('  buried "%s": dig spot %s, it sits %+.0f cm over it' % (e.get('name'), size, dz))
        else:
            out.append(e)
    return out


def _apn_group(suf):
    """which explore-count file a placement file belongs to; the Dandori Battle LVS list has none (its changes count nowhere)"""
    return 'hero' if suf.startswith('Hero_') else 'lvs' if suf.startswith('LVS_') else 'main'


def _write_apn(slot: str, stage: Path, explore: dict, log, vanilla=None, explore_g=None, vanilla_g=None):
    """Update ActorPlacedNum: the explore-rate actor counts must match the placed actors. Edit projects add the difference per count file
    (APN_<map>_P = main game, APN_<map>_P_Hero = Olimar's Shipwreck Tale), so a change in one game does not touch the other's counts."""
    d = LEGACY_MAPS() / slot / 'ActorPlacedNum'
    whole_e, whole_v = explore, vanilla
    for f in sorted(d.glob('APN_*.uasset')):
        if vanilla is not None and explore_g is not None:
            grp = 'hero' if f.stem.endswith('_Hero') else 'main'
            explore, vanilla = explore_g[grp], vanilla_g[grp]
        else:
            explore, vanilla = whole_e, whole_v
        pkg = Package.load(f).parse_exports()
        info = pkg.exports[0]['body'].props[0].value        # ActorPlacedNumInfo struct
        mp = next(p for p in info.props if p.name == 'ExploreRateActorNum')
        raw = bytes(mp.value.data)
        import struct
        removed, num = struct.unpack_from('<II', raw, 0)
        ents = []
        for k in range(num):
            idx, number, val = struct.unpack_from('<IIi', raw, 8 + k * 12)
            ents.append((idx, number, pkg.names[idx]))
        out = struct.pack('<II', removed, num)
        get = lambda dct, nm: dct.get(nm, dct.get('EExploreRateTargetType::' + nm.split('::')[-1], 0))
        for k, (idx, number, nm) in enumerate(ents):
            if vanilla is not None:
                old = struct.unpack_from('<i', raw, 16 + k * 12)[0]
                out += struct.pack('<IIi', idx, number, max(0, old + get(explore, nm) - get(vanilla, nm)))
            else:
                out += struct.pack('<IIi', idx, number, get(explore, nm))
        if out == raw:
            log('  %s: unchanged' % f.name.replace('.uasset', ''))
            continue
        mp.value.data = out
        dst = stage / f.relative_to(config.LEGACY)
        dst.parent.mkdir(parents=True, exist_ok=True)
        pkg.save(dst)
        log('  %s: explore-rate counts %s' % (f.name.replace('.uasset', ''), {n: explore.get(n, 0) for _, _, n in ents if explore.get(n, 0)}))


def conds_of(project, entity):
    """the conditions an entity starts with, in the editor's format {birth: [{c, i, n, col}], erase, wake, sleep}"""
    pr = entity.get('props') or {}
    if pr.get('conds') is not None:
        return pr['conds']
    if not pr.get('_source'):
        return {'birth': [], 'erase': [], 'wake': [], 'sleep': []}
    s = source_struct(pr['_source'], project)
    out = {}
    for kind, (holder, fld) in {'birth': ('RebirthInfo', 'BirthCond'), 'erase': ('RebirthInfo', 'EraseCond'), 'wake': ('GenerateInfo', 'WakeCond'), 'sleep': ('GenerateInfo', 'SleepCond')}.items():
        lst = []
        try:
            items = _prop(_prop(s, holder).value, fld).value.items
        except (KeyError, AttributeError):
            items = []
        for it in items:
            d = {str(q.name): getattr(q.value, 'text', q.value) for q in it.props}
            lst.append({'c': str(d.get('Condition', '')).split('::')[-1], 'i': int(d.get('CondInt') or 0), 'n': str(d.get('CondName') or 'None'),
                        'col': str(d.get('CondPikminColor', 'EPikminColor::Undef')).split('::')[-1]})
        out[kind] = lst
    return out
