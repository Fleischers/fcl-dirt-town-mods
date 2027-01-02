#!/usr/bin/env python3
"""Validates `novi_petrivtsi_map/site/novi_petrivtsi/` against the Dirt Town
0.2.0 site format (`reference/test_site` conventions):
  1. Python scripts in `tools/` compile cleanly (`py_compile`).
  2. Bounding box contains all 11 Novi Petrivtsi landmarks with >= 40 m margin.
  3. `<site>.toml` parses cleanly via `tomllib` and obeys grid, material-count
     (<= 16 materials), coordinate-bounds, and recipe schema rules.
  4. Referenced 16-bit heightmap PNG (`bit_depth=16, color_type=0`) and 8-bit
     1-based cover masks (`bit_depth=8, color_type=0`) have valid headers & indices.
  5. `<site>.overview.jpg` and `<site>.preview.jpg` exist, are 1280x720 RGB JPEGs,
     and each is < 1 MB.
  6. Total site folder size is strictly < 16 MB (Dirt Town co-op hosting limit).
"""

from __future__ import annotations

import pathlib
import py_compile
import tomllib
from PIL import Image

from bbox import SITE_NAME, verify_landmarks
from png_utils import inspect_png_ihdr, read_png_grayscale


MAX_COOP_SITE_BYTES = 16 * 1024 * 1024  # 16 MB co-op hosting threshold
MAX_THUMBNAIL_BYTES = 1 * 1024 * 1024   # 1 MB thumbnail guideline
MAX_ACTIVE_MATERIALS = 16               # Dirt Town engine hard material limit

KNOWN_MATERIALS = {
    "topsoil",
    "dirt",
    "clay",
    "duff",
    "sand",
    "moraine",
    "gravel",
    "roadmix",
    "asphalt",
    "concrete",
    "rock",
    "quartz",
    "quartz_gravel",
    "ironstone",
    "azurite",
    "blue_ore_2",
    "snow",
    "ice",
}


def main() -> int:
    root = pathlib.Path(__file__).resolve().parent.parent
    tools_dir = root / "tools"
    site_dir = root / "site" / SITE_NAME

    # 1. Syntax-check all Python tools
    scripts = ("bbox.py", "png_utils.py", "fetch_geodata.py", "build_site.py", "validate_site.py")
    for s in scripts:
        py_compile.compile(str(tools_dir / s), doraise=True)
    print(f"OK: {len(scripts)} Python pipeline scripts compile cleanly")

    # 2. Verify rotated 1024x1024 m bounding box & all Novi Petrivtsi landmarks
    landmarks = verify_landmarks(min_margin_m=40.0)
    min_m = min(r["edge_margin_m"] for r in landmarks)
    print(f"OK: Bounding box verified ({len(landmarks)} landmarks inside 1024x1024 m, min edge margin = {min_m:.1f} m)")

    # 3. Parse and validate `<site_name>.toml`
    toml_path = site_dir / f"{SITE_NAME}.toml"
    assert toml_path.exists(), f"Missing {toml_path}"
    cfg = tomllib.loads(toml_path.read_text(encoding="utf-8"))

    assert cfg.get("name") == SITE_NAME, f"Expected name = {SITE_NAME!r}, got {cfg.get('name')!r}"
    site_tbl = cfg.get("site", {})
    cells = site_tbl.get("cells")
    cell_size = site_tbl.get("cell_size")
    assert isinstance(cells, int) and 64 <= cells <= 4096 and cells % 32 == 0, (
        f"[site].cells must be an int multiple of 32 in 64..4096, got {cells!r}"
    )
    assert cell_size == 0.25, f"[site].cell_size must be 0.25, got {cell_size!r}"
    world_size_m = cells * cell_size

    layers = site_tbl.get("layers", [])
    assert isinstance(layers, list) and len(layers) >= 1, "[site].layers must be a non-empty list"
    active_materials: set[str] = set()
    for idx, lyr in enumerate(layers):
        mat = lyr.get("material")
        th = lyr.get("thickness")
        den = lyr.get("density")
        assert mat in KNOWN_MATERIALS, f"Unknown material {mat!r} in [site].layers[{idx}]"
        assert isinstance(th, (int, float)) and th > 0, f"Invalid thickness in [site].layers[{idx}]"
        assert isinstance(den, (int, float)) and den > 0, f"Invalid density in [site].layers[{idx}]"
        active_materials.add(mat)

    field_tbl = cfg.get("field", {})
    assert isinstance(field_tbl.get("spacing"), (int, float)) and field_tbl["spacing"] > 0
    assert isinstance(field_tbl.get("height"), (int, float))

    avatar_tbl = cfg.get("avatar", {})
    av_pos = avatar_tbl.get("position", [])
    assert isinstance(av_pos, list) and len(av_pos) == 2, "[avatar].position must be [x, z]"
    assert 0.0 <= av_pos[0] <= world_size_m and 0.0 <= av_pos[1] <= world_size_m, (
        f"[avatar].position {av_pos} outside 0..{world_size_m}"
    )

    # Validate vehicle / Forward Station spawn blocks
    for veh_key in ("truck", "dozer", "large_loader", "excavator"):
        if veh_key not in cfg:
            continue
        entries = cfg[veh_key] if isinstance(cfg[veh_key], list) else [cfg[veh_key]]
        for e in entries:
            vx, vz = e.get("x"), e.get("z")
            assert isinstance(vx, (int, float)) and 0.0 <= vx <= world_size_m, f"{veh_key}.x out of bounds: {vx}"
            assert isinstance(vz, (int, float)) and 0.0 <= vz <= world_size_m, f"{veh_key}.z out of bounds: {vz}"
            assert isinstance(e.get("yaw_deg"), (int, float)), f"{veh_key} missing numeric yaw_deg"

    # 4. Validate `recipe` entries & external PNG assets
    recipe = cfg.get("recipe", [])
    assert isinstance(recipe, list) and len(recipe) >= 1, "recipe must be a non-empty array"
    road_ids: set[str] = set()
    for idx, row in enumerate(recipe):
        tool = row.get("tool")
        assert isinstance(tool, str), f"recipe[{idx}] missing tool string"
        if tool == "site_set":
            assert row.get("kind") == "weather"
            assert row.get("season") in ("summer", "spring", "fall", "winter")
        elif tool == "heightmap":
            hfile = site_dir / row["file"]
            assert hfile.exists(), f"Missing heightmap file {hfile}"
            hdr = inspect_png_ihdr(hfile)
            assert hdr["bit_depth"] == 16 and hdr["color_type"] == 0, (
                f"Heightmap {hfile.name} must be 16-bit grayscale (bit_depth=16, color_type=0), got {hdr}"
            )
            assert row["low"] < row["high"], f"heightmap low ({row['low']}) must be < high ({row['high']})"
            assert row["sx"] == world_size_m and row["sz"] == world_size_m
            print(f"OK: Heightmap {hfile.name} verified (16-bit grayscale {hdr['width']}x{hdr['height']})")
        elif tool == "cover":
            cfile = site_dir / row["file"]
            assert cfile.exists(), f"Missing cover mask {cfile}"
            w_m, h_m, bits_m, mask_rows = read_png_grayscale(cfile)
            assert bits_m == 8, f"Cover mask {cfile.name} must be 8-bit grayscale"
            mats = row.get("materials", [])
            assert len(mats) >= 1
            for m in mats:
                assert m in KNOWN_MATERIALS, f"Unknown cover material {m!r}"
                active_materials.add(m)
            max_idx = max(max(r) for r in mask_rows)
            assert max_idx <= len(mats), (
                f"Cover mask {cfile.name} has pixel value {max_idx} > len(materials)={len(mats)}"
            )
            print(f"OK: Soil cover mask {cfile.name} verified (8-bit {w_m}x{h_m}, max index {max_idx}/{len(mats)})")
        elif tool == "road":
            rid = row["id"]
            assert rid not in road_ids, f"Duplicate road id {rid!r}"
            road_ids.add(rid)
            rmat = row["layers"]
            assert rmat in ("dirt", "gravel", "paved", "asphalt", "aisle"), f"Invalid road layers {rmat!r}"
            active_materials.add("asphalt" if rmat == "paved" else ("gravel" if rmat == "aisle" else rmat))
            pts = row.get("points", [])
            assert len(pts) >= 2, f"Road {rid} needs >= 2 points"
            for p in pts:
                assert 0.0 <= p[0] <= world_size_m and 0.0 <= p[1] <= world_size_m, (
                    f"Road {rid} point {p} outside 0..{world_size_m}"
                )
        elif tool == "forest_floor":
            active_materials.add(row.get("material", "duff"))
        elif tool == "water_level":
            assert isinstance(row.get("height"), (int, float)) and row["height"] > 0
            assert isinstance(row.get("radius"), (int, float)) and row["radius"] > 0

    assert len(active_materials) <= MAX_ACTIVE_MATERIALS, (
        f"Site uses {len(active_materials)} materials > Dirt Town 16-material limit: {sorted(active_materials)}"
    )
    print(
        f"OK: Parsed {toml_path.name} ({cells}x{cells} @ {cell_size} m = {world_size_m:.0f}x{world_size_m:.0f} m, "
        f"{len(active_materials)}/{MAX_ACTIVE_MATERIALS} materials, {len(road_ids)} roads)"
    )

    # 5. Validate thumbnails (`<name>.overview.jpg` & `<name>.preview.jpg`)
    for kind in ("overview", "preview"):
        jpg_path = site_dir / f"{SITE_NAME}.{kind}.jpg"
        assert jpg_path.exists(), f"Missing {jpg_path}"
        sz = jpg_path.stat().st_size
        assert sz < MAX_THUMBNAIL_BYTES, f"{jpg_path.name} is {sz} bytes (>= 1 MB limit)"
        with Image.open(jpg_path) as im:
            assert im.format == "JPEG" and im.size == (1280, 720) and im.mode == "RGB", (
                f"{jpg_path.name} must be 1280x720 RGB JPEG, got {im.format} {im.size} {im.mode}"
            )
    print("OK: Thumbnails overview.jpg & preview.jpg verified (1280x720 RGB JPEG, < 1 MB each)")

    # 6. Co-op total file size check (< 16 MB)
    files = [f for f in sorted(site_dir.iterdir()) if f.is_file()]
    total_bytes = sum(f.stat().st_size for f in files)
    for f in files:
        print(f"   - {f.name:<30} {f.stat().st_size:>10,} bytes")
    assert total_bytes < MAX_COOP_SITE_BYTES, (
        f"Total site size {total_bytes:,} bytes exceeds 16 MB co-op limit ({MAX_COOP_SITE_BYTES:,} bytes)!"
    )
    print(
        f"OK: Total site package size = {total_bytes:,} bytes "
        f"({total_bytes / (1024 * 1024):.2f} MB < 16.00 MB co-op limit)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
