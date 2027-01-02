#!/usr/bin/env python3
"""Builds the Novi Petrivtsi (Ravine & Kyiv Sea) playable Dirt Town site (v3)
in `novi_petrivtsi_map/site/novi_petrivtsi/` from:
  - FABDEM v1.2 bare-earth DEM (`novi_petrivtsi_map/data/dem_raw_16bit.png`)
  - Real OpenStreetMap vectors (`novi_petrivtsi_map/data/osm_features.json`)
  - Verified +40 deg rotated 1024 x 1024 m projection (`bbox.py`)
  - Real-world cliff/backyard drop-off calibrations from on-site GPS photos
  - Hauling Services yard near the SW start of vul. Kniazia Sviatoslava (`reference/novi_petrivtsi_v2`)

Dirt Town 0.2.0 coordinate law (verified on v1 & v2 Site Editor saves):
  world_Y = [field].height + heightmap_Y
  All `water_level` and `swamp` `height` values are expressed in `world_Y`.
"""

from __future__ import annotations

import argparse
import json
import math
import pathlib
from PIL import Image, ImageDraw

from bbox import (
    CELL_SIZE_M,
    ELEV_OFFSET_M,
    KYIV_SEA_LEVEL_M,
    SITE_CELLS,
    SITE_NAME,
    SITE_SIZE_M,
    SiteBBox,
)
from png_utils import read_png_grayscale, write_png8_grayscale, write_png16_grayscale


# Clean base slab height so world_Y = FIELD_BASE_HEIGHT_M + heightmap_Y
# (Kyiv Sea local = 8.0 m -> world_Y = 18.0 m; plateau local ~63 m -> world_Y ~73 m)
FIELD_BASE_HEIGHT_M = 10.0

# Upper excavation / Forward Station pad near the top of vul. Kniazia Sviatoslava
SPAWN_PAD_WGS84 = (50.63310, 30.44920)
RAVINE_POND_FALLBACK_WGS84 = (50.63150, 30.44690)

# Hauling Services yard near the SW start of vul. Kniazia Sviatoslava (from reference/novi_petrivtsi_v2)
HAULING_YARD_CENTER_XZ = (46.0, 888.0)

# Natural storm-runoff creek flowing from vul. Sviato-Pokrovska down the SW ravine thalweg into the lake
SW_INFLOW_CREEK_PTS = [
    [164.0, 964.0],
    [186.0, 925.0],
    [208.0, 885.0],
    [244.0, 845.0],
    [282.0, 805.0],
    [290.0, 765.0],
    [322.0, 725.0],
    [342.0, 684.0],
]

ROAD_CLIP_MARGIN_M = 6.0


def _smoothstep(e0: float, e1: float, x: float) -> float:
    if e1 == e0:
        return 0.0
    t = min(1.0, max(0.0, (x - e0) / (e1 - e0)))
    return t * t * (3.0 - 2.0 * t)


def _hash2(ix: int, iz: int) -> float:
    """Deterministic isotropic 2D hash in [-1, 1] for stripe-free natural terrain micro-relief."""
    h = (ix * 374761393 + iz * 668265263) ^ 0x5BF03635
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((h ^ (h >> 16)) / 2147483647.5) - 1.0


def _value_noise2(x: float, z: float) -> float:
    ix = math.floor(x)
    iz = math.floor(z)
    fx = x - ix
    fz = z - iz
    ux = fx * fx * (3.0 - 2.0 * fx)
    uz = fz * fz * (3.0 - 2.0 * fz)
    a = _hash2(ix, iz)
    b = _hash2(ix + 1, iz)
    c = _hash2(ix, iz + 1)
    d = _hash2(ix + 1, iz + 1)
    return (a * (1.0 - ux) + b * ux) * (1.0 - uz) + (c * (1.0 - ux) + d * ux) * uz


def _dist_point_to_segment(px: float, pz: float, ax: float, az: float, bx: float, bz: float) -> tuple[float, float]:
    vx = bx - ax
    vz = bz - az
    len2 = vx * vx + vz * vz
    if len2 <= 1e-9:
        return math.hypot(px - ax, pz - az), 0.0
    t = min(1.0, max(0.0, ((px - ax) * vx + (pz - az) * vz) / len2))
    return math.hypot(px - (ax + t * vx), pz - (az + t * vz)), t


def _clip_segment_to_box(
    x0: float, z0: float, x1: float, z1: float, bmin: float, bmax: float
) -> tuple[float, float, float, float] | None:
    dx = x1 - x0
    dz = z1 - z0
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x0 - bmin), (dx, bmax - x0), (-dz, z0 - bmin), (dz, bmax - z0)):
        if abs(p) < 1e-12:
            if q < 0.0:
                return None
        else:
            r = q / p
            if p < 0.0:
                if r > t1:
                    return None
                if r > t0:
                    t0 = r
            else:
                if r < t0:
                    return None
                if r < t1:
                    t1 = r
    return (x0 + t0 * dx, z0 + t0 * dz, x0 + t1 * dx, z0 + t1 * dz)


def _clip_polyline_to_box(pts: list[list[float]], bmin: float, bmax: float) -> list[list[list[float]]]:
    chains: list[list[list[float]]] = []
    cur: list[list[float]] = []
    for i in range(len(pts) - 1):
        seg = _clip_segment_to_box(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], bmin, bmax)
        if seg is None:
            if len(cur) >= 2:
                chains.append(cur)
            cur = []
            continue
        ax, az, bx, bz = seg
        if not cur:
            cur = [[ax, az], [bx, bz]]
        elif math.hypot(cur[-1][0] - ax, cur[-1][1] - az) < 0.5:
            cur.append([bx, bz])
        else:
            if len(cur) >= 2:
                chains.append(cur)
            cur = [[ax, az], [bx, bz]]
    if len(cur) >= 2:
        chains.append(cur)
    return chains


def _simplify_rdp(pts: list[list[float]], eps: float = 1.8) -> list[list[float]]:
    if len(pts) <= 2:
        return pts
    ax, az = pts[0]
    bx, bz = pts[-1]
    max_d = -1.0
    idx = 0
    for i in range(1, len(pts) - 1):
        d, _ = _dist_point_to_segment(pts[i][0], pts[i][1], ax, az, bx, bz)
        if d > max_d:
            max_d = d
            idx = i
    if max_d > eps:
        left = _simplify_rdp(pts[: idx + 1], eps)
        right = _simplify_rdp(pts[idx:], eps)
        return left[:-1] + right
    return [pts[0], pts[-1]]


def _polyline_length(pts: list[list[float]]) -> float:
    return sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1))


def _rasterize_polygon_mask(polys: list[list[list[float]]], n: int, scale: float) -> Image.Image:
    im = Image.new("L", (n, n), 0)
    draw = ImageDraw.Draw(im)
    for pts in polys:
        if len(pts) < 3:
            continue
        draw.polygon([(p[0] * scale, p[1] * scale) for p in pts], fill=255)
    return im


def _rasterize_polyline_mask(lines: list[list[list[float]]], n: int, scale: float, width_px: int) -> Image.Image:
    im = Image.new("L", (n, n), 0)
    draw = ImageDraw.Draw(im)
    for pts in lines:
        if len(pts) < 2:
            continue
        draw.line([(p[0] * scale, p[1] * scale) for p in pts], fill=255, width=max(1, width_px), joint="curve")
    return im


def _compute_inward_distance_px(mask_im: Image.Image, max_dist: int = 24) -> list[list[int]]:
    """Fast 2-pass Chamfer distance (in pixels) inward from the boundary of a binary PIL mask.
    0 = outside mask; 1..max_dist = pixels inward from the nearest non-mask pixel.
    """
    w, h = mask_im.size
    px = mask_im.load()
    dist = [[max_dist if px[c, r] > 0 else 0 for c in range(w)] for r in range(h)]
    # Forward pass
    for r in range(h):
        row = dist[r]
        up = dist[r - 1] if r > 0 else None
        for c in range(w):
            v = row[c]
            if v == 0:
                continue
            if c > 0 and row[c - 1] + 1 < v:
                v = row[c - 1] + 1
            if up is not None and up[c] + 1 < v:
                v = up[c] + 1
            row[c] = v
    # Backward pass
    for r in range(h - 1, -1, -1):
        row = dist[r]
        dn = dist[r + 1] if r + 1 < h else None
        for c in range(w - 1, -1, -1):
            v = row[c]
            if v == 0:
                continue
            if c + 1 < w and row[c + 1] + 1 < v:
                v = row[c + 1] + 1
            if dn is not None and dn[c] + 1 < v:
                v = dn[c] + 1
            row[c] = v
    return dist


def load_real_dem(data_dir: pathlib.Path, target_res: int) -> tuple[list[list[float]], str]:
    meta_path = data_dir / "dem_meta.json"
    png_path = data_dir / "dem_raw_16bit.png"
    if not (meta_path.exists() and png_path.exists()):
        raise FileNotFoundError(
            f"Missing real DEM in {data_dir}. Run `python novi_petrivtsi_map/tools/fetch_geodata.py` first."
        )

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    w, h, bits, rows = read_png_grayscale(png_path)
    low = float(meta["min_elevation_asl_m"])
    high = float(meta["max_elevation_asl_m"])
    max_v = float((1 << bits) - 1)
    src = [[max(98.0, low + (v / max_v) * (high - low)) for v in r] for r in rows]

    if w == target_res and h == target_res:
        return src, str(meta.get("source", "real_dem"))

    out: list[list[float]] = []
    for r in range(target_res):
        gy = r * (h - 1) / float(target_res - 1)
        y0 = int(math.floor(gy))
        y1 = min(h - 1, y0 + 1)
        fy = gy - y0
        out_row = [0.0] * target_res
        for c in range(target_res):
            gx = c * (w - 1) / float(target_res - 1)
            x0 = int(math.floor(gx))
            x1 = min(w - 1, x0 + 1)
            fx = gx - x0
            out_row[c] = (
                (src[y0][x0] * (1 - fx) + src[y0][x1] * fx) * (1 - fy)
                + (src[y1][x0] * (1 - fx) + src[y1][x1] * fx) * fy
            )
        out.append(out_row)
    return out, str(meta.get("source", "real_dem"))


def extract_kyiv_sea_shoreline_z(osm: dict, n: int) -> list[float]:
    step = SITE_SIZE_M / float(n - 1)
    shore_segments: list[tuple[float, float, float, float]] = []
    for w in osm.get("water", []):
        tags = w.get("tags", {})
        if not (tags.get("water") == "reservoir" or "Київське" in w.get("name", "")):
            continue
        pts = w.get("points", [])
        for i in range(len(pts) - 1):
            ax, az = pts[i]
            bx, bz = pts[i + 1]
            if max(ax, bx) < -120.0 or min(ax, bx) > SITE_SIZE_M + 120.0:
                continue
            if max(az, bz) < -80.0 or min(az, bz) > 350.0:
                continue
            shore_segments.append((ax, az, bx, bz))

    shore_z: list[float | None] = [None] * n
    for c in range(n):
        x = c * step
        hits = []
        for ax, az, bx, bz in shore_segments:
            if (ax <= x <= bx) or (bx <= x <= ax):
                dx = bx - ax
                if abs(dx) < 1e-6:
                    hits.append(max(az, bz))
                else:
                    t = (x - ax) / dx
                    if 0.0 <= t <= 1.0:
                        hits.append(az + t * (bz - az))
        if hits:
            shore_z[c] = max(hits)

    valid = [(c, v) for c, v in enumerate(shore_z) if v is not None]
    if not valid:
        return [80.0] * n

    result = [0.0] * n
    v_idx = 0
    for c in range(n):
        if shore_z[c] is not None:
            result[c] = float(shore_z[c])
            while v_idx + 1 < len(valid) and valid[v_idx + 1][0] <= c:
                v_idx += 1
        elif c < valid[0][0]:
            result[c] = float(valid[0][1])
        elif c > valid[-1][0]:
            result[c] = float(valid[-1][1])
        else:
            c0, z0 = valid[v_idx]
            c1, z1 = valid[v_idx + 1]
            t = (c - c0) / float(c1 - c0)
            result[c] = float(z0 * (1.0 - t) + z1 * t)
    return result


def extract_osm_features(osm: dict, bbox: SiteBBox) -> dict:
    priority_order = {
        "primary": 0,
        "secondary": 1,
        "tertiary": 2,
        "residential": 3,
        "unclassified": 4,
        "track": 5,
        "service": 6,
    }
    raw_candidates = []
    for rd in osm.get("roads", []):
        tags = rd.get("tags", {})
        hw = tags.get("highway", "")
        if hw not in priority_order:
            continue
        chains = _clip_polyline_to_box(rd.get("points", []), ROAD_CLIP_MARGIN_M, SITE_SIZE_M - ROAD_CLIP_MARGIN_M)
        for ch in chains:
            simp = _simplify_rdp(ch, eps=1.8)
            length = _polyline_length(simp)
            min_len = 16.0 if hw in ("primary", "track", "residential") else 32.0
            if len(simp) < 2 or length < min_len:
                continue
            surf = tags.get("surface", "")
            # Dirt Town 0.2.0 valid asphalt profile is "paved" (verified from reference/novi_petrivtsi_v2)
            if hw == "primary":
                layer_mat, width, margin, ditch = "paved", 8.0, 4.0, True
            elif surf in ("asphalt", "paved", "concrete") or hw in ("secondary", "tertiary", "residential"):
                layer_mat, width, margin, ditch = "paved", 6.0, 3.5, True
            elif hw == "track" or surf in ("gravel", "compacted", "pebblestone", "fine_gravel"):
                layer_mat, width, margin, ditch = "gravel", 5.0, 3.5, False
            elif hw == "unclassified":
                layer_mat, width, margin, ditch = "gravel", 5.2, 3.5, False
            else:
                layer_mat, width, margin, ditch = "dirt", 4.2, 2.5, False

            raw_candidates.append(
                (
                    priority_order[hw],
                    -length,
                    {
                        "name": rd.get("name") or hw,
                        "highway": hw,
                        "layers": layer_mat,
                        "width": width,
                        "margin": margin,
                        "ditch": ditch,
                        "points": [[round(p[0], 1), round(p[1], 1)] for p in simp],
                    },
                )
            )

    raw_candidates.sort(key=lambda item: (item[0], item[1]))
    roads: list[dict] = []
    for _, _, entry in raw_candidates[:52]:
        entry["id"] = f"road:{len(roads)}"
        roads.append(entry)

    breakwater_polys = [
        bw["points"]
        for bw in osm.get("breakwaters", [])
        if len(bw.get("points", [])) >= 3
        and any(0.0 <= p[0] <= SITE_SIZE_M and 0.0 <= p[1] <= SITE_SIZE_M for p in bw["points"])
    ]
    beach_polys = [
        b["points"]
        for b in osm.get("beaches", [])
        if len(b.get("points", [])) >= 3
        and any(0.0 <= p[0] <= SITE_SIZE_M and 0.0 <= p[1] <= SITE_SIZE_M for p in b["points"])
    ]
    forest_polys = [
        f["points"]
        for f in osm.get("forests", [])
        if len(f.get("points", [])) >= 3
        and any(-40.0 <= p[0] <= SITE_SIZE_M + 40.0 and -40.0 <= p[1] <= SITE_SIZE_M + 40.0 for p in f["points"])
    ]
    building_polys = [
        b["points"]
        for b in osm.get("buildings", [])
        if len(b.get("points", [])) >= 3
        and any(0.0 <= p[0] <= SITE_SIZE_M and 0.0 <= p[1] <= SITE_SIZE_M for p in b["points"])
    ]

    pond_poly: list[list[float]] | None = None
    stream_lines: list[list[list[float]]] = []
    for w in osm.get("water", []):
        tags = w.get("tags", {})
        pts = w.get("points", [])
        if not pts:
            continue
        if tags.get("water") == "lake" or (tags.get("natural") == "water" and tags.get("water") != "reservoir"):
            cx = sum(p[0] for p in pts) / len(pts)
            cz = sum(p[1] for p in pts) / len(pts)
            if 100.0 < cx < 900.0 and 200.0 < cz < 900.0 and len(pts) >= 4:
                pond_poly = pts
        elif tags.get("waterway") == "stream":
            for ch in _clip_polyline_to_box(pts, 4.0, SITE_SIZE_M - 4.0):
                if _polyline_length(ch) >= 15.0:
                    stream_lines.append(ch)

    if pond_poly:
        pond_center = (
            sum(p[0] for p in pond_poly) / len(pond_poly),
            sum(p[1] for p in pond_poly) / len(pond_poly),
        )
    else:
        pond_center = bbox.wgs84_to_xz(*RAVINE_POND_FALLBACK_WGS84)

    cliff_lines = [
        ch
        for cl in osm.get("cliffs", [])
        for ch in _clip_polyline_to_box(cl.get("points", []), 2.0, SITE_SIZE_M - 2.0)
    ]

    return {
        "roads": roads,
        "breakwater_polys": breakwater_polys,
        "beach_polys": beach_polys,
        "forest_polys": forest_polys,
        "building_polys": building_polys,
        "pond_poly": pond_poly,
        "pond_center": pond_center,
        "stream_lines": stream_lines,
        "cliff_lines": cliff_lines,
    }


def fuse_dem_with_osm(
    dem_asl: list[list[float]],
    shore_z_by_col: list[float],
    feats: dict,
    spawn_xz: tuple[float, float],
) -> tuple[list[list[float]], list[list[int]], list[list[int]], Image.Image, float, float]:
    """Fuse FABDEM v1.2 bare-earth elevations with exact 1-2 m OSM features and
    real-life Novi Petrivtsi cliff/backyard drop-offs verified from GPS photos:
      1. Steep 35-50 deg coastal bluffs plunging straight onto the narrow Wild Beach terrace
         (calibrated to IMG_0376=153m at (333,173) and IMG_9529=147m at (618,110)).
      2. Crisp 2.5-4.0 m escarpment drop right along the OSM `landuse=forest` rim behind
         vul. Kniazia Sviatoslava and a 4.5 m drop right past the end of Kniazia Sviatoslava.
      3. Natural multi-frequency micro-relief on steep slopes & forest floors (0 on paved streets/pads).
      4. Clean flat pads for Forward Station (top of Sviatoslava) & Hauling Services (SW yard).
    """
    n = len(dem_asl)
    step = SITE_SIZE_M / float(n - 1)
    scale = (n - 1) / SITE_SIZE_M

    out = [row[:] for row in dem_asl]
    soil_mask = [[0] * n for _ in range(n)]
    water_mask = [[0] * n for _ in range(n)]

    # Pre-compute smooth sloped breakwater mask (distance to OSM breakwater polygons)
    bw_im = _rasterize_polygon_mask(feats["breakwater_polys"], n, scale)
    bw_px = bw_im.load()
    bw_outer_px = _rasterize_polyline_mask(
        [p + [p[0]] for p in feats["breakwater_polys"]], n, scale, width_px=max(4, int(round(6.0 * scale)))
    ).load()
    beach_px = _rasterize_polygon_mask(feats["beach_polys"], n, scale).load()
    cliff_px = _rasterize_polyline_mask(feats["cliff_lines"], n, scale, width_px=max(4, int(round(10.0 * scale)))).load()
    stream_px = _rasterize_polyline_mask(feats["stream_lines"], n, scale, width_px=max(3, int(round(7.0 * scale)))).load()
    inflow_creek_px = _rasterize_polyline_mask([SW_INFLOW_CREEK_PTS], n, scale, width_px=max(3, int(round(6.0 * scale)))).load()

    # Rasterize OSM forests, buildings, and roads for crisp escarpments & tree placement exclusion
    forest_im = _rasterize_polygon_mask(feats["forest_polys"], n, scale)
    forest_dist = _compute_inward_distance_px(forest_im, max_dist=36)
    forest_px = forest_im.load()

    bldg_im = _rasterize_polygon_mask(feats["building_polys"], n, scale)
    bldg_buf_px = _rasterize_polyline_mask(
        [p + [p[0]] for p in feats["building_polys"]], n, scale, width_px=max(4, int(round(7.0 * scale)))
    ).load()
    bldg_px = bldg_im.load()

    road_lines = [rd["points"] for rd in feats["roads"]]
    road_buf_im = _rasterize_polyline_mask(road_lines, n, scale, width_px=max(8, int(round(14.0 * scale))))
    road_buf_px = road_buf_im.load()

    pond_poly = feats["pond_poly"]
    if pond_poly:
        pond_im = _rasterize_polygon_mask([pond_poly], n, scale)
        pond_rim_im = _rasterize_polyline_mask([pond_poly], n, scale, width_px=max(4, int(round(14.0 * scale))))
        pond_px = pond_im.load()
        pond_rim_px = pond_rim_im.load()
        rim_elevs = []
        for p in pond_poly:
            ci = min(n - 1, max(0, int(round(p[0] * scale))))
            ri = min(n - 1, max(0, int(round(p[1] * scale))))
            rim_elevs.append(dem_asl[ri][ci])
        rim_elevs.sort()
        # Account for forest-edge sculpting (~3.0 m drop inside forest) so lake sits crisply in the deep hollow
        rim_low = rim_elevs[max(0, len(rim_elevs) // 4)] - 2.6
        pond_water_asl = rim_low - 0.5
    else:
        pond_im = None
        pond_px = None
        pond_rim_px = None
        pond_water_asl = 120.5

    sx, sz = spawn_xz
    spawn_elev_asl = dem_asl[min(n - 1, max(0, int(round(sz * scale))))][min(n - 1, max(0, int(round(sx * scale))))]

    hx, hz = HAULING_YARD_CENTER_XZ
    yard_elev_asl = dem_asl[min(n - 1, max(0, int(round(hz * scale))))][min(n - 1, max(0, int(round(hx * scale))))]

    # Pass 1: Coastal bluff sharpening, beach terrace, breakwaters, forest-rim escarpments, pond, stream, pads
    for r in range(n):
        z = r * step
        for c in range(n):
            x = c * step
            h = out[r][c]
            shore_z = shore_z_by_col[c]
            dist_inland = z - shore_z

            # A. Sharp natural forest-rim escarpment (4.2 m drop over ~5 m right where backyard plots end)
            fdist = forest_dist[r][c]
            if fdist > 0 and dist_inland > 32.0 and road_buf_px[c, r] == 0 and bldg_px[c, r] == 0 and bldg_buf_px[c, r] == 0:
                rim_drop = 4.2 * _smoothstep(0.5, 5.5, float(fdist))
                hollow_factor = _smoothstep(158.0, 134.0, h)
                deep_drop = 3.2 * _smoothstep(6.0, 24.0, float(fdist)) * max(0.35, hollow_factor)
                h = max(KYIV_SEA_LEVEL_M + 1.5, h - rim_drop - deep_drop)

            # A2. Extra crisp ravine head drop along the SW forest rim (smoothly tapered!)
            if fdist > 0 and 95.0 <= x <= 260.0 and 740.0 <= z <= 965.0 and road_buf_px[c, r] == 0:
                tx = 1.0 - _smoothstep(200.0, 260.0, x)
                tz = _smoothstep(740.0, 790.0, z) * (1.0 - _smoothstep(895.0, 965.0, z))
                sw_drop = 2.6 * _smoothstep(1.0, 9.0, float(fdist)) * tx * tz
                h = max(KYIV_SEA_LEVEL_M + 1.5, h - sw_drop)

            # B. Specific 4.5 m gully drop right past the end of vul. Kniazia Sviatoslava (x~435..475, z~265..305)
            d_end = math.hypot((x - 455.0) / 26.0, (z - 280.0) / 20.0)
            if d_end < 1.35 and road_buf_px[c, r] == 0:
                h -= 4.5 * (1.0 - _smoothstep(0.30, 1.35, d_end))

            # C. Clean narrow Wild Beach terrace (0..18 m) transitioning steeply into real FABDEM bluffs (18..46 m)
            if dist_inland < 0.0:
                offshore = -dist_inland
                sea_t = _smoothstep(0.0, 75.0, offshore)
                h = 102.3 * (1.0 - sea_t) + 99.6 * sea_t
                water_mask[r][c] = 1
                # Watertight clay seabed offshore (`soil_mask = 4`) so water doesn't seep through sand;
                # keep sandy wading shallow strip (`soil_mask = 1`) near shoreline!
                soil_mask[r][c] = 1 if offshore < 8.0 else 4
                # Invisible constant-level spillway lip along outer 3 m of the map border
                # (Z <= 3 m, X <= 3 m, or X >= 1021 m) prevents Kyiv Sea from draining off the world edge!
                edge_dist = min(z, x, SITE_SIZE_M - x)
                if edge_dist < 4.5:
                    lip_w = 1.0 - _smoothstep(1.5, 4.5, edge_dist)
                    h = h * (1.0 - lip_w) + (KYIV_SEA_LEVEL_M + 0.15) * lip_w
                    soil_mask[r][c] = 4  # Watertight clay rim
            elif dist_inland < 46.0:
                beach_profile = 103.35 + 1.65 * _smoothstep(0.0, 16.0, dist_inland)
                blend_to_bluff = _smoothstep(15.0, 44.0, dist_inland)
                h = beach_profile * (1.0 - blend_to_bluff) + h * blend_to_bluff
                if dist_inland < 18.0 or beach_px[c, r] > 0:
                    soil_mask[r][c] = 1

            if beach_px[c, r] > 0 and dist_inland >= 0.0:
                soil_mask[r][c] = 1

            # D. Real OSM breakwaters & pier (+1.5 m above Kyiv Sea with sloped gravel apron)
            if bw_px[c, r] > 0:
                h = max(h, KYIV_SEA_LEVEL_M + 1.5)
                soil_mask[r][c] = 2  # Gravel (`materials[1]`)
                water_mask[r][c] = 0
            elif bw_outer_px[c, r] > 0 and dist_inland < 4.0:
                h = max(h, KYIV_SEA_LEVEL_M + 0.45)
                soil_mask[r][c] = 2  # Gravel apron
                water_mask[r][c] = 0

            # E. Real OSM ravine lake carving (watertight clay bed so pond holds water permanently)
            if pond_px is not None and pond_px[c, r] > 0:
                h = min(h, pond_water_asl - 2.3)
                water_mask[r][c] = 2
                soil_mask[r][c] = 4  # Watertight clay basin
            elif pond_rim_px is not None and pond_rim_px[c, r] > 0:
                h = min(h, pond_water_asl + 0.7)
                if soil_mask[r][c] == 0:
                    soil_mask[r][c] = 1

            # F. Crisp ravine stream gullies:
            #   - Outflow stream from the lake (OSM waterway=stream)
            #   - SW storm-runoff inflow creek from vul. Sviato-Pokrovska into the lake (clay-lined so water reaches lake)
            if stream_px[c, r] > 0 and water_mask[r][c] == 0:
                h -= 2.0
            if inflow_creek_px[c, r] > 0 and water_mask[r][c] == 0:
                h -= 1.6
                soil_mask[r][c] = 4  # Watertight clay creek bed so spring runoff flows cleanly into the lake

            # G. Isotropic multi-octave value noise (zero diagonal stripes!) for organic ground feel
            if water_mask[r][c] == 0 and road_buf_px[c, r] == 0 and bldg_px[c, r] == 0:
                micro = 0.65 * _value_noise2(x * 0.06, z * 0.06) + 0.35 * _value_noise2(x * 0.16 + 17.3, z * 0.16 - 9.1)
                amp = 0.55 if fdist > 0 else 0.18
                h += micro * amp

            # H. Flat pads: Forward Station (top of Sviatoslava) & Hauling Services Yard (SW yard)
            d_pad = math.hypot(x - sx, z - sz)
            if d_pad < 22.0:
                w_pad = 1.0 - _smoothstep(12.0, 22.0, d_pad)
                h = h * (1.0 - w_pad) + spawn_elev_asl * w_pad
                if d_pad < 13.0:
                    soil_mask[r][c] = 2

            d_yard = math.hypot((x - hx) / 22.0, (z - hz) / 30.0)
            if d_yard < 1.35 and fdist == 0:
                w_yard = 1.0 - _smoothstep(0.75, 1.35, d_yard)
                h = h * (1.0 - w_yard) + yard_elev_asl * w_yard
                if d_yard < 0.85:
                    soil_mask[r][c] = 2

            out[r][c] = h

    # Pass 2: Expose Novopetrivtsi quartz sand along steep bluffs & OSM cliffs
    for r in range(1, n - 1):
        for c in range(1, n - 1):
            if water_mask[r][c] != 0 or soil_mask[r][c] != 0:
                continue
            dz_dx = (out[r][c + 1] - out[r][c - 1]) / (2.0 * step)
            dz_dz = (out[r + 1][c] - out[r - 1][c]) / (2.0 * step)
            slope = math.hypot(dz_dx, dz_dz)
            if cliff_px[c, r] > 0 or (slope > 0.50 and 106.0 <= out[r][c] <= 152.0):
                soil_mask[r][c] = 1

    # Pass 3: Tight road pre-grading ONLY within +/- 3.5 m so steep ravine walls stay crisp
    road_profiles = []
    for rd in feats["roads"]:
        pts = rd["points"]
        elevs = [out[min(n - 1, max(0, int(round(pz * scale))))][min(n - 1, max(0, int(round(px * scale))))] for px, pz in pts]
        sm = [
            sum(elevs[max(0, i - 1) : min(len(elevs), i + 2)]) / len(elevs[max(0, i - 1) : min(len(elevs), i + 2)])
            for i in range(len(elevs))
        ]
        xs = [p[0] for p in pts]
        zs = [p[1] for p in pts]
        road_profiles.append((pts, sm, float(rd["width"]), min(xs) - 8.0, max(xs) + 8.0, min(zs) - 8.0, max(zs) + 8.0))

    for r in range(1, n - 1):
        z = r * step
        for c in range(1, n - 1):
            if water_mask[r][c] != 0:
                continue
            x = c * step
            for pts, v_elevs, width, x0, x1, z0, z1 in road_profiles:
                if x < x0 or x > x1 or z < z0 or z > z1:
                    continue
                best_d = 1e9
                target_h = out[r][c]
                for i in range(len(pts) - 1):
                    d, t = _dist_point_to_segment(x, z, pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1])
                    if d < best_d:
                        best_d = d
                        target_h = v_elevs[i] * (1.0 - t) + v_elevs[i + 1] * t
                half_w = width * 0.5 + 0.5
                if best_d < half_w + 3.0:
                    blend = 1.0 - _smoothstep(half_w, half_w + 3.0, best_d)
                    out[r][c] = out[r][c] * (1.0 - 0.55 * blend) + target_h * (0.55 * blend)

    # Build clean plantable forest mask (OSM forest minus roads, buildings, water, beaches, pads,
    # and the open horizon viewpoint clearing at the end of vul. Kniazia Sviatoslava!)
    plant_im = Image.new("L", (n, n), 0)
    ppx = plant_im.load()
    for r in range(n):
        z = r * step
        for c in range(n):
            x = c * step
            # Open grassy/panoramic viewpoint at the end of vul. Kniazia Sviatoslava overlooking Kyiv Sea
            in_horizon_viewpoint = math.hypot((x - 475.0) / 95.0, (z - 255.0) / 68.0) < 1.0
            if (
                forest_px[c, r] > 0
                and not in_horizon_viewpoint
                and water_mask[r][c] == 0
                and beach_px[c, r] == 0
                and road_buf_px[c, r] == 0
                and bldg_px[c, r] == 0
                and bldg_buf_px[c, r] == 0
                and (z - shore_z_by_col[c]) > 18.0
                and math.hypot(x - sx, z - sz) > 22.0
                and math.hypot(x - hx, z - hz) > 28.0
            ):
                ppx[c, r] = 255

    return out, soil_mask, water_mask, plant_im, pond_water_asl, spawn_elev_asl


def build_water_and_swamp_rows(
    shore_z_by_col: list[float],
    pond_poly: list[list[float]] | None,
    pond_center: tuple[float, float],
    pond_water_world_y: float,
    kyiv_sea_world_y: float,
) -> tuple[list[dict], list[dict]]:
    """Build exact world_Y `water_level` rows (Kyiv Sea + ravine lake) and a native
    `swamp` row around the ravine lake rim.
    """
    n = len(shore_z_by_col)
    water_rows: list[dict] = []

    # Dense overlapping circles spanning the entire Kyiv Reservoir strip (x = 30..994 m)
    for x_m in range(30, 1005, 80):
        col = min(n - 1, max(0, int(round(x_m * (n - 1) / SITE_SIZE_M))))
        sz = shore_z_by_col[col]
        if sz < 6.0:
            continue
        z_center = max(12.0, sz * 0.45)
        radius = max(55.0, min(95.0, sz * 0.90 + 24.0))
        water_rows.append(
            {
                "tool": "water_level",
                "x": float(x_m),
                "z": round(z_center, 1),
                "radius": round(radius, 1),
                "height": round(kyiv_sea_world_y, 2),
            }
        )

    # Ravine lake: cover both elongated lobes cleanly at exact world_Y
    if pond_poly:
        xs = [p[0] for p in pond_poly]
        zs = [p[1] for p in pond_poly]
        cx, cz = pond_center
        # SW lobe, center, NE lobe
        lobe_pts = [
            (min(xs) * 0.65 + cx * 0.35, max(zs) * 0.65 + cz * 0.35, 52.0),
            (cx, cz, 58.0),
            (max(xs) * 0.65 + cx * 0.35, min(zs) * 0.65 + cz * 0.35, 52.0),
        ]
    else:
        lobe_pts = [(pond_center[0], pond_center[1], 62.0)]

    for lx, lz, lrad in lobe_pts:
        water_rows.append(
            {
                "tool": "water_level",
                "x": round(lx, 1),
                "z": round(lz, 1),
                "radius": lrad,
                "height": round(pond_water_world_y, 2),
            }
        )

    swamp_rows = [
        {
            "tool": "swamp",
            "x": round(pond_center[0] - 12.0, 1),
            "z": round(pond_center[1] + 14.0, 1),
            "radius": 18.0,
            "height": round(pond_water_world_y - 0.8, 2),
        }
    ]

    # Gentle offshore springs keep Kyiv Sea topped up (Z=0 weir holds level at 18.15 m);
    # SW ravine head spring near vul. Sviato-Pokrovska flows down the clay creek into the lake!
    spring_rows = [
        {"tool": "spring", "x": 220.0, "z": 24.0, "radius": 8.0, "rate": 0.08},
        {"tool": "spring", "x": 540.0, "z": 28.0, "radius": 8.0, "rate": 0.08},
        {"tool": "spring", "x": 860.0, "z": 22.0, "radius": 8.0, "rate": 0.08},
        {"tool": "spring", "x": SW_INFLOW_CREEK_PTS[0][0], "z": SW_INFLOW_CREEK_PTS[0][1], "radius": 4.5, "rate": 0.05},
    ]
    return water_rows, swamp_rows, spring_rows


def build_forest_recipe_rows(plant_im: Image.Image) -> tuple[list[dict], list[dict]]:
    """Generate compact native `forest_floor` and `tree_brush` strokes inside the real
    OSM forest polygons (avoiding roads, beaches, lake, and backyards).
    """
    n = plant_im.width
    px = plant_im.load()
    step = SITE_SIZE_M / float(n - 1)

    # 3 strategic forest_floor centers inside the main wooded ravine & coastal bluffs
    floor_candidates = [(310.0, 690.0), (520.0, 490.0), (450.0, 200.0)]
    forest_floors = []
    for idx, (fx, fz) in enumerate(floor_candidates):
        ci = min(n - 1, max(0, int(round(fx / step))))
        ri = min(n - 1, max(0, int(round(fz / step))))
        if px[ci, ri] > 0:
            forest_floors.append({"x": fx, "z": fz, "seed": 1675701735 + idx * 1013})

    # Organic jittered tree_brush strokes (22 m spacing + jitter -> zero horizontal stripes!)
    tree_strokes: list[dict] = []
    seed = 561383554
    for row_i, z_base in enumerate(range(68, 972, 22)):
        cur_pts: list[list[float]] = []
        for col_i, x_base in enumerate(range(36, 992, 20)):
            jx = _hash2(col_i * 13 + 7, row_i * 29 + 3) * 6.5
            jz = _hash2(col_i * 31 + 11, row_i * 17 + 5) * 7.5
            x_m = min(1012.0, max(12.0, x_base + jx))
            z_m = min(1012.0, max(12.0, z_base + jz))
            ci = min(n - 1, max(0, int(round(x_m / step))))
            ri = min(n - 1, max(0, int(round(z_m / step))))
            if px[ci, ri] > 0:
                cur_pts.append([round(x_m, 1), round(z_m, 1), 0.0])
            else:
                if len(cur_pts) >= 2:
                    tree_strokes.append(
                        {
                            "x": cur_pts[0][0],
                            "z": cur_pts[0][1],
                            "radius": 14.5,
                            "seed": seed,
                            "points": cur_pts,
                        }
                    )
                    seed += 7919
                cur_pts = []
        if len(cur_pts) >= 2:
            tree_strokes.append(
                {
                    "x": cur_pts[0][0],
                    "z": cur_pts[0][1],
                    "radius": 14.5,
                    "seed": seed,
                    "points": cur_pts,
                }
            )
            seed += 7919

    # Add just 2 tiny sparse tree clusters on the outer lower flank of the Sviatoslava viewpoint
    tree_strokes.append({"x": 428.0, "z": 212.0, "radius": 7.0, "seed": 991001, "points": [[428.0, 212.0, 0.0], [436.0, 206.0, 0.0]]})
    tree_strokes.append({"x": 525.0, "z": 222.0, "radius": 7.0, "seed": 991002, "points": [[525.0, 222.0, 0.0], [533.0, 216.0, 0.0]]})

    return forest_floors, tree_strokes


def format_site_toml(
    profile: str,
    low_local_m: float,
    high_local_m: float,
    roads: list[dict],
    water_rows: list[dict],
    swamp_rows: list[dict],
    spring_rows: list[dict],
    forest_floors: list[dict],
    tree_strokes: list[dict],
    spawn_xz: tuple[float, float],
) -> str:
    sx, sz = spawn_xz
    lines = [
        f'name = "{SITE_NAME}"',
        "# Novi Petrivtsi (Ravine & Kyiv Sea) — v3.2: FABDEM v1.2 + OSM + sealed constant-level Kyiv Sea.",
        "# World Y = [field].height (10.0) + heightmap_Y.",
        "",
        "recipe = [",
        '  { tool = "site_set", kind = "weather", season = "summer", wetness = 0 },',
    ]

    if profile == "full":
        lines.append(
            f'  {{ tool = "heightmap", id = "row:0", at = [512, 512], sx = 1024, sz = 1024, '
            f'file = "{SITE_NAME}_height.png", low = {low_local_m:.2f}, high = {high_local_m:.2f} }},'
        )
        lines.append(
            '  { tool = "cover", id = "soil_mask", at = [512, 512], sx = 1024, sz = 1024, '
            'file = "soil_mask.png", thickness = 0.8, materials = ["sand", "gravel", "rock", "clay"] },'
        )

        # Roads (all asphalt streets use Dirt Town's valid `layers = "paved"`)
        marked_ids: list[str] = []
        for rd in roads:
            pts_str = ", ".join(f"[{p[0]:.1f}, {p[1]:.1f}]" for p in rd["points"])
            ditch_part = "" if rd.get("ditch") else "ditch = false, "
            lines.append(
                f'  {{ tool = "road", id = "{rd["id"]}", layers = "{rd["layers"]}", '
                f"grade = true, {ditch_part}width = {rd['width']:.1f}, "
                f"margin = {rd['margin']:.1f}, smooth = 16, firm = false, points = [{pts_str}] }},"
            )
            if rd["layers"] == "paved" and (
                "Святослава" in rd.get("name", "") or "Покровська" in rd.get("name", "") or rd.get("highway") == "primary"
            ):
                marked_ids.append(rd["id"])

        for rid in marked_ids:
            lines.append(f'  {{ tool = "road_markings", id = "{rid}", markings = "centre", group = "roads" }},')

        # Water (Kyiv Reservoir at world_Y = 18.0 m + Ravine Lake at exact world_Y)
        for wr in water_rows:
            lines.append(
                f'  {{ tool = "water_level", x = {wr["x"]:.1f}, z = {wr["z"]:.1f}, '
                f'radius = {wr["radius"]:.1f}, height = {wr["height"]:.2f} }},'
            )

        # Gentle springs (keep Kyiv Sea & ravine lake topped up; outer Z=0 lip acts as constant-level spillway)
        for sp in spring_rows:
            lines.append(
                f'  {{ tool = "spring", x = {sp["x"]:.1f}, z = {sp["z"]:.1f}, '
                f'radius = {sp["radius"]:.1f}, rate = {sp["rate"]:.2f} }},'
            )

        # Reedy swamp edge around ravine lake
        for sw in swamp_rows:
            lines.append(
                f'  {{ tool = "swamp", x = {sw["x"]:.1f}, z = {sw["z"]:.1f}, radius = {sw["radius"]:.1f}, '
                f'hardness = 0.5, height = {sw["height"]:.2f}, material = "topsoil", basin = 0.6, '
                f'shore = 1, bed = 0.5, density = 0.5, tussock_radius = 0.5, tussock_height = 0.45, '
                f'tussock_fraction = 0.06, sedge = "ditch", sedge_depth = 0.15, rim = "scrub", seed = 1845187044 }},'
            )

        # Native OSM forests (forest_floor with rise_height = 0.0 so it never cancels ravine drops!)
        for ff in forest_floors:
            lines.append(
                f'  {{ tool = "forest_floor", x = {ff["x"]:.1f}, z = {ff["z"]:.1f}, radius = 0, hardness = 0.5, '
                f'material = "duff", spacing = 7.3, vary = 0.35, scale = 10, octaves = 2, density = 0.6, '
                f'hummock_radius = 0.6, hummock_height = 0.25, hummock_fraction = 0.03, rise_height = 0.0, '
                f'rise_edge = 0.2, rise_shore = 4, rise_vary = 0.2, rise_scale = 2, road_fade = 6, topsoil = 0.6, '
                f'scrub = "scrub", scrub_on = 0.3, scrub_band = 0.5, heath = "heath", floor_on = 0.7, '
                f'floor_band = 0.3, rocks = 180, rock_half_min = 0.3, rock_half_max = 1.2, '
                f'rock_sink = [0.3, 0.9], rock_moss = [0.2, 0.6], seed = {ff["seed"]} }},'
            )

        for ts in tree_strokes:
            pts_str = ", ".join(f"[{p[0]:.1f}, {p[1]:.1f}, 0]" for p in ts["points"])
            lines.append(
                f'  {{ tool = "tree_brush", kinds = ["pine", "birch", "oak"], x = {ts["x"]:.1f}, '
                f'z = {ts["z"]:.1f}, radius = {ts["radius"]:.1f}, hardness = 0.5, strength = 0.55, '
                f'seed = {ts["seed"]}, points = [{pts_str}] }},'
            )

        # Hauling Services base near the SW start of vul. Kniazia Sviatoslava (from reference/novi_petrivtsi_v2)
        lines.extend(
            [
                '  { tool = "prop", name = "sign", x = 44.8, z = 870.4, yaw_deg = 0 },',
                '  { tool = "prop", name = "marker_post", x = 28.3, z = 868.0, yaw_deg = 0 },',
                '  { tool = "prop", name = "marker_post", x = 29.5, z = 867.4, yaw_deg = 146.8, lift = 0.76 },',
                '  { tool = "attachment", name = "tipper", x = 37.1, z = 878.9, yaw_deg = 106.8 },',
                '  { tool = "spawn", machine = "tipper", x = 44.3, z = 887.4, yaw_deg = 106.8 },',
                '  { tool = "machine", name = "feeder", x = 43.0, z = 893.3, yaw_deg = 103.4 },',
                '  { tool = "spawn", machine = "feeder", x = 49.0, z = 872.3, yaw_deg = -39.5 },',
                '  { tool = "machine", name = "hooklift", x = 57.3, z = 912.2, yaw_deg = 131.8 },',
                '  { tool = "spawn", machine = "hooklift", x = 45.9, z = 898.6, yaw_deg = 131.8 },',
            ]
        )

    lines.extend(
        [
            "]",
            "",
            "[site]",
            f"cells = {SITE_CELLS}",
            f"cell_size = {CELL_SIZE_M}",
            "base = 0.0",
            "# Subsurface stratigraphy ordered BOTTOM-TO-TOP (Novo-Petrivtsi Geological Section):",
            "layers = [",
            '  { material = "rock", thickness = 32.0, density = 1.0 },',
            '  { material = "sand", thickness = 14.0, density = 1.0 },',
            '  { material = "clay", thickness = 4.0, density = 1.0 },',
            '  { material = "dirt", thickness = 2.6, density = 1.0 },',
            '  { material = "topsoil", thickness = 0.4, density = 1.0 },',
            "]",
            "",
            "# heightmap adds onto [field].height -> world_Y = 10.0 + heightmap_Y",
            "[field]",
            "spacing = 10",
            f"height = {FIELD_BASE_HEIGHT_M:.1f}",
            "",
            "[avatar]",
            f"position = [{sx:.1f}, {sz + 6.0:.1f}]",
            "yaw = 45",
            "",
        ]
    )

    if profile == "full":
        lines.extend(
            [
                "[truck]",
                f"x = {sx - 6.0:.1f}",
                f"z = {sz - 4.0:.1f}",
                "yaw_deg = 80",
                'forward_station = "hitched"',
                "",
            ]
        )

    lines.extend(
        [
            "[[large_loader]]",
            f"x = {sx + 6.0:.1f}",
            f"z = {sz - 5.0:.1f}",
            "yaw_deg = 160",
            "",
            "[dozer]",
            f"x = {sx + 10.0:.1f}",
            f"z = {sz + 4.0:.1f}",
            "yaw_deg = 250",
            "",
        ]
    )
    return "\n".join(lines)


def _terrain_color(
    elev_asl: float,
    soil_code: int,
    water_code: int,
    is_forest: bool,
    shade: float,
) -> tuple[int, int, int]:
    if water_code == 1:
        depth = min(1.0, max(0.0, (KYIV_SEA_LEVEL_M - elev_asl) / 4.2))
        return (
            int(54 * (1 - depth) + 24 * depth),
            int(128 * (1 - depth) + 74 * depth),
            int(164 * (1 - depth) + 118 * depth),
        )
    if water_code == 2:
        return (44, 122, 138)

    if soil_code == 3:
        rgb = (138, 136, 132)
    elif soil_code == 2:
        rgb = (164, 155, 140)
    elif soil_code == 1:
        rgb = (218, 198, 152)
    elif is_forest:
        rgb = (64, 108, 58)
    else:
        t = min(1.0, max(0.0, (elev_asl - 104.0) / 58.0))
        rgb = (int(94 + 62 * t), int(124 + 40 * t), int(72 + 28 * t))

    frac5 = abs((elev_asl / 5.0) - round(elev_asl / 5.0))
    contour_mul = 0.85 if frac5 < 0.035 else 1.0
    k = shade * contour_mul
    return (
        min(255, max(0, int(rgb[0] * k))),
        min(255, max(0, int(rgb[1] * k))),
        min(255, max(0, int(rgb[2] * k))),
    )


def render_preview_jpg(
    out_path: pathlib.Path,
    dem_asl: list[list[float]],
    soil_mask: list[list[int]],
    water_mask: list[list[int]],
    plant_im: Image.Image,
    roads: list[dict],
    spawn_xz: tuple[float, float],
) -> None:
    cream = (239, 231, 208)
    canvas = Image.new("RGB", (1280, 720), cream)
    box_size = 720
    map_img = Image.new("RGB", (box_size, box_size))
    px = map_img.load()
    ppx = plant_im.load()

    n = len(dem_asl)
    step = SITE_SIZE_M / float(n - 1)
    for py in range(box_size):
        z_m = py * SITE_SIZE_M / float(box_size - 1)
        ri = min(n - 2, max(1, int(round(z_m / step))))
        for p_x in range(box_size):
            x_m = p_x * SITE_SIZE_M / float(box_size - 1)
            ci = min(n - 2, max(1, int(round(x_m / step))))
            dz_dx = (dem_asl[ri][ci + 1] - dem_asl[ri][ci - 1]) / (2.0 * step)
            dz_dz = (dem_asl[ri + 1][ci] - dem_asl[ri - 1][ci]) / (2.0 * step)
            nx, ny, nz = -dz_dx, 1.0, -dz_dz
            inv = 1.0 / math.sqrt(nx * nx + ny * ny + nz * nz)
            dot = (nx * -0.55 + ny * 0.68 + nz * -0.48) * inv
            shade = 0.58 + 0.60 * max(0.0, dot)
            px[p_x, py] = _terrain_color(
                dem_asl[ri][ci], soil_mask[ri][ci], water_mask[ri][ci], ppx[ci, ri] > 0, shade
            )

    draw = ImageDraw.Draw(map_img)
    scale = box_size / SITE_SIZE_M
    for rd in roads:
        pts_2d = [(p[0] * scale, p[1] * scale) for p in rd["points"]]
        if len(pts_2d) >= 2:
            if rd["layers"] == "paved":
                col = (72, 72, 74)
            elif rd["layers"] == "gravel":
                col = (188, 166, 132)
            else:
                col = (158, 124, 86)
            w_px = max(2, int(round(rd["width"] * scale * 0.75)))
            draw.line(pts_2d, fill=(36, 34, 32), width=w_px + 2)
            draw.line(pts_2d, fill=col, width=w_px)

    # Mark Forward Station (yellow/blue) and Hauling Yard (red/white)
    for (mx, mz), fill_c, out_c in (
        (spawn_xz, (245, 206, 22), (18, 92, 186)),
        (HAULING_YARD_CENTER_XZ, (226, 56, 48), (255, 255, 255)),
    ):
        draw.ellipse((mx * scale - 7, mz * scale - 7, mx * scale + 7, mz * scale + 7), fill=fill_c, outline=out_c, width=2)

    canvas.paste(map_img, (280, 0))
    canvas.save(out_path, "JPEG", quality=92, optimize=True)


def render_overview_jpg(
    out_path: pathlib.Path,
    dem_asl: list[list[float]],
    soil_mask: list[list[int]],
    water_mask: list[list[int]],
    plant_im: Image.Image,
) -> None:
    w_img, h_img = 1280, 720
    canvas = Image.new("RGB", (w_img, h_img))
    cpx = canvas.load()
    for y in range(h_img):
        t = y / float(h_img - 1)
        c = (int(172 + 40 * t), int(186 + 30 * t), int(202 + 16 * t))
        for x in range(w_img):
            cpx[x, y] = c

    draw = ImageDraw.Draw(canvas)
    n = len(dem_asl)
    step = SITE_SIZE_M / float(n - 1)
    ppx = plant_im.load()

    def proj(x_m: float, y_local: float, z_m: float) -> tuple[float, float]:
        u = x_m / SITE_SIZE_M - 0.5
        v = z_m / SITE_SIZE_M - 0.5
        sx = 640.0 + (u - v) * 470.0
        sy = 410.0 + (u + v) * 215.0 - y_local * 2.15
        return (sx, sy)

    sample_n = 160
    for ri_s in range(sample_n - 1):
        z0 = ri_s * SITE_SIZE_M / (sample_n - 1)
        z1 = (ri_s + 1) * SITE_SIZE_M / (sample_n - 1)
        r0 = min(n - 1, int(round(z0 / step)))
        r1 = min(n - 1, int(round(z1 / step)))
        for ci_s in range(sample_n - 1):
            x0 = ci_s * SITE_SIZE_M / (sample_n - 1)
            x1 = (ci_s + 1) * SITE_SIZE_M / (sample_n - 1)
            c0 = min(n - 1, int(round(x0 / step)))
            c1 = min(n - 1, int(round(x1 / step)))

            h00, h10, h11, h01 = dem_asl[r0][c0], dem_asl[r0][c1], dem_asl[r1][c1], dem_asl[r1][c0]
            y00 = max(0.0, h00 - ELEV_OFFSET_M) + FIELD_BASE_HEIGHT_M
            y10 = max(0.0, h10 - ELEV_OFFSET_M) + FIELD_BASE_HEIGHT_M
            y11 = max(0.0, h11 - ELEV_OFFSET_M) + FIELD_BASE_HEIGHT_M
            y01 = max(0.0, h01 - ELEV_OFFSET_M) + FIELD_BASE_HEIGHT_M

            dz_dx = (h10 - h00) / max(1.0, x1 - x0)
            dz_dz = (h01 - h00) / max(1.0, z1 - z0)
            nx, ny, nz = -dz_dx, 1.0, -dz_dz
            inv = 1.0 / math.sqrt(nx * nx + ny * ny + nz * nz)
            shade = 0.56 + 0.60 * max(0.0, (nx * -0.5 + ny * 0.72 + nz * -0.45) * inv)
            col = _terrain_color(h00, soil_mask[r0][c0], water_mask[r0][c0], ppx[c0, r0] > 0, shade)

            draw.polygon([proj(x0, y00, z0), proj(x1, y10, z0), proj(x1, y11, z1), proj(x0, y01, z1)], fill=col)

    strata_defs = [
        (0.0, 3.0, (166, 114, 72)),
        (3.0, 7.0, (148, 84, 62)),
        (7.0, 21.0, (216, 198, 154)),
        (21.0, 120.0, (132, 128, 120)),
    ]

    for ci_s in range(sample_n - 1):
        x0 = ci_s * SITE_SIZE_M / (sample_n - 1)
        x1 = (ci_s + 1) * SITE_SIZE_M / (sample_n - 1)
        c0 = min(n - 1, int(round(x0 / step)))
        c1 = min(n - 1, int(round(x1 / step)))
        top0 = max(2.0, dem_asl[n - 1][c0] - ELEV_OFFSET_M) + FIELD_BASE_HEIGHT_M
        top1 = max(2.0, dem_asl[n - 1][c1] - ELEV_OFFSET_M) + FIELD_BASE_HEIGHT_M
        for d_top, d_bot, rgb in strata_defs:
            ya0, yb0 = max(0.0, top0 - d_top), max(0.0, top0 - d_bot)
            ya1, yb1 = max(0.0, top1 - d_top), max(0.0, top1 - d_bot)
            if ya0 <= 0.01 and ya1 <= 0.01:
                continue
            scol = (int(rgb[0] * 0.90), int(rgb[1] * 0.90), int(rgb[2] * 0.90))
            draw.polygon(
                [proj(x0, ya0, SITE_SIZE_M), proj(x1, ya1, SITE_SIZE_M), proj(x1, yb1, SITE_SIZE_M), proj(x0, yb0, SITE_SIZE_M)],
                fill=scol,
            )

    for ri_s in range(sample_n - 1):
        z0 = ri_s * SITE_SIZE_M / (sample_n - 1)
        z1 = (ri_s + 1) * SITE_SIZE_M / (sample_n - 1)
        r0 = min(n - 1, int(round(z0 / step)))
        r1 = min(n - 1, int(round(z1 / step)))
        top0 = max(2.0, dem_asl[r0][n - 1] - ELEV_OFFSET_M) + FIELD_BASE_HEIGHT_M
        top1 = max(2.0, dem_asl[r1][n - 1] - ELEV_OFFSET_M) + FIELD_BASE_HEIGHT_M
        for d_top, d_bot, rgb in strata_defs:
            ya0, yb0 = max(0.0, top0 - d_top), max(0.0, top0 - d_bot)
            ya1, yb1 = max(0.0, top1 - d_top), max(0.0, top1 - d_bot)
            if ya0 <= 0.01 and ya1 <= 0.01:
                continue
            ecol = (int(rgb[0] * 0.72), int(rgb[1] * 0.72), int(rgb[2] * 0.72))
            draw.polygon(
                [proj(SITE_SIZE_M, ya0, z0), proj(SITE_SIZE_M, ya1, z1), proj(SITE_SIZE_M, yb1, z1), proj(SITE_SIZE_M, yb0, z0)],
                fill=ecol,
            )

    canvas.save(out_path, "JPEG", quality=92, optimize=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build v3 Novi Petrivtsi Dirt Town site from FABDEM + OSM.")
    parser.add_argument("--profile", choices=("full", "minimal"), default="full")
    parser.add_argument("--grid-res", type=int, default=1024)
    parser.add_argument("--no-water", action="store_true")
    parser.add_argument("--no-trees", action="store_true")
    args = parser.parse_args()

    root = pathlib.Path(__file__).resolve().parent.parent
    data_dir = root / "data"
    site_dir = root / "site" / SITE_NAME
    site_dir.mkdir(parents=True, exist_ok=True)

    bbox = SiteBBox()
    dem_asl, dem_source = load_real_dem(data_dir, args.grid_res)
    osm = json.loads((data_dir / "osm_features.json").read_text(encoding="utf-8"))

    shore_z_by_col = extract_kyiv_sea_shoreline_z(osm, args.grid_res)
    feats = extract_osm_features(osm, bbox)
    spawn_xz = bbox.wgs84_to_xz(*SPAWN_PAD_WGS84)

    print(
        f"Using real geodata (v3): DEM={dem_source}, roads={len(feats['roads'])}, "
        f"forests={len(feats['forest_polys'])}, breakwaters={len(feats['breakwater_polys'])}, "
        f"beaches={len(feats['beach_polys'])}, pond={'OSM' if feats['pond_poly'] else 'fallback'}"
    )

    refined_asl, soil_mask, water_mask, plant_im, pond_water_asl, spawn_elev_asl = fuse_dem_with_osm(
        dem_asl, shore_z_by_col, feats, spawn_xz
    )

    local_grid = [[max(0.0, v - ELEV_OFFSET_M) for v in row] for row in refined_asl]
    low_local = min(min(r) for r in local_grid)
    high_local = max(max(r) for r in local_grid)
    span_local = max(high_local - low_local, 1.0)

    # Exact world_Y for water_level & swamp: FIELD_BASE_HEIGHT_M + local_Y
    kyiv_sea_world_y = FIELD_BASE_HEIGHT_M + (KYIV_SEA_LEVEL_M - ELEV_OFFSET_M)
    pond_world_y = FIELD_BASE_HEIGHT_M + (pond_water_asl - ELEV_OFFSET_M)

    if args.profile == "full":
        rows_u16 = [
            [min(65535, max(0, int(round((v - low_local) / span_local * 65535.0)))) for v in r]
            for r in local_grid
        ]
        hmap_path = site_dir / f"{SITE_NAME}_height.png"
        write_png16_grayscale(hmap_path, args.grid_res, args.grid_res, rows_u16)

        mask_path = site_dir / "soil_mask.png"
        write_png8_grayscale(mask_path, args.grid_res, args.grid_res, soil_mask)
        print(
            f"Wrote {hmap_path.name} (16-bit {args.grid_res}x{args.grid_res}, "
            f"local [{low_local:.2f} .. {high_local:.2f}] m -> world_Y [{FIELD_BASE_HEIGHT_M + low_local:.2f} .. {FIELD_BASE_HEIGHT_M + high_local:.2f}] m)"
        )

    water_rows, swamp_rows, spring_rows = (
        ([], [], [])
        if args.no_water
        else build_water_and_swamp_rows(shore_z_by_col, feats["pond_poly"], feats["pond_center"], pond_world_y, kyiv_sea_world_y)
    )
    forest_floors, tree_strokes = ([], []) if args.no_trees else build_forest_recipe_rows(plant_im)

    toml_text = format_site_toml(
        args.profile,
        low_local,
        high_local,
        feats["roads"],
        water_rows,
        swamp_rows,
        spring_rows,
        forest_floors,
        tree_strokes,
        spawn_xz,
    )
    (site_dir / f"{SITE_NAME}.toml").write_text(toml_text, encoding="utf-8")

    render_preview_jpg(site_dir / f"{SITE_NAME}.preview.jpg", refined_asl, soil_mask, water_mask, plant_im, feats["roads"], spawn_xz)
    render_overview_jpg(site_dir / f"{SITE_NAME}.overview.jpg", refined_asl, soil_mask, water_mask, plant_im)

    build_info = {
        "site_name": SITE_NAME,
        "version": 3,
        "profile": args.profile,
        "dem_source": dem_source,
        "osm_loaded": True,
        "roads_count": len(feats["roads"]),
        "water_level_rows": len(water_rows),
        "forest_floor_rows": len(forest_floors),
        "tree_brush_rows": len(tree_strokes),
        "field_base_height_m": FIELD_BASE_HEIGHT_M,
        "local_low_m": round(low_local, 3),
        "local_high_m": round(high_local, 3),
        "kyiv_sea_world_y_m": round(kyiv_sea_world_y, 2),
        "ravine_pond_world_y_m": round(pond_world_y, 2),
        "spawn_xz_m": [round(spawn_xz[0], 1), round(spawn_xz[1], 1)],
        "hauling_yard_xz_m": [HAULING_YARD_CENTER_XZ[0], HAULING_YARD_CENTER_XZ[1]],
        "bbox": bbox.as_dict(),
    }
    (root / "site" / "build_manifest.json").write_text(
        json.dumps(build_info, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    total_bytes = sum(f.stat().st_size for f in site_dir.iterdir() if f.is_file())
    print(
        f"OK: Built v3 site '{SITE_NAME}' in {site_dir} "
        f"({total_bytes / (1024 * 1024):.2f} MB total, {len(feats['roads'])} roads, "
        f"{len(water_rows)} water_level, {len(tree_strokes)} tree_brush strokes)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
