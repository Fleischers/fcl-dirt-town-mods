# Changelog — Nova Poshta Van

All notable changes to the **Nova Poshta Van** Dirt Town mod will be documented in this file.

## [1.1.0] - 2026-12-19

### Changed
- Redesigned 3D body and proportions in [`tools/build_sprinter_mesh.py`](tools/build_sprinter_mesh.py) and [`mod/sprinter.toml`](mod/sprinter.toml) to match the modern compact Ukrainian Nova Poshta courier van (`4.76 × 1.92 × 1.90 m`, `2.96 m` wheelbase, `1750 kg`, `0.34 m` wheels) with sculpted curved tumblehome sides and a white roof.
- Updated livery to the modern Nova Poshta design: vivid red rounded upper (`▼`) and lower (`▲`) chevrons, chunky matte-black lower side Airbump cladding, authentic 4-arrow emblem with white negative-space **`Н`**, and stacked two-line bold red **`НОВА / ПОШТА`** lettering.
- Added 12-hole silver stamped steel wheels, triangular front mirror gusset & quarter-window divider, horizontal door handles, left-side fuel filler door outline, and updated Forward Station thumbnail ([`mod/nova_poshta_sprinter.jpg`](mod/nova_poshta_sprinter.jpg)).

## [1.0.0] - 2026-12-19

### Added
- Initial native Dirt Town Format 2 Nova Poshta van release ([`mod/mod.toml`](mod/mod.toml), [`mod/sprinter.toml`](mod/sprinter.toml), [`mod/sprinter_rig.toml`](mod/sprinter_rig.toml), [`mod/sprinter_doors.luau`](mod/sprinter_doors.luau), [`mod/sprinter.mesh`](mod/sprinter.mesh)).
- Outward-swinging 135° rear double cargo doors (`door_rear_l`, `door_rear_r`) controlled via `O` / gamepad `Y` with toast notifications, revealing craft cardboard Nova Poshta parcels with red packing tape inside the cargo bay.
- Open transparent cab windows (no opaque `mat = 5`), `van_interior` cab + steel bulkhead partition, 1+2 front seating, procedural 4-cylinder engine voice (`[[engine_voice]]`), and Ukrainian `НОВА 07` plates.
- Direct Python `DIGM` v2 mesh builder, Blender round-trip script ([`tools/build_sprinter_blender.py`](tools/build_sprinter_blender.py)), automated validator with hinge cross-product verification ([`tools/validate_mod.py`](tools/validate_mod.py)), and Forward Station thumbnail card generator ([`tools/make_thumbnail.py`](tools/make_thumbnail.py)).
