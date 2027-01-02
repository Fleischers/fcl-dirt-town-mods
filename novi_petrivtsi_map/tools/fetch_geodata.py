#!/usr/bin/env python3
"""Downloads real geodata for the Novi Petrivtsi 1024x1024 m rotated Dirt Town site:
  1. Vector layers from OpenStreetMap via Overpass API (roads, serpentine track,
     ravine pond, Kyiv Reservoir water/coastline, breakwaters/groynes, cliffs, beaches, buildings).
  2. Real DEM elevations:
       - Default (zero API key): AWS Mapzen Terrarium elevation tiles (zoom 15,
         ~3.0 m/px at 50.63 N), decoded via (R*256 + G + B/256) - 32768.0 and
         bicubic-sampled directly onto the rotated 1024x1024 m local (x, z) grid.
       - Optional (`--opentopo-key <KEY>`): Copernicus GLO-30 (`COP30`) AAIGrid.
       - Optional (`--dem-file <PATH>`): offline local FABDEM / Copernicus GLO-30
         Esri ASCII Grid (`.asc`), SRTM (`.hgt`), or 16-bit `.png`.

Outputs clean projected data into `novi_petrivtsi_map/data/`:
  - `osm_features.json`
  - `dem_raw_16bit.png`
  - `dem_meta.json`
"""

from __future__ import annotations

import argparse
import io
import json
import math
import pathlib
import struct
import sys
import urllib.parse
import urllib.request
from PIL import Image

from bbox import DEFAULT_CENTER_LAT, DEFAULT_CENTER_LON, DEFAULT_ROTATION_DEG, SiteBBox
from png_utils import read_png_grayscale, write_png16_grayscale


USER_AGENT = "fcl-dirt-town-mods/1.1 (novi_petrivtsi_map geodata builder)"

OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]

TERRARIUM_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
FABDEM_COG_URL = (
    "https://huggingface.co/buckets/links-ads/fabdem/resolve/tiles/"
    "N50E030-N60E040_FABDEM_V1-2/N50E030_FABDEM_V1-2.tif"
)
OPENTOPO_URL = "https://portal.opentopography.org/API/globaldem"


def wgs84_to_tile_float(lat: float, lon: float, zoom: int) -> tuple[float, float]:
    n = float(1 << zoom)
    tx = (lon + 180.0) / 360.0 * n
    lat_rad = math.radians(lat)
    ty = (1.0 - math.asinh(math.tan(lat_rad)) / math.pi) * 0.5 * n
    return (tx, ty)


def _http_get(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _http_post(url: str, body: bytes, timeout: int = 60) -> bytes:
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "User-Agent": USER_AGENT,
            "Content-Type": "application/x-www-form-urlencoded; charset=utf-8",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


# ---------------------------------------------------------------------------
# 1. OpenStreetMap Overpass API fetcher & rotated local (x, z) projector
# ---------------------------------------------------------------------------
def build_overpass_query(bbox: SiteBBox, pad_deg: float = 0.0020) -> str:
    s = bbox.lat_min - pad_deg
    w = bbox.lon_min - pad_deg
    n = bbox.lat_max + pad_deg
    e = bbox.lon_max + pad_deg
    bb = f"{s:.6f},{w:.6f},{n:.6f},{e:.6f}"
    return f"""[out:json][timeout:45];
(
  way["highway"]({bb});
  way["natural"~"^(water|coastline|cliff|beach|sand|wood|scrub|wetland)$"]({bb});
  relation["natural"="water"]({bb});
  way["water"]({bb});
  way["waterway"]({bb});
  way["man_made"~"^(breakwater|groyne|pier|embankment|dyke)$"]({bb});
  way["landuse"~"^(reservoir|basin|forest)$"]({bb});
  way["building"]({bb});
  node["tourism"]({bb});
  way["tourism"]({bb});
  node["name"]({bb});
);
out body geom;
"""


def _extract_relation_rings(el: dict, bbox: SiteBBox) -> list[list[list[float]]]:
    """Assemble outer member ways of an OSM multipolygon relation into polylines/rings."""
    rings: list[list[list[float]]] = []
    for member in el.get("members", []):
        if member.get("role") == "inner":
            continue
        geom = member.get("geometry")
        if not geom or len(geom) < 2:
            continue
        pts = []
        for g in geom:
            x, z = bbox.wgs84_to_xz(g["lat"], g["lon"])
            pts.append([round(x, 2), round(z, 2)])
        rings.append(pts)
    return rings


def fetch_osm_features(bbox: SiteBBox) -> dict:
    query = build_overpass_query(bbox)
    payload = urllib.parse.urlencode({"data": query}).encode("utf-8")
    raw_json = None
    last_err = None
    for endpoint in OVERPASS_ENDPOINTS:
        try:
            print(f"Querying Overpass API: {endpoint} ...")
            data = _http_post(endpoint, payload, timeout=60)
            raw_json = json.loads(data.decode("utf-8"))
            break
        except Exception as exc:
            last_err = exc
            print(f"  WARN: {endpoint} failed ({type(exc).__name__}: {exc})")

    if raw_json is None:
        raise RuntimeError(f"All Overpass endpoints failed. Last error: {last_err}")

    roads = []
    water_polygons = []
    coastlines = []
    beaches = []
    breakwaters = []
    cliffs = []
    forests = []
    buildings = []
    pois = []

    for el in raw_json.get("elements", []):
        tags = el.get("tags", {})
        etype = el.get("type")

        if etype == "node" and "lat" in el and "lon" in el:
            x, z = bbox.wgs84_to_xz(el["lat"], el["lon"])
            if bbox.contains_xz(x, z, margin_m=-80.0):
                pois.append(
                    {
                        "osm_id": el["id"],
                        "name": tags.get("name", ""),
                        "tags": tags,
                        "x": round(x, 2),
                        "z": round(z, 2),
                    }
                )
            continue

        if etype == "relation":
            if tags.get("natural") == "water" or tags.get("landuse") == "reservoir":
                for ring in _extract_relation_rings(el, bbox):
                    water_polygons.append(
                        {
                            "osm_id": el["id"],
                            "name": tags.get("name", ""),
                            "tags": tags,
                            "points": ring,
                            "from_relation": True,
                        }
                    )
            continue

        geom = el.get("geometry")
        if not geom:
            continue
        pts = []
        for g in geom:
            x, z = bbox.wgs84_to_xz(g["lat"], g["lon"])
            pts.append([round(x, 2), round(z, 2)])
        if len(pts) < 2:
            continue

        entry = {
            "osm_id": el["id"],
            "name": tags.get("name", ""),
            "tags": tags,
            "points": pts,
        }

        if "highway" in tags:
            roads.append(entry)
        elif tags.get("man_made") in ("breakwater", "groyne", "pier", "dyke"):
            breakwaters.append(entry)
        elif tags.get("natural") in ("beach", "sand"):
            beaches.append(entry)
        elif tags.get("natural") == "coastline":
            coastlines.append(entry)
        elif tags.get("natural") == "water" or "water" in tags or "waterway" in tags or tags.get("landuse") in ("reservoir", "basin"):
            water_polygons.append(entry)
        elif tags.get("natural") == "cliff" or tags.get("man_made") == "embankment":
            cliffs.append(entry)
        elif tags.get("natural") in ("wood", "scrub") or tags.get("landuse") == "forest":
            forests.append(entry)
        elif "building" in tags:
            buildings.append(entry)

    summary = {
        "bbox": bbox.as_dict(),
        "counts": {
            "roads": len(roads),
            "water": len(water_polygons),
            "coastlines": len(coastlines),
            "beaches": len(beaches),
            "breakwaters": len(breakwaters),
            "cliffs": len(cliffs),
            "forests": len(forests),
            "buildings": len(buildings),
            "pois": len(pois),
        },
        "roads": roads,
        "water": water_polygons,
        "coastlines": coastlines,
        "beaches": beaches,
        "breakwaters": breakwaters,
        "cliffs": cliffs,
        "forests": forests,
        "buildings": buildings,
        "pois": pois,
    }
    print(f"OK: Downloaded OSM features: {summary['counts']}")
    return summary


# ---------------------------------------------------------------------------
# 2. DEM elevation fetchers (rotated sampling onto local x, z meter grid)
# ---------------------------------------------------------------------------
def _bicubic_weight(t: float) -> float:
    a = -0.5
    at = abs(t)
    if at <= 1.0:
        return (a + 2.0) * (at**3) - (a + 3.0) * (at**2) + 1.0
    if at < 2.0:
        return a * (at**3) - 5.0 * a * (at**2) + 8.0 * a * at - 4.0 * a
    return 0.0


def _sample_bicubic(grid: list[list[float]], gx: float, gy: float) -> float:
    h = len(grid)
    w = len(grid[0])
    ix = int(math.floor(gx))
    iy = int(math.floor(gy))
    fx = gx - ix
    fy = gy - iy
    wx = [_bicubic_weight(fx - (m - 1)) for m in range(4)]
    wy = [_bicubic_weight(fy - (n - 1)) for n in range(4)]
    val = 0.0
    wsum = 0.0
    for n in range(4):
        ry = min(max(iy + n - 1, 0), h - 1)
        row = grid[ry]
        wyn = wy[n]
        for m in range(4):
            rx = min(max(ix + m - 1, 0), w - 1)
            wt = wx[m] * wyn
            val += row[rx] * wt
            wsum += wt
    return val / wsum if wsum else grid[min(max(iy, 0), h - 1)][min(max(ix, 0), w - 1)]


def fetch_terrarium_dem(bbox: SiteBBox, grid_res: int = 1024, zoom: int = 15) -> tuple[list[list[float]], str]:
    """Fetch AWS Mapzen Terrarium elevation PNG tiles and bicubic-sample onto rotated local grid."""
    tx0_f, ty0_f = wgs84_to_tile_float(bbox.lat_max, bbox.lon_min, zoom)
    tx1_f, ty1_f = wgs84_to_tile_float(bbox.lat_min, bbox.lon_max, zoom)
    tx_min = max(0, int(math.floor(tx0_f)) - 1)
    tx_max = int(math.floor(tx1_f)) + 1
    ty_min = max(0, int(math.floor(ty0_f)) - 1)
    ty_max = int(math.floor(ty1_f)) + 1

    tiles_w = (tx_max - tx_min + 1) * 256
    tiles_h = (ty_max - ty_min + 1) * 256
    mosaic = [[0.0] * tiles_w for _ in range(tiles_h)]

    cache_dir = pathlib.Path(__file__).resolve().parent.parent / "data" / "tile_cache" / f"terrarium_z{zoom}"
    cache_dir.mkdir(parents=True, exist_ok=True)

    total_tiles = (tx_max - tx_min + 1) * (ty_max - ty_min + 1)
    print(f"Downloading/loading {total_tiles} AWS Terrarium DEM tiles (z={zoom}) ...")
    for ty in range(ty_min, ty_max + 1):
        for tx in range(tx_min, tx_max + 1):
            cpath = cache_dir / f"{tx}_{ty}.png"
            if cpath.exists():
                raw = cpath.read_bytes()
            else:
                url = TERRARIUM_URL.format(z=zoom, x=tx, y=ty)
                raw = _http_get(url, timeout=30)
                cpath.write_bytes(raw)
            im = Image.open(io.BytesIO(raw)).convert("RGB")
            px = im.load()
            ox = (tx - tx_min) * 256
            oy = (ty - ty_min) * 256
            for py in range(256):
                row = mosaic[oy + py]
                for p_x in range(256):
                    r, g, b = px[p_x, py]
                    val = (r * 256.0 + g + b / 256.0) - 32768.0
                    # Repair rare AWS Terrarium void/underflow spikes (< 98 m ASL in Kyiv Oblast)
                    row[ox + p_x] = float("nan") if val < 98.0 or val > 220.0 else val

    # Inpaint any NaN void pixels from valid 8-connected neighbors (multi-pass)
    for _ in range(8):
        changed = False
        for y in range(tiles_h):
            for x in range(tiles_w):
                if math.isnan(mosaic[y][x]):
                    acc = 0.0
                    cnt = 0
                    for dy in (-1, 0, 1):
                        ny = y + dy
                        if 0 <= ny < tiles_h:
                            for dx in (-1, 0, 1):
                                nx = x + dx
                                if 0 <= nx < tiles_w and not math.isnan(mosaic[ny][nx]):
                                    acc += mosaic[ny][nx]
                                    cnt += 1
                    if cnt > 0:
                        mosaic[y][x] = acc / cnt
                        changed = True
        if not changed:
            break
    for y in range(tiles_h):
        for x in range(tiles_w):
            if math.isnan(mosaic[y][x]):
                mosaic[y][x] = 103.0

    # Sample mosaic onto rotated local (x, z) meter grid via bicubic interpolation
    out_grid: list[list[float]] = []
    step_m = bbox.size_m / float(grid_res - 1)
    n_zoom = float(1 << zoom)
    inv_360_n = n_zoom / 360.0
    half_n = 0.5 * n_zoom
    inv_pi = 1.0 / math.pi

    for row_idx in range(grid_res):
        z_m = row_idx * step_m
        out_row = [0.0] * grid_res
        for col_idx in range(grid_res):
            x_m = col_idx * step_m
            lat, lon = bbox.xz_to_wgs84(x_m, z_m)
            tx_f = (lon + 180.0) * inv_360_n
            lat_rad = math.radians(lat)
            ty_f = (1.0 - math.asinh(math.tan(lat_rad)) * inv_pi) * half_n
            gx = (tx_f - tx_min) * 256.0 - 0.5
            gy = (ty_f - ty_min) * 256.0 - 0.5
            out_row[col_idx] = _sample_bicubic(mosaic, gx, gy)
        out_grid.append(out_row)

    return out_grid, f"aws_terrarium_z{zoom}"


def fetch_fabdem_dem(bbox: SiteBBox, grid_res: int = 1024) -> tuple[list[list[float]], str]:
    """Download/load FABDEM v1.2 bare-earth 30m GeoTIFF (forest & buildings removed
    from Copernicus GLO-30) and bicubic-sample onto the rotated local (x, z) meter grid.
    """
    cache_dir = pathlib.Path(__file__).resolve().parent.parent / "data" / "tile_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    tif_path = cache_dir / "N50E030_FABDEM_V1-2.tif"

    if not tif_path.exists():
        print(f"Downloading FABDEM v1.2 bare-earth GeoTIFF ({tif_path.name}) ...")
        raw = _http_get(FABDEM_COG_URL, timeout=120)
        tif_path.write_bytes(raw)
        print(f"  Cached {tif_path.name} ({len(raw) / (1024 * 1024):.1f} MB)")
    else:
        print(f"Loading cached FABDEM v1.2 GeoTIFF ({tif_path.name}) ...")

    im = Image.open(tif_path)
    tags = im.tag_v2
    # GeoTIFF tags: 33550 = ModelPixelScaleTag (dx, dy, dz), 33922 = ModelTiepointTag (i, j, k, x, y, z)
    scale = tags.get(33550)
    tie = tags.get(33922)
    if not scale or not tie:
        raise RuntimeError(f"FABDEM GeoTIFF missing georeference tags (33550/33922): {list(tags.keys())}")
    dx = float(scale[0])
    dy = float(scale[1])
    lon_origin = float(tie[3]) - float(tie[0]) * dx
    lat_origin = float(tie[4]) + float(tie[1]) * dy  # top edge latitude

    # Crop only the small sub-window around our rotated bbox (+6 px margin) for speed
    c0 = max(0, int(math.floor((bbox.lon_min - lon_origin) / dx)) - 6)
    c1 = min(im.width - 1, int(math.ceil((bbox.lon_max - lon_origin) / dx)) + 6)
    r0 = max(0, int(math.floor((lat_origin - bbox.lat_max) / dy)) - 6)
    r1 = min(im.height - 1, int(math.ceil((lat_origin - bbox.lat_min) / dy)) + 6)

    crop = im.crop((c0, r0, c1 + 1, r1 + 1))
    cw, ch = crop.size
    px = crop.load()
    sub = [[103.0 if (math.isnan(float(px[cx, ry])) or float(px[cx, ry]) < 80.0) else float(px[cx, ry]) for cx in range(cw)] for ry in range(ch)]

    lon0 = lon_origin + (c0 + 0.5) * dx
    lat0 = lat_origin - (r0 + 0.5) * dy

    out_grid: list[list[float]] = []
    step_m = bbox.size_m / float(grid_res - 1)
    for row_idx in range(grid_res):
        z_m = row_idx * step_m
        out_row = [0.0] * grid_res
        for col_idx in range(grid_res):
            x_m = col_idx * step_m
            lat, lon = bbox.xz_to_wgs84(x_m, z_m)
            gx = (lon - lon0) / dx
            gy = (lat0 - lat) / dy
            out_row[col_idx] = _sample_bicubic(sub, gx, gy)
        out_grid.append(out_row)

    return out_grid, "fabdem_v1.2_bare_earth"


def parse_esri_asc_dem(text: str, bbox: SiteBBox, grid_res: int) -> list[list[float]]:
    """Parse Esri AAIGrid (.asc) DEM and sample onto rotated local (x, z) meter grid."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    hdr: dict[str, float] = {}
    data_start = 0
    for idx, ln in enumerate(lines):
        parts = ln.split()
        if len(parts) == 2 and parts[0].lower() in (
            "ncols",
            "nrows",
            "xllcorner",
            "yllcorner",
            "xllcenter",
            "yllcenter",
            "cellsize",
            "dx",
            "dy",
            "nodata_value",
        ):
            hdr[parts[0].lower()] = float(parts[1])
            data_start = idx + 1
        else:
            break

    ncols = int(hdr["ncols"])
    nrows = int(hdr["nrows"])
    dx = hdr.get("dx", hdr.get("cellsize", 0.0002777778))
    dy = hdr.get("dy", hdr.get("cellsize", 0.0002777778))
    nodata = hdr.get("nodata_value", -9999.0)
    lon0 = hdr["xllcenter"] if "xllcenter" in hdr else hdr["xllcorner"] + 0.5 * dx
    lat_bot = hdr["yllcenter"] if "yllcenter" in hdr else hdr["yllcorner"] + 0.5 * dy
    lat_top = lat_bot + (nrows - 1) * dy

    vals: list[float] = []
    for ln in lines[data_start:]:
        for tok in ln.split():
            v = float(tok)
            vals.append(103.0 if abs(v - nodata) < 1e-3 else v)
    if len(vals) < ncols * nrows:
        raise ValueError(f"AAIGrid truncated: expected {ncols * nrows} cells, got {len(vals)}")

    src = [vals[r * ncols : (r + 1) * ncols] for r in range(nrows)]
    out_grid: list[list[float]] = []
    step_m = bbox.size_m / float(grid_res - 1)
    for row_idx in range(grid_res):
        z_m = row_idx * step_m
        out_row = [0.0] * grid_res
        for col_idx in range(grid_res):
            x_m = col_idx * step_m
            lat, lon = bbox.xz_to_wgs84(x_m, z_m)
            gx = (lon - lon0) / dx
            gy = (lat_top - lat) / dy
            out_row[col_idx] = _sample_bicubic(src, gx, gy)
        out_grid.append(out_row)
    return out_grid


def fetch_opentopo_cop30(bbox: SiteBBox, api_key: str, grid_res: int) -> tuple[list[list[float]], str]:
    params = urllib.parse.urlencode(
        {
            "demtype": "COP30",
            "south": f"{bbox.lat_min - 0.003:.6f}",
            "north": f"{bbox.lat_max + 0.003:.6f}",
            "west": f"{bbox.lon_min - 0.005:.6f}",
            "east": f"{bbox.lon_max + 0.005:.6f}",
            "outputFormat": "AAIGrid",
            "API_Key": api_key,
        }
    )
    url = f"{OPENTOPO_URL}?{params}"
    print("Downloading Copernicus GLO-30 (COP30) AAIGrid from OpenTopography ...")
    raw = _http_get(url, timeout=60).decode("utf-8")
    return parse_esri_asc_dem(raw, bbox, grid_res), "opentopography_cop30"


def load_local_dem_file(
    dem_path: pathlib.Path, bbox: SiteBBox, grid_res: int, png_low: float, png_high: float
) -> tuple[list[list[float]], str]:
    suffix = dem_path.suffix.lower()
    if suffix == ".asc":
        return parse_esri_asc_dem(dem_path.read_text(encoding="utf-8"), bbox, grid_res), f"local_asc:{dem_path.name}"
    if suffix == ".hgt":
        raw = dem_path.read_bytes()
        n = int(round(math.sqrt(len(raw) // 2)))
        if n * n * 2 != len(raw):
            raise ValueError(f"Unrecognized SRTM .hgt file size {len(raw)}")
        stem = dem_path.stem.upper()
        lat_base = float(int(stem[1:3])) * (1.0 if stem[0] == "N" else -1.0)
        lon_base = float(int(stem[4:7])) * (1.0 if stem[3] == "E" else -1.0)
        step_deg = 1.0 / float(n - 1)
        c0 = max(0, int((bbox.lon_min - lon_base) / step_deg) - 4)
        c1 = min(n - 1, int((bbox.lon_max - lon_base) / step_deg) + 4)
        r0 = max(0, int((lat_base + 1.0 - bbox.lat_max) / step_deg) - 4)
        r1 = min(n - 1, int((lat_base + 1.0 - bbox.lat_min) / step_deg) + 4)
        sub: list[list[float]] = []
        for r in range(r0, r1 + 1):
            vals = struct.unpack_from(f">{c1 - c0 + 1}h", raw, (r * n + c0) * 2)
            sub.append([103.0 if v < -1000 else float(v) for v in vals])
        lat_top = (lat_base + 1.0) - r0 * step_deg
        lon0 = lon_base + c0 * step_deg
        out_grid: list[list[float]] = []
        step_m = bbox.size_m / float(grid_res - 1)
        for row_idx in range(grid_res):
            z_m = row_idx * step_m
            out_row = [0.0] * grid_res
            for col_idx in range(grid_res):
                x_m = col_idx * step_m
                lat, lon = bbox.xz_to_wgs84(x_m, z_m)
                gx = (lon - lon0) / step_deg
                gy = (lat_top - lat) / step_deg
                out_row[col_idx] = _sample_bicubic(sub, gx, gy)
            out_grid.append(out_row)
        return out_grid, f"local_hgt:{dem_path.name}"
    if suffix == ".png":
        w, h, bits, rows = read_png_grayscale(dem_path)
        max_v = float((1 << bits) - 1)
        src = [[png_low + (v / max_v) * (png_high - png_low) for v in r] for r in rows]
        out_grid = []
        for row_idx in range(grid_res):
            gy = row_idx * (h - 1) / float(grid_res - 1)
            out_row = [0.0] * grid_res
            for col_idx in range(grid_res):
                gx = col_idx * (w - 1) / float(grid_res - 1)
                out_row[col_idx] = _sample_bicubic(src, gx, gy)
            out_grid.append(out_row)
        return out_grid, f"local_png:{dem_path.name}"

    raise ValueError(f"Unsupported local DEM format '{suffix}' (expected .asc, .hgt, or .png)")


def save_dem_artifacts(data_dir: pathlib.Path, bbox: SiteBBox, grid_m: list[list[float]], source_name: str) -> None:
    h = len(grid_m)
    w = len(grid_m[0])
    min_e = min(min(r) for r in grid_m)
    max_e = max(max(r) for r in grid_m)
    span = max(max_e - min_e, 1.0)
    rows_u16 = [
        [min(65535, max(0, int(round((v - min_e) / span * 65535.0)))) for v in r]
        for r in grid_m
    ]
    png_path = data_dir / "dem_raw_16bit.png"
    write_png16_grayscale(png_path, w, h, rows_u16)

    meta = {
        "source": source_name,
        "width": w,
        "height": h,
        "min_elevation_asl_m": round(min_e, 3),
        "max_elevation_asl_m": round(max_e, 3),
        "bbox": bbox.as_dict(),
    }
    meta_path = data_dir / "dem_meta.json"
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        f"OK: Saved DEM {png_path.name} ({w}x{h} 16-bit, ASL [{min_e:.2f} .. {max_e:.2f}] m, source={source_name})"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch OSM + DEM geodata for rotated Novi Petrivtsi Dirt Town site.")
    parser.add_argument("--center-lat", type=float, default=DEFAULT_CENTER_LAT)
    parser.add_argument("--center-lon", type=float, default=DEFAULT_CENTER_LON)
    parser.add_argument("--rotate", type=float, default=DEFAULT_ROTATION_DEG)
    parser.add_argument("--grid-res", type=int, default=1024, help="Output DEM raster size (default 1024 = 1.0 m/px)")
    parser.add_argument("--dem-source", choices=("fabdem", "terrarium"), default="fabdem", help="Default DEM source")
    parser.add_argument("--dem-file", type=pathlib.Path, default=None, help="Optional offline DEM (.asc/.hgt/.png)")
    parser.add_argument("--dem-low", type=float, default=95.0, help="Min ASL elevation if --dem-file is a .png")
    parser.add_argument("--dem-high", type=float, default=175.0, help="Max ASL elevation if --dem-file is a .png")
    parser.add_argument("--opentopo-key", type=str, default="", help="Optional OpenTopography API key for COP30")
    parser.add_argument("--skip-osm", action="store_true", help="Skip Overpass API vector fetch")
    parser.add_argument("--skip-dem", action="store_true", help="Skip DEM elevation fetch")
    args = parser.parse_args()

    root = pathlib.Path(__file__).resolve().parent.parent
    data_dir = root / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    bbox = SiteBBox(center_lat=args.center_lat, center_lon=args.center_lon, rotation_deg=args.rotate)

    errors = []
    if not args.skip_osm:
        try:
            osm = fetch_osm_features(bbox)
            osm_path = data_dir / "osm_features.json"
            osm_path.write_text(json.dumps(osm, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"OK: Wrote {osm_path}")
        except Exception as exc:
            errors.append(f"OSM Overpass fetch failed: {exc}")
            print(f"ERROR: {errors[-1]}", file=sys.stderr)

    if not args.skip_dem:
        try:
            if args.dem_file is not None:
                grid_m, src_name = load_local_dem_file(
                    args.dem_file, bbox, args.grid_res, args.dem_low, args.dem_high
                )
            elif args.opentopo_key:
                grid_m, src_name = fetch_opentopo_cop30(bbox, args.opentopo_key, args.grid_res)
            elif args.dem_source == "fabdem":
                grid_m, src_name = fetch_fabdem_dem(bbox, grid_res=args.grid_res)
            else:
                grid_m, src_name = fetch_terrarium_dem(bbox, grid_res=args.grid_res, zoom=15)
            save_dem_artifacts(data_dir, bbox, grid_m, src_name)
        except Exception as exc:
            errors.append(f"DEM fetch failed: {exc}")
            print(f"ERROR: {errors[-1]}", file=sys.stderr)

    if errors:
        print(
            "\nGeodata download could not complete (internet access is required for live Overpass / Terrarium).\n"
            "Run this command from a normal terminal with internet access:\n"
            "  python novi_petrivtsi_map/tools/fetch_geodata.py\n"
            "  python novi_petrivtsi_map/tools/build_site.py",
            file=sys.stderr,
        )
        return 1

    print("\nOK: All Novi Petrivtsi geodata ready in novi_petrivtsi_map/data/.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
