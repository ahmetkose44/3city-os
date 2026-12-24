"""Realistic 3D package for one Nassau place: measured roofs and trees from USGS lidar.

    pip install numpy scipy shapely pyproj laspy lazrs pillow
    python scripts/nassau/build_3d.py Syosset --cache /tmp/lidar

Sources: USGS 3DEP lidar "NY_LongIsland_Z18_2014" (public domain, s3://usgs-lidar-public), footprints from
buildings.compact.json.gz (Overture/OSM), ground from AWS Terrain Tiles (the same tiles the map uses, so nothing floats).
Output: data/cities/nassau-ny/geo/3d/<z>_<x>_<y>.json.gz (web-mercator tiles, zoom 14) and index.json.

Tile format: x and y are 0..65535 inside the tile (y grows south), z is centimetres above sea level.
  b: [class code, ground, height, measured 0/1, roof kind, [part, ...]]; a part is a list of flat roof faces [x,y,z,x,y,z,...].
     Walls are not stored: they hang from every roof edge that belongs to one face only.
  t: flat list of trees x,y,ground,height,crown radius
  g: ground elevation, 65 x 65 grid over the tile, row by row from the north-west corner, each value minus the one before
What is measured: heights, roof form, trees (2014). What is not: wall materials, windows, tree species.
"""
import argparse
import concurrent.futures as cf
from concurrent.futures import ProcessPoolExecutor
import gzip
import io
import json
import math
import os
import urllib.request
from collections import Counter, defaultdict

import numpy as np
import shapely
from pyproj import Transformer
from scipy import ndimage
from scipy.spatial import cKDTree
from shapely.geometry import Polygon, box, shape

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
GEO = os.path.join(ROOT, "data", "cities", "nassau-ny", "geo")
EPT = "https://s3-us-west-2.amazonaws.com/usgs-lidar-public/USGS_LPC_NY_LongIsland_Z18_2014_LAS_2015"
DEM = "https://elevation-tiles-prod.s3.amazonaws.com/terrarium/{z}/{x}/{y}.png"
Z = 14
E0, N0 = 620000.0, 4510000.0                       # local origin (UTM 18N), keeps float32 exact to a centimetre
TO_UTM = Transformer.from_crs(4326, 32618, always_xy=True)
TO_LL = Transformer.from_crs(32618, 4326, always_xy=True)
MERC = Transformer.from_crs(3857, 32618, always_xy=True)
FLAT, GABLE, HIP = 0, 1, 2
CLASS = {0: None, 1: "apartments", 2: "school", 3: "mosque", 4: "industrial", 5: "hospital", 6: "commercial", 7: "house", 8: "shelter", 9: "public"}


def get(url):
    err = None
    for _ in range(4):
        try:
            return urllib.request.urlopen(url, timeout=60).read()
        except Exception as e:  # network hiccup: try again
            err = e
    raise err


def utm(lon, lat):
    x, y = TO_UTM.transform(lon, lat)
    return np.asarray(x) - E0, np.asarray(y) - N0


# ---- lidar -----------------------------------------------------------------
def lidar(area3857, cache, name):
    """All points inside the area: xyz (local UTM metres) and ASPRS class."""
    path = os.path.join(cache, f"{name}.npz")
    if os.path.exists(path):
        d = np.load(path)
        return d["p"], d["c"]
    import laspy
    b = json.loads(get(EPT + "/ept.json"))["bounds"]
    size = b[3] - b[0]

    def cell(k):
        d, x, y, _ = map(int, k.split("-"))
        s = size / 2 ** d
        return box(b[0] + x * s, b[1] + y * s, b[0] + (x + 1) * s, b[1] + (y + 1) * s)
    nodes, todo = [], ["0-0-0-0"]
    while todo:
        for k, n in json.loads(get(f"{EPT}/ept-hierarchy/{todo.pop()}.json")).items():
            if n and cell(k).intersects(area3857):
                (todo if n == -1 else nodes).append(k)
    shapely.prepare(area3857)

    def one(k):
        f = laspy.read(io.BytesIO(get(f"{EPT}/ept-data/{k}.laz")))
        x, y = np.asarray(f.x), np.asarray(f.y)
        m = shapely.contains_xy(area3857, x, y)
        e, n = MERC.transform(x[m], y[m])
        return np.c_[e - E0, n - N0, np.asarray(f.z)[m]].astype("f4"), np.asarray(f.classification)[m].astype("u1")
    print(f"lidar: {len(nodes)} blocks")
    with cf.ThreadPoolExecutor(10) as ex:
        parts = list(ex.map(one, nodes))
    p, c = np.concatenate([a for a, _ in parts]), np.concatenate([a for _, a in parts])
    os.makedirs(cache, exist_ok=True)
    np.savez(path, p=p, c=c)
    return p, c


class Dem:
    """Terrarium elevation at zoom 14, bilinear: identical to what the browser's terrain shows."""
    def __init__(self):
        self.t = {}

    def tile(self, x, y):
        if (x, y) not in self.t:
            from PIL import Image
            a = np.asarray(Image.open(io.BytesIO(get(DEM.format(z=Z, x=x, y=y)))).convert("RGB")).astype("f8")
            self.t[x, y] = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
        return self.t[x, y]

    def at(self, wx, wy):
        """wx, wy: web-mercator position in zoom-14 tile units"""
        px, py = wx * 256 - 0.5, wy * 256 - 0.5
        ix, iy = math.floor(px), math.floor(py)
        fx, fy = px - ix, py - iy
        v = [[self.tile((ix + i) // 256, (iy + j) // 256)[(iy + j) % 256, (ix + i) % 256] for i in (0, 1)] for j in (0, 1)]
        return (v[0][0] * (1 - fx) + v[0][1] * fx) * (1 - fy) + (v[1][0] * (1 - fx) + v[1][1] * fx) * fy


# ---- roofs -----------------------------------------------------------------
def axes(poly):
    """Main direction of the outline: length-weighted edge angle, modulo 90 degrees."""
    c = np.asarray(poly.exterior.coords)
    d = np.diff(c, axis=0)
    ln = np.hypot(*d.T)
    a = np.arctan2(d[:, 1], d[:, 0]) * 4
    return math.atan2((ln * np.sin(a)).sum(), (ln * np.cos(a)).sum()) / 4


def rects(poly, limit=6):
    """Cover a right-angled outline (already turned onto the axes) with overlapping maximal rectangles, so that a wing's
    roof runs into the main roof the way it is built. None when the outline isn't right-angled."""
    c = np.asarray(poly.exterior.coords)

    def lines(v):
        out = []
        for a in np.sort(v):
            if not out or a - out[-1][-1] > 0.8:
                out.append([a])
            else:
                out[-1].append(a)
        return [float(np.mean(g)) for g in out]
    xs, ys = lines(c[:, 0]), lines(c[:, 1])
    if not (2 <= len(xs) <= 14 and 2 <= len(ys) <= 14):
        return None
    cells = np.array([[poly.intersection(box(xs[i], ys[j], xs[i + 1], ys[j + 1])).area > 0.5 * (xs[i + 1] - xs[i]) * (ys[j + 1] - ys[j])
                       for j in range(len(ys) - 1)] for i in range(len(xs) - 1)])
    w, h = np.diff(xs), np.diff(ys)
    areas = w[:, None] * h[None, :]
    if abs(poly.symmetric_difference(shapely.union_all([box(xs[i], ys[j], xs[i + 1], ys[j + 1]) for i, j in zip(*np.nonzero(cells))])).area) > 0.14 * poly.area:
        return None
    cand = [(i, j, k, m) for i in range(len(w)) for k in range(i + 1, len(w) + 1) for j in range(len(h)) for m in range(j + 1, len(h) + 1)
            if cells[i:k, j:m].all()]
    left, out = cells.copy(), []
    while left.any() and len(out) < limit:
        best = max(cand, key=lambda r: (areas[r[0]:r[2], r[1]:r[3]] * left[r[0]:r[2], r[1]:r[3]]).sum() + 0.05 * areas[r[0]:r[2], r[1]:r[3]].sum())
        gain = (areas[best[0]:best[2], best[1]:best[3]] * left[best[0]:best[2], best[1]:best[3]]).sum()
        if gain < 4:
            break
        out.append((xs[best[0]], ys[best[1]], xs[best[2]], ys[best[3]], left[best[0]:best[2], best[1]:best[3]].copy(), best))
        left[best[0]:best[2], best[1]:best[3]] = False
    return [(r[:4], box(*r[:4]) if i == 0 else box(*r[:4]).difference(shapely.union_all([box(*q[:4]) for q in out[:i]]))) for i, r in enumerate(out)]


def robust(phi, z):
    """z = eave + rise * phi, ignoring outliers such as overhanging branches. Returns eave, rise, mean capped error."""
    w = np.ones_like(z)
    e, r = float(np.median(z)), 0.0
    for _ in range(6):
        sw, sp, sz = w.sum(), w @ phi, w @ z
        d = sw * (w @ (phi * phi)) - sp * sp
        if d < 1e-6 * sw * sw:
            break
        r = (sw * (w @ (phi * z)) - sp * sz) / d
        e = (sz - r * sp) / sw
        w = 1 / (1 + ((z - e - r * phi) / 0.25) ** 2)
    return float(e), float(r), float(np.minimum(np.abs(z - e - r * phi), CAP).mean())


CAP = 0.8


def fit(rect, pts, widest=14, slope=0.15):
    """Best single roof for a rectangle: (kind, ridge along x?, eave, rise, error, ridge offset). pts: x, y, height above ground.
    The ridge offset (-1..1, share of the half width) covers roofs with one long and one short slope."""
    x0, y0, x1, y1 = rect
    cx, cy, a, b = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
    u, v, z = pts[:, 0] - cx, pts[:, 1] - cy, pts[:, 2]
    med = float(np.median(z))
    best = (FLAT, True, med, 0.0, float(np.minimum(np.abs(z - med), CAP).mean()), 0.0)
    if min(a, b) < 1.2 or min(a, b) > widest:
        return best
    limit = best[4] * 0.93
    for ax, t, run in ((True, v, b), (False, u, a)):
        for off in (0.0, -0.3, 0.3):
            c = off * run
            e, r, err = robust(np.clip(np.where(t > c, (run - t) / (run - c), (run + t) / (run + c)), 0, 1), z)
            if slope < r / run < 1.4 and e > 1.8 and err < min(best[4], limit) - (0.02 if off else 0):
                best = (GABLE, ax, e, r, err, off)
    short, along = min(a, b), a >= b
    au, av = np.abs(u), np.abs(v)
    e, r, err = robust(np.clip(np.minimum(1 - (av if along else au) / short, ((a - au) if along else (b - av)) / short), 0, 1), z)
    if slope < r / short < 1.4 and e > 1.8 and err < min(best[4], limit) - 0.02:
        best = (HIP, along, e, r, err, 0.0)
    return best


def pieces(rect, pts, depth=2):
    """Split-level houses and wings that the outline doesn't show: cut the rectangle where two roofs fit clearly better."""
    whole = fit(rect, pts)
    x0, y0, x1, y1 = rect
    if depth == 0 or len(pts) < 40 or whole[4] < 0.2:
        return [(rect, whole)]
    best, cut = whole[4] * 0.8 - 0.03, None
    for i in (0, 1):
        lo, hi = rect[i], rect[i + 2]
        if hi - lo < 7:
            continue
        for t in np.linspace(lo + 3, hi - 3, max(2, min(7, int((hi - lo - 6) / 1.2) + 1))):
            m = pts[:, i] < t
            if min(m.sum(), (~m).sum()) < 15:
                continue
            ra = (x0, y0, t, y1) if i == 0 else (x0, y0, x1, t)
            rb = (t, y0, x1, y1) if i == 0 else (x0, t, x1, y1)
            err = (fit(ra, pts[m])[4] * m.sum() + fit(rb, pts[~m])[4] * (~m).sum()) / len(m)
            if err < best:
                best, cut = err, (ra, m, rb)
    if cut is None:
        return [(rect, whole)]
    ra, m, rb = cut
    return pieces(ra, pts[m], depth - 1) + pieces(rb, pts[~m], depth - 1)


def faces(rect, model, clip=None):
    """Roof faces of a fitted rectangle as lists of (x, y, height above ground)."""
    x0, y0, x1, y1 = rect
    kind, ax, e, r, _, off = model
    cx, cy, a, b = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
    gx, gy = cx + off * a, cy + off * b                 # ridge position of a gable
    if kind == FLAT:
        fs = [[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]]
    elif kind == GABLE:
        fs = [[(x0, y0), (x1, y0), (x1, gy), (x0, gy)], [(x0, gy), (x1, gy), (x1, y1), (x0, y1)]] if ax else \
             [[(x0, y0), (gx, y0), (gx, y1), (x0, y1)], [(gx, y0), (x1, y0), (x1, y1), (gx, y1)]]
    elif ax:
        p, q = (x0 + b, cy), (x1 - b, cy)
        fs = [[(x0, y0), (x1, y0), q, p], [(x1, y0), (x1, y1), q], [(x1, y1), (x0, y1), p, q], [(x0, y1), (x0, y0), p]]
    else:
        p, q = (cx, y0 + a), (cx, y1 - a)
        fs = [[(x0, y0), (x1, y0), p], [(x1, y0), (x1, y1), q, p], [(x1, y1), (x0, y1), q], [(x0, y1), (x0, y0), p, q]]

    def h(x, y):
        if kind == FLAT:
            return e
        if kind == GABLE:
            t, c, lo, hi = (y, gy, y0, y1) if ax else (x, gx, x0, x1)
            phi = (hi - t) / (hi - c) if t > c else (t - lo) / (c - lo)
        else:
            phi = min(1 - abs(y - cy) / b, (a - abs(x - cx)) / b) if ax else min(1 - abs(x - cx) / a, (b - abs(y - cy)) / a)
        return e + r * max(0.0, min(1.0, phi))
    out = []
    for f in fs:
        rings = [f]
        if clip is not None:
            g = Polygon(f).buffer(0).intersection(clip)
            rings = []
            for q in polys(g):
                if q.area > 0.3:         # an outline with courtyards is cut into triangles: a face has no holes
                    rings += [list(t.exterior.coords)[:-1] for t in (shapely.constrained_delaunay_triangles(q).geoms if q.interiors else [q])]
        for q in rings:
            keep = [p for i, p in enumerate(q) if math.dist(p, q[i - 1]) > 0.02]
            if len(keep) >= 3:
                if sum(p[0] * n[1] - n[0] * p[1] for p, n in zip(keep, keep[1:] + keep[:1])) < 0:
                    keep.reverse()
                out.append([(x, y, h(x, y)) for x, y in keep])
    return out


def levels(poly, pts):
    """Large building: (parts, courtyards). Reads wings of different height, courtyards and pitched halls from the lidar on a
    1 m grid; the outline alone shows none of them."""
    x0, y0, x1, y1 = poly.bounds
    n = (int(x1 - x0) + 1, int(y1 - y0) + 1)
    if n[0] * n[1] > 4e6:
        return None
    ix, iy = (pts[:, 0] - x0).astype(int), (pts[:, 1] - y0).astype(int)
    top, low = np.full(n, -1e3), np.full(n, 1e3)
    np.maximum.at(top, (ix, iy), pts[:, 2])
    np.minimum.at(low, (ix, iy), pts[:, 2])
    gx, gy = np.meshgrid(np.arange(n[0]) + x0 + 0.5, np.arange(n[1]) + y0 + 0.5, indexing="ij")
    inside = shapely.contains_xy(poly, gx, gy)
    hit = top > -1e3
    empty = inside & ~ndimage.binary_closing(hit, np.ones((3, 3)))
    # Foliage: returns from many heights in the same square metre. Roofs return one height.
    rough = ndimage.uniform_filter((hit & (top - low > 1.5)).astype("f4"), 3) > 0.5
    lab, k = ndimage.label(ndimage.binary_opening(empty | (rough & inside), np.ones((3, 3))))
    yard = np.zeros(n, bool)
    for i in range(1, k + 1):
        c = lab == i
        if c.sum() >= 30 and empty[c].mean() > 0.2:
            yard |= c
    solid = inside & ~yard
    good = hit & ~rough & solid
    if good.sum() < 50:
        return None
    z = top[tuple(ndimage.distance_transform_edt(~good, return_distances=False, return_indices=True))]
    z = ndimage.median_filter(z, 5)
    step = ndimage.maximum_filter(z, 3) - ndimage.minimum_filter(z, 3)
    lab, k = ndimage.label(solid & (step < 0.6))
    size = np.bincount(lab.ravel(), minlength=k + 1)
    lab[size[lab] < 25] = 0
    if not lab.any():
        return None
    lab = lab[tuple(ndimage.distance_transform_edt(lab == 0, return_distances=False, return_indices=True))]
    lab[~solid] = 0

    def outline(mask, tol):
        return shapely.union_all(shapely.box(gx[mask] - 0.5, gy[mask] - 0.5, gx[mask] + 0.5, gy[mask] + 0.5)).simplify(tol)
    holes = [g for g in polys(outline(yard, 1.0)) if g.area > 25] if yard.any() else []
    body = poly.difference(shapely.union_all(holes)) if holes else poly
    keep = good[ix, iy]
    parts = []
    for i in np.unique(lab[lab > 0]):
        m = lab == i
        g = outline(m, 1.0).buffer(0.6, join_style="mitre").intersection(body)
        q = pts[keep & m[ix, iy]]
        if len(q) < 10:
            continue
        mo = (FLAT, True, float(np.median(q[:, 2])), 0.0, 0.0, 0.0)
        for piece in polys(g):
            if piece.area < 12:
                continue
            if q[:, 2].std() > 0.45 and piece.area > 0.8 * box(*piece.bounds).area:
                pitched = fit(piece.bounds, q, 32, 0.04)
                mo = pitched if pitched[0] != FLAT else mo
            parts.append(faces(piece.bounds, mo, piece))
    return (parts, holes) if parts else None


def polys(g):
    return [p for p in (g.geoms if hasattr(g, "geoms") else [g]) if p.geom_type == "Polygon"]


def roof(poly, pts):
    """(kind, height, parts, fit error, courtyards) for one outline in local metres; pts are heights above ground in and around it."""
    ang = axes(poly)
    ca, sa = math.cos(-ang), math.sin(-ang)
    o = np.asarray(poly.exterior.coords)[0]
    turn = lambda q: np.c_[(q[:, 0] - o[0]) * ca - (q[:, 1] - o[1]) * sa, (q[:, 0] - o[0]) * sa + (q[:, 1] - o[1]) * ca]
    P = Polygon(turn(np.asarray(poly.exterior.coords))).buffer(0)
    if P.geom_type == "MultiPolygon":
        P = max(P.geoms, key=lambda g: g.area)
    q = np.c_[turn(pts), pts[:, 2]]
    q = q[(q[:, 2] > 1.8)]
    inside = shapely.contains_xy(P.buffer(-0.25), q[:, 0], q[:, 1]) if len(q) else np.zeros(0, bool)
    q = q[inside]
    if len(q) < max(6, 0.15 * P.area):
        return None
    parts, kinds, errs = [], [], []
    big = P.area > 600
    lv = levels(P, q) if big else None
    holes = []
    if lv:
        parts, holes = lv
        kinds, errs = [(P.area, FLAT)], [(1, 0)]
    rs = None if big else rects(P)
    if rs:
        for i, (r, own) in enumerate(rs):
            m = shapely.contains_xy(own, q[:, 0], q[:, 1])
            use = q[m]
            if len(use) < 6:
                use = q[(q[:, 0] > r[0]) & (q[:, 0] < r[2]) & (q[:, 1] > r[1]) & (q[:, 1] < r[3])]
            if len(use) < 6:
                continue
            for sub, mo in pieces(r, use):
                kinds.append((own.area * (sub[2] - sub[0]) * (sub[3] - sub[1]), mo[0]))
                parts.append(faces(sub, mo))
                errs.append((len(use), mo[4]))
    if not parts:
        errs = [(1, 0)]
        # Irregular or large outline: one roof over its bounding rectangle, cut to the outline
        mo = fit(P.bounds, q)
        if mo[0] == FLAT:
            hist, edge = np.histogram(q[:, 2], bins=np.arange(1.5, q[:, 2].max() + 1, 0.5))
            k = int(hist.argmax())
            sel = (q[:, 2] > edge[k] - 0.5) & (q[:, 2] < edge[k + 1] + 0.5)
            mo = (FLAT, True, float(np.median(q[sel, 2])), 0.0, 0.0, 0.0)
        kinds = [(P.area, mo[0])]
        parts = [faces(P.bounds, mo, P)]
    back = lambda x, y: (o[0] + x * ca + y * sa, o[1] - x * sa + y * ca)
    out = [[[(*back(x, y), z) for x, y, z in f] for f in part] for part in parts if part]
    top = max((z for part in out for f in part for *_, z in f), default=0)
    return (max(kinds)[1], top, out, sum(n * e for n, e in errs) / sum(n for n, _ in errs), [Polygon([back(*v) for v in g.exterior.coords]) for g in holes]) if out else None


# ---- trees -----------------------------------------------------------------
def trees(p, h, houses, yards, area):
    """Tree tops from the canopy height model: x, y, height, crown radius."""
    res = 0.5
    m = (h > 2.5) & (h < 38)
    q, hh = p[m], h[m]
    x0, y0 = q[:, 0].min(), q[:, 1].min()
    ix, iy = ((q[:, 0] - x0) / res).astype(int), ((q[:, 1] - y0) / res).astype(int)
    chm = np.zeros((ix.max() + 1, iy.max() + 1), "f4")
    np.maximum.at(chm, (ix, iy), hh)
    from PIL import Image, ImageDraw
    mask = Image.new("1", chm.shape)
    dr = ImageDraw.Draw(mask)
    for g in houses:
        g = g.buffer(0.8)
        dr.polygon([((a - x0) / res, (b - y0) / res) for a, b in g.exterior.coords], fill=1)
    for g in yards:
        dr.polygon([((a - x0) / res, (b - y0) / res) for a, b in g.buffer(-0.8).exterior.coords], fill=0)
    chm[np.asarray(mask).T] = 0
    # Wires and poles are thin: keep cells whose surroundings are canopy too (2014 flight was leaf-off, so be generous)
    cover = ndimage.uniform_filter((chm > 2.5).astype("f4"), 7)
    s = ndimage.gaussian_filter(ndimage.maximum_filter(chm, 5) * (cover > 0.3), 1.6)
    out = []
    peak = np.argwhere((s == ndimage.maximum_filter(s, 7)) & (s > 3))
    peak = peak[np.argsort(-s[tuple(peak.T)])]
    pts = np.c_[peak * res + [x0, y0]]
    inside = shapely.contains_xy(area, pts[:, 0], pts[:, 1])
    kd, alive = cKDTree(pts), np.ones(len(pts), bool)
    for i in range(len(pts)):
        if not alive[i] or not inside[i]:
            continue
        a, b = peak[i]
        w = chm[max(0, a - 3):a + 4, max(0, b - 3):b + 4]
        hgt = float(np.quantile(w[w > 0], 0.95)) if (w > 0).any() else 0
        if hgt < 3:
            continue
        rad = min(8.5, 1.4 + 0.28 * hgt)
        alive[kd.query_ball_point(pts[i], rad * 1.05)] = False
        out.append((pts[i][0], pts[i][1], hgt, rad))
    return out


# ---- main ------------------------------------------------------------------
# Stands are not in the building data. Corners were read from the State aerial photo, heights from the lidar:
# (place, name, [(lon, lat, height above ground), ...])
STANDS = [("Syosset", "Syosset High School stadium", [(-73.485648, 40.831779, 5.2), (-73.485486, 40.831127, 5.2), (-73.485359, 40.83115, 1.0), (-73.485511, 40.831794, 1.0)])]
STAND = 10                                         # class code, shown without windows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("place")
    ap.add_argument("--cache", default="/tmp/lidar")
    a = ap.parse_args()
    nb = next(f for f in json.load(open(os.path.join(GEO, "neighborhoods.geojson")))["features"] if f["properties"]["n"] == a.place)
    num = nb["properties"]["i"]
    ll = shape(nb["geometry"])
    to3857 = Transformer.from_crs(4326, 3857, always_xy=True)
    p, cls = lidar(shapely.transform(ll, to3857.transform, interleaved=False).buffer(60), a.cache, a.place.lower())
    area = shapely.transform(ll, utm, interleaved=False)
    print(f"{len(p)} points, classes {dict(Counter(cls.tolist()))}")

    # Ground surface: median of ground points on a 2 m grid, holes filled from the nearest cell
    g = p[(cls == 2) | (cls == 18)]                # 17 and 18 are this survey's overlap points: 18 is ground, 17 is not
    x0, y0 = p[:, 0].min(), p[:, 1].min()
    cell = lambda q: (((q[:, 0] - x0) / 2).astype(int), ((q[:, 1] - y0) / 2).astype(int))
    shp = (int((p[:, 0].max() - x0) / 2) + 1, int((p[:, 1].max() - y0) / 2) + 1)
    tot, cnt = np.zeros(shp), np.zeros(shp)
    np.add.at(tot, cell(g), g[:, 2])
    np.add.at(cnt, cell(g), 1)
    ground = np.divide(tot, cnt, out=np.zeros(shp), where=cnt > 0)
    ground = ground[tuple(ndimage.distance_transform_edt(cnt == 0, return_distances=False, return_indices=True))]
    up = (cls != 2) & (cls != 7) & (cls != 18)
    q = p[up]
    h = q[:, 2] - ground[cell(q)].astype("f4")

    data = json.load(gzip.open(os.path.join(GEO, "buildings.compact.json.gz")))
    ox, oy = data["o"]
    todo = []
    for b in data["b"]:
        if b[3] != num:
            continue
        xy = np.cumsum(np.array(b[4:], float).reshape(-1, 2), axis=0) / data["s"] + [ox, oy]
        ex, ny = utm(xy[:, 0], xy[:, 1])
        poly = Polygon(np.c_[ex, ny]).buffer(0)
        if poly.geom_type == "MultiPolygon":
            poly = max(poly.geoms, key=lambda s: s.area)
        if poly.area > 8:
            todo.append((b, poly.simplify(0.15)))
    print(f"{len(todo)} buildings")
    low = h > 1.5
    kd_pts, kd_h = q[low], h[low]
    kd = cKDTree(kd_pts[:, :2])
    dem = Dem()
    tiles = defaultdict(lambda: {"b": [], "t": []})
    n = 2 ** Z

    def world(x, y):
        lon, lat = TO_LL.transform(np.asarray(x) + E0, np.asarray(y) + N0)
        return (np.asarray(lon) + 180) / 360 * n, (1 - np.arcsinh(np.tan(np.radians(lat))) / math.pi) / 2 * n

    stats, err, diff, open_ = Counter(), [], [], []
    jobs = []
    for _, poly in todo:
        c = poly.centroid
        near = kd.query_ball_point((c.x, c.y), poly.hausdorff_distance(c) + 0.5)
        jobs.append((poly, np.c_[kd_pts[near], kd_h[near]][:, [0, 1, 3]].astype(float)))
    with ProcessPoolExecutor() as ex:
        roofs = list(ex.map(roof, *zip(*jobs), chunksize=50))
    for (b, poly), r in zip(todo, roofs):
        c = poly.centroid
        if r:
            kind, top, parts, e, yards = r
            err.append(e)
            open_.extend(yards)
            diff.append(top - b[0])
            stats["flat gable hip".split()[kind]] += 1
        else:   # not in the 2014 flight (built later) or hidden by trees: outline with the recorded height
            kind, top = FLAT, float(b[0])
            parts = [faces(poly.bounds, (FLAT, True, top, 0, 0, 0), poly)]
            stats["not measured"] += 1
        wx, wy = world(c.x, c.y)
        tx, ty = int(wx), int(wy)
        base = dem.at(float(wx), float(wy))
        enc = []
        for part in parts:
            fs = []
            for f in part:
                X, Y = world([v[0] for v in f], [v[1] for v in f])
                fs.append([int(k) for x, y, z in zip(X, Y, f) for k in (round((x - tx) * 65536), round((y - ty) * 65536), round((base + z[2]) * 100))])
            enc.append(fs)
        tiles[tx, ty]["b"].append([b[1] // 2, round(base * 100), round(top * 100), int(bool(r)), kind, enc])
    print(dict(stats), "median height change vs. old estimate", round(float(np.median(diff)), 2), "m; roof fit error", round(float(np.mean(err)), 2), "m")

    stands = [c for place, _, c in STANDS if place == a.place]
    for c in stands:            # corners run counter-clockwise, as every roof face does
        lon, lat = np.mean([v[:2] for v in c], axis=0)
        w = lambda lon, lat: ((lon + 180) / 360 * n, (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
        cx, cy = w(lon, lat)
        tx, ty, base = int(cx), int(cy), dem.at(cx, cy)
        face = [k for x, y, z in c for X, Y in [w(x, y)] for k in (round((X - tx) * 65536), round((Y - ty) * 65536), round((base + z) * 100))]
        tiles[tx, ty]["b"].append([STAND, round(base * 100), round(max(v[2] for v in c) * 100), 1, FLAT, [[face]]])

    ts = trees(q[:, :2], h, [g for _, g in todo] + [Polygon(np.c_[utm(*np.array(c)[:, :2].T)]) for c in stands], [y for y in open_ if y.buffer(-0.8).geom_type == "Polygon" and y.buffer(-0.8).area > 4], area)
    for x, y, hgt, rad in ts:
        wx, wy = world(x, y)
        tx, ty = int(wx), int(wy)
        tiles[tx, ty]["t"] += [int((wx - tx) * 65536), int((wy - ty) * 65536), round(dem.at(float(wx), float(wy)) * 100), round(hgt * 100), round(rad * 100)]
    print(len(ts), "trees")

    out = os.path.join(GEO, "3d")
    os.makedirs(out, exist_ok=True)
    for (x, y), t in tiles.items():
        grid = [round(dem.at(x + i / 64, y + j / 64) * 100) for j in range(65) for i in range(65)]
        t["g"] = [grid[0]] + [v - u for u, v in zip(grid, grid[1:])]
        with gzip.GzipFile(os.path.join(out, f"{Z}_{x}_{y}.json.gz"), "wb", mtime=0) as f:
            f.write(json.dumps({"x": x, "y": y, "z": Z, **t}, separators=(",", ":")).encode())
    ip = os.path.join(out, "index.json")
    index = json.load(open(ip)) if os.path.exists(ip) else {"z": Z, "places": {}, "lidar": "USGS 3DEP NY_LongIsland_Z18_2014"}
    index["places"][a.place] = {"n": num, "d": nb["properties"]["d"], "center": [round(ll.centroid.x, 5), round(ll.centroid.y, 5)],
                                "bbox": [round(v, 5) for v in ll.bounds], "tiles": sorted([x, y] for x, y in tiles),
                                "buildings": len(todo) + len(stands), "measured": len(todo) + len(stands) - stats["not measured"], "trees": len(ts)}
    json.dump(index, open(ip, "w"), indent=1)


if __name__ == "__main__":
    main()
