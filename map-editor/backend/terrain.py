"""Terrain heightfield operations (numpy). A terrain is an N x N float32 grid of heights in Unreal units (cm); cell size in cm.
Row index = Y, column index = X; world position of cell (i, j) = (origin_x + j*cell, origin_y + i*cell)."""
import io, struct, math
import numpy as np
from scipy import ndimage


def flat(n: int, height: float = 0.0):
    return np.full((n, n), height, np.float32)


# ---------------------------------------------------------------- noise / procedural
def _grad_noise(shape, scale, rng):
    """Smooth value noise by bicubic upsampling of a random lattice."""
    n = shape[0]
    k = max(2, int(n / max(scale, 1)))
    lat = rng.random((k + 3, k + 3)).astype(np.float32)
    z = ndimage.zoom(lat, n / k, order=3)[:n, :n]
    return z


def fbm(n: int, seed: int = 1, base_scale: float = 128.0, octaves: int = 5, persistence: float = 0.5, lacunarity: float = 2.0):
    rng = np.random.default_rng(seed)
    out = np.zeros((n, n), np.float32)
    amp, tot, sc = 1.0, 0.0, base_scale
    for _ in range(octaves):
        z = _grad_noise((n, n), sc, rng)
        out += amp * (z - z.mean())
        tot += amp
        amp *= persistence
        sc /= lacunarity
    out /= tot
    out -= out.min()
    m = out.max()
    return out / m if m > 0 else out


def generate(n, kind='hills', seed=1, amplitude=800.0, base_scale=160.0, octaves=5, ridged=False, plateau=0.0):
    f = fbm(n, seed, base_scale, octaves)
    if ridged:
        f = 1.0 - np.abs(2 * f - 1)
    if plateau > 0:
        t = np.clip((f - plateau) / (1 - plateau + 1e-6), 0, 1)
        f = np.where(f > plateau, plateau + (1 - plateau) * np.sqrt(t), f)
    return (f * amplitude).astype(np.float32)


# ---------------------------------------------------------------- erosion
def thermal_erosion(h, cell, iterations=30, talus_deg=40.0, strength=0.5):
    h = h.astype(np.float32).copy()
    talus = math.tan(math.radians(talus_deg)) * cell
    for _ in range(iterations):
        for dy, dx in ((0, 1), (1, 0), (1, 1), (1, -1)):
            d = h - np.roll(np.roll(h, -dy, 0), -dx, 1)
            move = np.where(np.abs(d) > talus, (np.abs(d) - talus) * 0.5 * strength, 0.0) * np.sign(d)
            h -= move
            h += np.roll(np.roll(move, dy, 0), dx, 1)
    return h


def hydraulic_erosion(h, iterations=40000, seed=1, inertia=0.05, capacity=4.0, deposit=0.3, erode=0.3, evaporate=0.01,
                      gravity=4.0, max_steps=30, radius=2):
    """Particle-based hydraulic erosion (Sebastian Lague style) on the heightfield. Heights in cm are normalised internally."""
    h = h.astype(np.float64).copy()
    n = h.shape[0]
    scale = max(1.0, float(np.ptp(h)))
    g = h / scale
    rng = np.random.default_rng(seed)
    for _ in range(iterations):
        px, py = rng.random() * (n - 3) + 1, rng.random() * (n - 3) + 1
        dx = dy = 0.0
        speed, water, sed = 1.0, 1.0, 0.0
        for _s in range(max_steps):
            ix, iy = int(px), int(py)
            fx, fy = px - ix, py - iy
            h00, h10, h01, h11 = g[iy, ix], g[iy, ix + 1], g[iy + 1, ix], g[iy + 1, ix + 1]
            gx = (h10 - h00) * (1 - fy) + (h11 - h01) * fy
            gy = (h01 - h00) * (1 - fx) + (h11 - h10) * fx
            dx = dx * inertia - gx * (1 - inertia)
            dy = dy * inertia - gy * (1 - inertia)
            ln = math.hypot(dx, dy)
            if ln < 1e-9:
                break
            dx, dy = dx / ln, dy / ln
            nx, ny = px + dx, py + dy
            if nx < 1 or nx >= n - 2 or ny < 1 or ny >= n - 2:
                break
            hnew = (g[int(ny), int(nx)] * (1 - (nx - int(nx))) + g[int(ny), int(nx) + 1] * (nx - int(nx)))
            hold = h00 * (1 - fx) * (1 - fy) + h10 * fx * (1 - fy) + h01 * (1 - fx) * fy + h11 * fx * fy
            dh = hnew - hold
            cap = max(-dh, 0.01) * speed * water * capacity
            if sed > cap or dh > 0:
                amt = min(dh, sed) if dh > 0 else (sed - cap) * deposit
                sed -= amt
                g[iy, ix] += amt * (1 - fx) * (1 - fy)
                g[iy, ix + 1] += amt * fx * (1 - fy)
                g[iy + 1, ix] += amt * (1 - fx) * fy
                g[iy + 1, ix + 1] += amt * fx * fy
            else:
                amt = min((cap - sed) * erode, -dh)
                sed += amt
                g[iy, ix] -= amt * (1 - fx) * (1 - fy)
                g[iy, ix + 1] -= amt * fx * (1 - fy)
                g[iy + 1, ix] -= amt * (1 - fx) * fy
                g[iy + 1, ix + 1] -= amt * fx * fy
            speed = math.sqrt(max(speed * speed + dh * gravity, 0.0))
            water *= (1 - evaporate)
            px, py = nx, ny
    return (g * scale).astype(np.float32)


def carve_river(h, cell, points_xy, width=400.0, depth=120.0, origin=(0.0, 0.0), bank=2.0):
    """Lower the terrain along a polyline (world cm coordinates), smooth banks. Returns (heights, water_mask)."""
    n = h.shape[0]
    mask = np.zeros((n, n), np.float32)
    pts = [((x - origin[0]) / cell, (y - origin[1]) / cell) for x, y in points_xy]
    for (x0, y0), (x1, y1) in zip(pts[:-1], pts[1:]):
        L = max(1, int(math.hypot(x1 - x0, y1 - y0) * 2))
        for t in np.linspace(0, 1, L):
            x, y = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
            if 0 <= int(y) < n and 0 <= int(x) < n:
                mask[int(y), int(x)] = 1.0
    dist = ndimage.distance_transform_edt(mask == 0) * cell
    half = width / 2
    prof = np.clip(1.0 - np.clip((dist - half) / (half * bank + 1e-6), 0, 1), 0, 1)
    prof = prof * prof * (3 - 2 * prof)
    inner = (dist <= half).astype(np.float32)
    out = h - depth * prof
    return out.astype(np.float32), inner > 0


def smooth(h, sigma=1.5):
    return ndimage.gaussian_filter(h, sigma).astype(np.float32)


def terrace(h, step=120.0, sharpness=0.7):
    q = np.round(h / step) * step
    return (h * (1 - sharpness) + q * sharpness).astype(np.float32)


# ---------------------------------------------------------------- import / export
def import_heightmap_png(data: bytes, min_h: float, max_h: float, n_out=None):
    from PIL import Image
    im = Image.open(io.BytesIO(data))
    if im.mode in ('RGB', 'RGBA', 'P'):
        im = im.convert('L')
    arr = np.asarray(im).astype(np.float32)
    if im.mode in ('F', 'I') or arr.dtype.kind == 'f':        # GeoTIFF / float elevation rasters: real values, nodata (-9999, huge negatives, NaN) filled
        bad = ~np.isfinite(arr) | (arr < -1e6) | (arr == -9999)
        if bad.all():
            raise ValueError('the elevation raster has no valid cells')
        lo_v, hi_v = float(arr[~bad].min()), float(arr[~bad].max())
        arr = np.where(bad, lo_v, arr)
        h = min_h + (arr - lo_v) / max(hi_v - lo_v, 1e-6) * (max_h - min_h)
    else:
        mx = 65535.0 if arr.max() > 255 else 255.0
        h = min_h + (arr / mx) * (max_h - min_h)
    if n_out and h.shape != (n_out, n_out):
        h = ndimage.zoom(h, (n_out / h.shape[0], n_out / h.shape[1]), order=1).astype(np.float32)
    return h.astype(np.float32)


def import_heightmap_raw(data: bytes, n: int, bits=16, min_h=0.0, max_h=1000.0, little=True):
    dt = np.dtype('<u2' if little else '>u2') if bits == 16 else np.uint8
    arr = np.frombuffer(data, dt)[:n * n].reshape(n, n).astype(np.float32)
    mx = 65535.0 if bits == 16 else 255.0
    return (min_h + arr / mx * (max_h - min_h)).astype(np.float32)


def export_heightmap_png16(h, path):
    from PIL import Image
    lo, hi = float(h.min()), float(h.max())
    sc = (h - lo) / (hi - lo + 1e-9)
    Image.fromarray((sc * 65535).astype(np.uint16)).save(path)
    return lo, hi


def rasterize_mesh_to_heightfield(verts, faces, n, cell, origin=(0.0, 0.0), mode='max'):
    """Top-down rasterisation of a triangle mesh into a heightfield (max or min height per cell). verts in cm, Z up."""
    h = np.full((n, n), -np.inf if mode == 'max' else np.inf, np.float64)
    V = np.asarray(verts, np.float64)
    F = np.asarray(faces, np.int64)
    x = (V[:, 0] - origin[0]) / cell
    y = (V[:, 1] - origin[1]) / cell
    z = V[:, 2]
    for a, b, c in F:
        xs, ys = (x[a], x[b], x[c]), (y[a], y[b], y[c])
        x0, x1 = max(int(math.floor(min(xs))), 0), min(int(math.ceil(max(xs))), n - 1)
        y0, y1 = max(int(math.floor(min(ys))), 0), min(int(math.ceil(max(ys))), n - 1)
        if x1 < x0 or y1 < y0:
            continue
        det = (ys[1] - ys[2]) * (xs[0] - xs[2]) + (xs[2] - xs[1]) * (ys[0] - ys[2])
        if abs(det) < 1e-12:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1), np.arange(y0, y1 + 1))
        l0 = ((ys[1] - ys[2]) * (gx - xs[2]) + (xs[2] - xs[1]) * (gy - ys[2])) / det
        l1 = ((ys[2] - ys[0]) * (gx - xs[2]) + (xs[0] - xs[2]) * (gy - ys[2])) / det
        l2 = 1 - l0 - l1
        inside = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
        if not inside.any():
            continue
        zz = l0 * z[a] + l1 * z[b] + l2 * z[c]
        sub = h[y0:y1 + 1, x0:x1 + 1]
        sub[inside] = np.maximum(sub[inside], zz[inside]) if mode == 'max' else np.minimum(sub[inside], zz[inside])
    empty = ~np.isfinite(h)
    if empty.all():
        return np.zeros((n, n), np.float32)
    fill = h[~empty].min() if mode == 'max' else h[~empty].max()
    h[empty] = fill
    return h.astype(np.float32)


# ---------------------------------------------------------------- derived data
def normals(h, cell):
    gy, gx = np.gradient(h.astype(np.float64), cell)
    nz = 1.0 / np.sqrt(gx * gx + gy * gy + 1.0)
    return np.stack([-gx * nz, -gy * nz, nz], -1).astype(np.float32)


def slope_deg(h, cell):
    gy, gx = np.gradient(h.astype(np.float64), cell)
    return np.degrees(np.arctan(np.hypot(gx, gy))).astype(np.float32)


def serialize(h) -> bytes:
    return struct.pack('<I', h.shape[0]) + h.astype('<f4').tobytes()


def deserialize(b: bytes):
    n = struct.unpack_from('<I', b, 0)[0]
    return np.frombuffer(b, '<f4', offset=4, count=n * n).reshape(n, n).astype(np.float32)
