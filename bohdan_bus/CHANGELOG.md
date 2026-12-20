# Changelog — Bohdan A092 (Yellow)

All notable changes to the **Bohdan A092 (Yellow)** Dirt Town mod will be documented in this file.

## [1.0.0] - 2026-12-19

### Added
- Native Dirt Town Format 2 mod manifest ([`mod/mod.toml`](mod/mod.toml)), vehicle physics configuration ([`mod/bohdan.toml`](mod/bohdan.toml)), and wheel rig mapping ([`mod/bohdan_rig.toml`](mod/bohdan_rig.toml)).
- Direct Python `DIGM` v2 mesh builder ([`tools/build_bohdan_mesh.py`](tools/build_bohdan_mesh.py)) generating [`mod/bohdan.mesh`](mod/bohdan.mesh) with Kyiv Route 578 Bohdan A092 styling (`AA 1754 TP`), sealed wheelhouse tubs, tight wheel arch clearance, open see-through windows, interior curtains, green-backed seats, yellow handrails, triple-round headlamps, 4-round vertical taillights, and "antler" side mirrors (`mat = 11`).
- Interactive front & rear curbside pneumatic doors (`door_front`, `door_rear`) swinging 86° inward via [`mod/bohdan_doors.luau`](mod/bohdan_doors.luau) on `O` / gamepad `Y` with toast notifications.
- Rear-wheel-drive commercial bus physics (`5200 kg`, `40°` steer angle, `0.44 m` wheels), 1 driver + 13 passenger seats, and procedural 4-cylinder engine voice (`[[engine_voice]]`).
- Blender round-trip `DIGM` v2 import/export script ([`tools/build_bohdan_blender.py`](tools/build_bohdan_blender.py)), automated validator ([`tools/validate_mod.py`](tools/validate_mod.py)), and Forward Station thumbnail card tool ([`tools/make_thumbnail.py`](tools/make_thumbnail.py)).
