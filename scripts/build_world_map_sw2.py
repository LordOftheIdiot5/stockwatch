"""Build the overview's world map (Equal Earth projection) from the repo's Natural Earth 1:50m SVGs.

Europe keeps 1:50m detail for zooming in; the rest of the world is simplified harder.
Usage: python scripts/build_world_map_sw2.py
Writes brand/world-equalearth-sw2.svg and prints the projection constants for sw2/stockwatch-v2.js.
"""
import math
import re
from pathlib import Path

from shapely.geometry import LineString, Polygon, box
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
LON0 = 10.0                      # central meridian: Europe in the middle, Americas left, Asia right
A1, A2, A3, A4 = 1.340264, -0.081106, 0.000893, 0.003796
M = math.sqrt(3) / 2
EUROPE_LL = box(-26, 33, 46, 72)  # 1:50m detail kept inside this lon/lat box


def ee(lon, lat):
    """Equal Earth, unit radius, y pointing down."""
    l = math.radians(((lon - LON0 + 180) % 360) - 180)
    t = math.asin(M * math.sin(math.radians(lat)))
    t2, t6 = t * t, t ** 6
    x = 2 * l * math.cos(t) / (math.sqrt(3) * (A1 + 3 * A2 * t2 + t6 * (7 * A3 + 9 * A4 * t2)))
    y = t * (A1 + A2 * t2 + t6 * (A3 + A4 * t2))
    return x, -y


# Scale so that Ireland (10°W) to Finland (30°E) at 55°N spans 1000 units, as the Europe map did.
SCALE = 1000 / (ee(30, 55)[0] - ee(-10, 55)[0])
WEST, EAST = ee(LON0 - 180 + 1e-9, 0)[0], ee(LON0 + 180 - 1e-9, 0)[0]
TOP, BOTTOM = ee(0, 84)[1], ee(0, -58)[1]
X0, Y0 = WEST * SCALE, TOP * SCALE
W, H = (EAST - WEST) * SCALE, (BOTTOM - TOP) * SCALE


def P(lon, lat):
    x, y = ee(lon, lat)
    return x * SCALE - X0, y * SCALE - Y0


NUM = re.compile(r"([ML])\s*(-?[\d.]+)[ ,](-?[\d.]+)|(Z)", re.I)


def rings(d):
    out, cur = [], []
    for m in NUM.finditer(d):
        if m.group(4):
            if cur:
                out.append(cur)
            cur = []
            continue
        if m.group(1).upper() == "M" and cur:
            out.append(cur)
            cur = []
        cur.append((float(m.group(2)), float(m.group(3))))
    if cur:
        out.append(cur)
    return out


def lonlat(x, y):
    return x / 900 * 360 - 180, 85 - y / 388 * 155


SEAM = LON0 - 180  # -170: split shapes here so nothing wraps across the map


def split_seam(g):
    west = g.intersection(box(-180, -90, SEAM, 90))
    east = g.intersection(box(SEAM, -90, 180, 90))
    return [east, west]


def proj_poly(g):
    out = []
    for p in getattr(g, "geoms", [g]):
        if p.geom_type == "Polygon" and not p.is_empty:
            out.append(Polygon([P(*c) for c in p.exterior.coords], [[P(*c) for c in h.coords] for h in p.interiors]).buffer(0))
    return out


land_svg = (ROOT / "brand/world-land-ne50-v119c.svg").read_text(encoding="utf-8")
border_svg = (ROOT / "brand/world-borders-ne50-v119c.svg").read_text(encoding="utf-8")

eu, rest = [], []
for d in re.findall(r'<path[^>]*\sd="([^"]+)"', land_svg):
    for ring in rings(d):
        if len(ring) < 4:
            continue
        pg = Polygon([lonlat(*p) for p in ring]).buffer(0)
        if pg.is_empty or pg.area < 0.01:
            continue
        pg = pg.intersection(box(-180, -58, 180, 84))
        for part in split_seam(pg):
            inside, outside = part.intersection(EUROPE_LL), part.difference(EUROPE_LL)
            eu += proj_poly(inside)
            rest += proj_poly(outside)


def rel_path(coords, tol_round=1):
    pts = [(round(x), round(y)) for x, y in coords]
    s, last = "", None
    for i, (x, y) in enumerate(pts):
        if i == 0:
            s += f"M{x} {y}"
        elif (x, y) != last:
            s += f"l{x - last[0]} {y - last[1]}"
        last = (x, y)
    return s


def polys_d(geom, tol):
    d = ""
    for g in getattr(geom, "geoms", [geom]):
        if g.geom_type != "Polygon" or g.area < tol * tol * 2:
            continue
        g = g.simplify(tol)
        if g.is_empty:
            continue
        d += rel_path(g.exterior.coords) + "z"
        for h in g.interiors:
            if Polygon(h).area > tol * tol * 4:
                d += rel_path(h.coords) + "z"
    return d


land_d = polys_d(unary_union(eu), 0.8) + polys_d(unary_union(rest), 3.5)

border_d = ""
for d in re.findall(r'<path[^>]*\sd="([^"]+)"', border_svg):
    for ring in rings(d):
        if len(ring) < 2:
            continue
        ls = LineString([lonlat(*p) for p in ring])
        for part in split_seam(ls):
            for seg in getattr(part, "geoms", [part]):
                if seg.geom_type != "LineString" or len(seg.coords) < 2:
                    continue
                near_eu = seg.intersects(EUROPE_LL)
                line = LineString([P(*c) for c in seg.coords]).simplify(0.8 if near_eu else 3.0)
                if line.length > 2:
                    border_d += rel_path(line.coords)

svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:.0f} {H:.0f}" aria-hidden="true">'
       '<title>World, Natural Earth 1:50m (public domain), Equal Earth projection</title>'
       f'<path fill="#182b45" fill-rule="evenodd" d="{land_d}"/>'
       f'<path fill="none" stroke="#2c4a70" stroke-width="1" stroke-linecap="round" stroke-linejoin="round" d="{border_d}"/></svg>\n')
out = ROOT / "brand/world-equalearth-sw2.svg"
out.write_text(svg, encoding="utf-8", newline="\n")
print("wrote", out.relative_to(ROOT), f"{len(svg) / 1024:.0f} KB; viewBox 0 0 {W:.0f} {H:.0f}")
print(f"PROJ = {{ lon0: {LON0}, scale: {SCALE:.4f}, x0: {X0:.4f}, y0: {Y0:.4f}, w: {W:.0f}, h: {H:.0f} }}")
