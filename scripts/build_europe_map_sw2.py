"""Build a small Europe map (Lambert azimuthal equal-area) from the repo's Natural Earth 1:50m SVGs.

Usage: python build_europe_map.py <stockwatch repo>
Writes brand/europe-laea-sw2.svg and prints the projection constants for the page script.
"""
import math
import re
import sys
from pathlib import Path

from shapely.geometry import LineString, Polygon, box
from shapely.ops import unary_union

repo = Path(sys.argv[1])
LON0, LAT0 = 12.0, 54.0
R = 1000.0  # projected units per radian (rescaled below)
# Window in projected space, chosen to frame Ireland/Iberia to Finland and North Cape to Crete.
VIEW_W = 1000.0


def world_to_lonlat(x, y):
    return x / 900 * 360 - 180, 85 - y / 388 * 155


def laea(lon, lat):
    l, p = math.radians(lon - LON0), math.radians(lat)
    p0 = math.radians(LAT0)
    k = math.sqrt(2 / (1 + math.sin(p0) * math.sin(p) + math.cos(p0) * math.cos(p) * math.cos(l)))
    return R * k * math.cos(p) * math.sin(l), -R * k * (math.cos(p0) * math.sin(p) - math.sin(p0) * math.cos(p) * math.cos(l))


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


LL_BOX = box(-30, 28, 60, 76)


def project_geom(coords):
    return [laea(*world_to_lonlat(x, y)) for x, y in coords]


land_svg = (repo / "brand/world-land-ne50-v119c.svg").read_text(encoding="utf-8")
border_svg = (repo / "brand/world-borders-ne50-v119c.svg").read_text(encoding="utf-8")

polys = []
for d in re.findall(r'<path[^>]*\sd="([^"]+)"', land_svg):
    for ring in rings(d):
        if len(ring) < 4:
            continue
        ll = [world_to_lonlat(x, y) for x, y in ring]
        pg = Polygon(ll).buffer(0)
        if pg.is_empty or not pg.intersects(LL_BOX):
            continue
        pg = pg.intersection(LL_BOX)
        for g in getattr(pg, "geoms", [pg]):
            if g.geom_type == "Polygon" and g.area > 0.02:
                polys.append(Polygon([laea(*c) for c in g.exterior.coords]).buffer(0))
lines = []
for d in re.findall(r'<path[^>]*\sd="([^"]+)"', border_svg):
    for ring in rings(d):
        if len(ring) < 2:
            continue
        ls = LineString([world_to_lonlat(x, y) for x, y in ring])
        if not ls.intersects(LL_BOX):
            continue
        g = ls.intersection(LL_BOX)
        for part in getattr(g, "geoms", [g]):
            if part.geom_type == "LineString" and len(part.coords) > 1:
                lines.append(LineString([laea(*c) for c in part.coords]))

# Frame: west of Ireland, east past Finland, north past North Cape, south past Crete.
xs = [laea(-11.0, 52.0)[0], laea(33.0, 57.0)[0]]
ys = [laea(18.0, 66.8)[1], laea(8.0, 36.6)[1]]
x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
s = VIEW_W / (x1 - x0)
H = (y1 - y0) * s
frame = box(x0, y0, x1, y1)


def fmt(pts):
    return "".join(("M" if i == 0 else "L") + f"{(x - x0) * s:.1f},{(y - y0) * s:.1f}" for i, (x, y) in enumerate(pts))


land = unary_union(polys).intersection(frame).simplify(0.6 / s)
land_d = ""
for g in getattr(land, "geoms", [land]):
    if g.geom_type != "Polygon":
        continue
    land_d += fmt(g.exterior.coords) + "Z"
    for hole in g.interiors:
        land_d += fmt(hole.coords) + "Z"
border_d = ""
for ln in lines:
    c = ln.intersection(frame)
    for part in getattr(c, "geoms", [c]):
        if part.geom_type == "LineString" and len(part.coords) > 1:
            border_d += fmt(part.simplify(0.5 / s).coords)

svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {VIEW_W:.0f} {H:.0f}" aria-hidden="true">'
       '<title>Europe, Natural Earth 1:50m (public domain), Lambert azimuthal equal-area</title>'
       f'<path fill="#182b45" fill-rule="evenodd" stroke="#36577f" stroke-width="1" stroke-linejoin="round" d="{land_d}"/>'
       f'<path fill="none" stroke="#2c4a70" stroke-width=".9" stroke-linecap="round" d="{border_d}"/></svg>\n')
out = repo / "brand/europe-laea-sw2.svg"
out.write_text(svg, encoding="utf-8", newline="\n")
print("wrote", out, len(svg), "bytes; viewBox 0 0", f"{VIEW_W:.0f}", f"{H:.0f}")
print(f"PROJ = {{lon0: {LON0}, lat0: {LAT0}, r: {R * s:.4f}, x0: {x0 * s:.4f}, y0: {y0 * s:.4f}, w: {VIEW_W:.0f}, h: {H:.0f}}}")
