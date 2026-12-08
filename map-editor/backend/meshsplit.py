"""Split an own model into its separate pieces (S101, 2026-10-24: a generated map's models were merged into one piece -> "split option"). sandspire-bay's castle is 9 merged models holding 500 pieces; splitting one gives every tower / wall part /
ramp / parapet its own object that can be moved, turned, copied or deleted on its own.

A piece = the triangles that touch each other (corners closer than 1 cm count as the same point: flat-shaded models repeat their corners).
Each piece gets its own model file (assets/<model>__p<k>.mesh) whose origin is the piece's bottom centre, so it turns around itself; its
object takes the original's turn, tilt and scale and the position where that origin lands in the world - nothing moves when you split.
The build joins pieces of the same model + material again (geometry.py), so a split castle builds like the unsplit one."""
import struct
import numpy as np
from . import project as P, geometry as G, meshio


def pieces_of(mesh, weld=1.0):
    """[faces index array per piece], biggest first"""
    q = np.round(mesh.verts / weld).astype(np.int64)
    _, inv = np.unique(q, axis=0, return_inverse=True)
    inv = inv.ravel()
    f = inv[mesh.faces]
    n = int(inv.max()) + 1 if len(inv) else 0
    parent = np.arange(n)

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    for a, b, c in f:                                   # union-find over the welded corners of every triangle
        ra, rb, rc = find(a), find(b), find(c)
        parent[rb] = ra
        parent[find(rc)] = ra
    roots = np.array([find(a) for a in f[:, 0]]) if len(f) else np.zeros(0, int)
    groups = {}
    for k, r in enumerate(roots):
        groups.setdefault(int(r), []).append(k)
    return sorted((np.array(g) for g in groups.values()), key=len, reverse=True)


def _write(project, mid, m):
    uv = m.uvs if m.uvs is not None else np.zeros((len(m.verts), 2), np.float32)
    nr = m.normals if m.normals is not None else np.zeros_like(m.verts)
    P.write_file(project, 'assets/%s.mesh' % mid, struct.pack('<II', len(m.verts), len(m.faces)) + m.verts.astype('<f4').tobytes() +
                 nr.astype('<f4').tobytes() + uv.astype('<f4').tobytes() + m.faces.astype('<u4').tobytes())


def split(project, ent, min_pieces=2):
    """split the model of entity ent (dict from the editor) into pieces; writes one model file per piece and returns
    {pieces: [{meshId, name, pos, tris}], meshes: [registry entries for project.meshes], count} or {error}"""
    if ent.get('kind') != 'mesh' or not ent.get('meshId'):
        return {'error': 'only your own models can be split'}
    try:
        m = G.load_asset_mesh(project, ent['meshId'])
    except Exception as ex:
        return {'error': 'model file not found: %s' % ex}
    groups = pieces_of(m)
    if len(groups) < min_pieces:
        return {'error': 'this model is already one piece (nothing touches loosely)', 'count': len(groups)}
    sc = np.array(ent.get('scale') or [1, 1, 1], np.float32)
    R = G.rot_matrix(float((ent.get('tilt') or [0, 0])[0]), float(ent.get('yaw') or 0.0), float((ent.get('tilt') or [0, 0])[1]))
    base = str(ent['meshId']).split('__p')[0]
    stamp = P.new_id()[:4]                                # a second split of a piece of a piece gets new names
    out, reg = [], []
    for k, fi in enumerate(groups):
        faces = m.faces[fi]
        used, remap = np.unique(faces, return_inverse=True)
        v = m.verts[used]
        lo, hi = v.min(0), v.max(0)
        origin = np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]], np.float32)
        piece = meshio.Mesh(v - origin, remap.reshape(-1, 3), None if m.normals is None else m.normals[used], None if m.uvs is None else m.uvs[used])
        mid = '%s__p%s_%d' % (base, stamp, k + 1)
        _write(project, mid, piece)
        world = (origin * sc) @ R.T + np.array(ent['pos'], np.float32)
        name = '%s %d' % (ent.get('name') or base, k + 1)
        out.append({'meshId': mid, 'name': name, 'pos': [round(float(x), 2) for x in world], 'tris': int(len(faces)),
                    'size': [round(float(x) / 100, 2) for x in (hi - lo)]})
        reg.append({'id': mid, 'name': name, 'verts': int(len(v)), 'tris': int(len(faces)), 'index16': bool(len(v) <= 65535), 'piece': True, 'splitFrom': base})
    return {'pieces': out, 'meshes': reg, 'count': len(out)}


def join(project, ents, name=None):
    """S104: several models (own models / pieces) baked into ONE model file whose origin is the bottom centre of all of them; returns
    {meshId, name, pos, tris, meshes: [registry entry]} - the editor replaces the objects by one with turn 0 and scale 1"""
    parts = []
    for e in ents:
        if e.get('kind') != 'mesh' or not e.get('meshId'):
            continue
        try:
            parts.append(G.bake_entity_mesh(G.load_asset_mesh(project, e['meshId']), e))
        except Exception as ex:
            return {'error': 'model file of "%s" not found: %s' % (e.get('name'), ex)}
    if len(parts) < 2:
        return {'error': 'select two or more of your own models to join'}
    m = G.join_meshes(parts)
    lo, hi = m.verts.min(0), m.verts.max(0)
    origin = np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]], np.float32)
    m.verts = m.verts - origin
    mid = 'joined_%s' % P.new_id()[:8]
    _write(project, mid, m)
    nm = name or ('Joined model (%d parts)' % len(parts))
    return {'meshId': mid, 'name': nm, 'pos': [round(float(x), 2) for x in origin], 'tris': int(len(m.faces)),
            'meshes': [{'id': mid, 'name': nm, 'verts': int(len(m.verts)), 'tris': int(len(m.faces)), 'index16': bool(len(m.verts) <= 65535)}]}
