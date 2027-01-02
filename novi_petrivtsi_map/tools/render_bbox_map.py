#!/usr/bin/env python3
"""Render a visual verification map (Esri Satellite + OpenStreetMap) showing
the exact 1024 x 1024 m Dirt Town bounding box (supports arbitrary rotation).

Rotation convention (`--rotate DEG`):
  Positive degrees rotate the map square COUNTER-CLOCKWISE relative to North
  (i.e. +40 deg puts the NW-SE Kyiv Sea shoreline horizontally along the TOP
  edge of the in-game map, and Sviato-Pokrovska St. along the BOTTOM edge).

Usage:
    python novi_petrivtsi_map/tools/render_bbox_map.py --lat 50.6311 --lon 30.4485 --rotate 40
"""

from __future__ import annotations

import argparse
import io
import math
import pathlib
import sys
import urllib.request

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import bbox as bbox_mod  # noqa: E402

TILE_SIZE = 256
USER_AGENT = "DirtTownNoviPetrivtsiMapTool/1.0 (https://github.com/fleischers)"
CACHE_DIR = pathlib.Path(__file__).resolve().parent.parent / "data" / "tile_cache"


def latlon_to_tile_float(lat: float, lon: float, zoom: int) -> tuple[float, float]:
    n = 2.0 ** zoom
    x = (lon + 180.0) / 360.0 * n
    lat_rad = math.radians(lat)
    y = (1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n
    return x, y


def fetch_tile(layer_name: str, url: str, zoom: int, tx: int, ty: int) -> Image.Image:
    cache_path = CACHE_DIR / layer_name / f"{zoom}_{tx}_{ty}.img"
    if cache_path.exists():
        return Image.open(cache_path).convert("RGB")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = resp.read()
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_bytes(data)
    return Image.open(io.BytesIO(data)).convert("RGB")


def stitch_layer(
    layer_name: str,
    url_template: str,
    lat_min: float,
    lat_max: float,
    lon_min: float,
    lon_max: float,
    zoom: int,
) -> tuple[Image.Image, float, float]:
    tx0, ty0 = latlon_to_tile_float(lat_max, lon_min, zoom)
    tx1, ty1 = latlon_to_tile_float(lat_min, lon_max, zoom)

    ix0, ix1 = math.floor(tx0), math.floor(tx1)
    iy0, iy1 = math.floor(ty0), math.floor(ty1)

    w = (ix1 - ix0 + 1) * TILE_SIZE
    h = (iy1 - iy0 + 1) * TILE_SIZE
    canvas = Image.new("RGB", (w, h), (30, 30, 30))

    for ty in range(iy0, iy1 + 1):
        for tx in range(ix0, ix1 + 1):
            url = url_template.format(z=zoom, x=tx, y=ty)
            tile = fetch_tile(layer_name, url, zoom, tx, ty)
            canvas.paste(tile, ((tx - ix0) * TILE_SIZE, (ty - iy0) * TILE_SIZE))

    left = int(round((tx0 - ix0) * TILE_SIZE))
    top = int(round((ty0 - iy0) * TILE_SIZE))
    right = int(round((tx1 - ix0) * TILE_SIZE))
    bottom = int(round((ty1 - iy0) * TILE_SIZE))
    cropped = canvas.crop((left, top, right, bottom))
    return cropped, tx0 * TILE_SIZE, ty0 * TILE_SIZE


def load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/DejaVuSans.ttf",
    ]
    for path in candidates:
        if pathlib.Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def draw_label(
    draw: ImageDraw.ImageDraw,
    xy: tuple[float, float],
    text: str,
    font: ImageFont.ImageFont,
    fg: tuple[int, int, int] = (255, 255, 255),
    bg: tuple[int, int, int] = (18, 22, 28),
    pad: int = 5,
) -> None:
    x, y = xy
    tb = draw.textbbox((x, y), text, font=font)
    draw.rectangle((tb[0] - pad, tb[1] - pad, tb[2] + pad, tb[3] + pad), fill=bg)
    draw.text((x, y), text, fill=fg, font=font)


def local_xz_to_latlon_rotated(
    box: bbox_mod.SiteBBox,
    x_m: float,
    z_m: float,
    rotate_deg: float,
) -> tuple[float, float]:
    """Map Dirt Town local (x, z) meters -> WGS84 (lat, lon) with CCW rotation.

    When rotate_deg > 0 (e.g. +40 deg):
      - The square's TOP edge (z=0, x: 0->1024) runs NW -> SE (aligned with Kyiv Sea shore).
      - Local +X goes East-South-East; local +Z goes South-South-West.
    """
    half = box.size_m * 0.5
    dx = x_m - half  # right on screen
    dz = z_m - half  # down on screen
    rad = math.radians(rotate_deg)
    c, s = math.cos(rad), math.sin(rad)
    # Screen/map rotation by +rotate_deg CCW means in-game axes rotate CW on the North-up map
    east_m = dx * c - dz * s
    south_m = dx * s + dz * c
    lon = box.center_lon + east_m / box.meters_per_deg_lon
    lat = box.center_lat - south_m / box.meters_per_deg_lat
    return lat, lon


def annotate_panel(
    img: Image.Image,
    origin_px: float,
    origin_py: float,
    zoom: int,
    box: bbox_mod.SiteBBox,
    rotate_deg: float,
    title: str,
    border_color: tuple[int, int, int],
) -> Image.Image:
    out = img.copy().convert("RGBA")
    w, h = out.size
    font_title = load_font(22)
    font_med = load_font(15)
    font_small = load_font(13)

    def xz_to_px(x_m: float, z_m: float) -> tuple[float, float]:
        lat, lon = local_xz_to_latlon_rotated(box, x_m, z_m, rotate_deg)
        tx, ty = latlon_to_tile_float(lat, lon, zoom)
        return tx * TILE_SIZE - origin_px, ty * TILE_SIZE - origin_py

    corners = [
        xz_to_px(0.0, 0.0),
        xz_to_px(box.size_m, 0.0),
        xz_to_px(box.size_m, box.size_m),
        xz_to_px(0.0, box.size_m),
    ]
    cx, cy = xz_to_px(box.size_m * 0.5, box.size_m * 0.5)

    # Shade outside the rotated polygon
    mask = Image.new("L", (w, h), 95)
    ImageDraw.Draw(mask).polygon(corners, fill=0)
    dark = Image.new("RGBA", (w, h), (0, 0, 0, 255))
    dark.putalpha(mask)
    out = Image.alpha_composite(out, dark)

    draw = ImageDraw.Draw(out, "RGBA")

    # 256 m internal grid
    for step_m in (256.0, 512.0, 768.0):
        p0 = xz_to_px(step_m, 0.0)
        p1 = xz_to_px(step_m, box.size_m)
        draw.line([p0, p1], fill=(*border_color, 130), width=1)
        q0 = xz_to_px(0.0, step_m)
        q1 = xz_to_px(box.size_m, step_m)
        draw.line([q0, q1], fill=(*border_color, 130), width=1)

    # Main 1024x1024 m rotated border (dark halo + bright border)
    poly_closed = corners + [corners[0]]
    draw.line(poly_closed, fill=(0, 0, 0, 230), width=7, joint="curve")
    draw.line(poly_closed, fill=(*border_color, 255), width=3, joint="curve")

    # Highlight TOP edge (in-game Z=0, shore edge) with a subtle cyan tick
    draw.line([corners[0], corners[1]], fill=(60, 230, 255, 255), width=4)

    # Edge labels
    top_mid = xz_to_px(box.size_m * 0.5, 0.0)
    bot_mid = xz_to_px(box.size_m * 0.5, box.size_m)
    draw_label(draw, (top_mid[0] - 58, top_mid[1] - 28), "TOP EDGE (Z=0)", font_small, fg=(150, 245, 255))
    draw_label(draw, (bot_mid[0] - 72, bot_mid[1] + 8), "BOTTOM (Z=1024)", font_small, fg=(255, 230, 150))

    # Center crosshair
    r = 14
    draw.line([(cx - r, cy), (cx + r, cy)], fill=(0, 0, 0, 230), width=5)
    draw.line([(cx, cy - r), (cx, cy + r)], fill=(0, 0, 0, 230), width=5)
    draw.line([(cx - r, cy), (cx + r, cy)], fill=(*border_color, 255), width=2)
    draw.line([(cx, cy - r), (cx, cy + r)], fill=(*border_color, 255), width=2)
    draw.ellipse((cx - 5, cy - 5, cx + 5, cy + 5), fill=(*border_color, 255), outline=(0, 0, 0, 255), width=2)
    draw_label(
        draw,
        (cx + 12, cy - 12),
        f"Center: {box.center_lat:.5f}, {box.center_lon:.5f} | rot={rotate_deg:+.0f} deg",
        font_small,
    )

    draw_label(draw, (14, 12), title, font_title, fg=(255, 255, 255), bg=(15, 20, 28), pad=8)
    draw_label(
        draw,
        (14, h - 34),
        f"Square = 1024 x 1024 m (1:1 scale, rotated {rotate_deg:+.1f} deg CCW)",
        font_med,
        fg=(255, 240, 180),
        bg=(15, 20, 28),
        pad=6,
    )
    return out.convert("RGB")


def main() -> None:
    parser = argparse.ArgumentParser(description="Render 1024x1024 m Novi Petrivtsi bbox on satellite & OSM.")
    parser.add_argument("--lat", type=float, default=bbox_mod.DEFAULT_CENTER_LAT)
    parser.add_argument("--lon", type=float, default=bbox_mod.DEFAULT_CENTER_LON)
    parser.add_argument("--rotate", type=float, default=0.0, help="CCW rotation in degrees (e.g. 40).")
    parser.add_argument("--zoom", type=int, default=16)
    parser.add_argument(
        "--out",
        type=pathlib.Path,
        default=pathlib.Path(__file__).resolve().parent.parent / "bbox_map.png",
    )
    args = parser.parse_args()

    box = bbox_mod.SiteBBox(center_lat=args.lat, center_lon=args.lon)
    pad_lat = box.half_span_lat * 0.90
    pad_lon = box.half_span_lon * 0.90
    lat_min = box.lat_min - pad_lat
    lat_max = box.lat_max + pad_lat
    lon_min = box.lon_min - pad_lon
    lon_max = box.lon_max + pad_lon

    print("Fetching Esri World Imagery satellite tiles...")
    sat_img, px0, py0 = stitch_layer(
        "esri_sat",
        "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        lat_min,
        lat_max,
        lon_min,
        lon_max,
        args.zoom,
    )
    print("Fetching OpenStreetMap tiles...")
    osm_img, px1, py1 = stitch_layer(
        "osm",
        "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        lat_min,
        lat_max,
        lon_min,
        lon_max,
        args.zoom,
    )

    sat_panel = annotate_panel(
        sat_img, px0, py0, args.zoom, box, args.rotate,
        f"Satellite (Esri) — 1024x1024 m (rot {args.rotate:+.0f}°)",
        border_color=(255, 220, 40),
    )
    osm_panel = annotate_panel(
        osm_img, px1, py1, args.zoom, box, args.rotate,
        f"OpenStreetMap — 1024x1024 m (rot {args.rotate:+.0f}°)",
        border_color=(235, 50, 40),
    )

    gap = 16
    combined = Image.new("RGB", (sat_panel.width + osm_panel.width + gap, max(sat_panel.height, osm_panel.height)), (20, 24, 30))
    combined.paste(sat_panel, (0, 0))
    combined.paste(osm_panel, (sat_panel.width + gap, 0))

    args.out.parent.mkdir(parents=True, exist_ok=True)
    combined.save(args.out, format="PNG")
    print(f"Saved: {args.out} ({combined.width}x{combined.height})")


if __name__ == "__main__":
    main()
