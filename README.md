# fcl-dirt-town-mods

Native **Dirt Town** (Format 2, zero DLL/loader dependencies) Ukrainian vehicle mods created by **Fleischers**, complete with procedural Python `DIGM` v2 mesh builders, Blender round-trip scripts, automated validators, and Forward Station thumbnail generators.

## Included Mods

| Mod | Folder | Item ID | Description | Docs |
| --- | --- | --- | --- | --- |
| **Bohdan A092 (Yellow)** | [`bohdan_bus/`](bohdan_bus/) | `bohdan_a092_yellow` | Classic yellow Ukrainian Kyiv Route 578 marshrutka bus (`AA 1754 TP`) with inward-swinging pneumatic curbside doors (`O` / `Y`), full interior, and 13 passenger seats. | [README](bohdan_bus/README.md) · [CHANGELOG](bohdan_bus/CHANGELOG.md) |
| **Nova Poshta Van** | [`nova_poshta_van/`](nova_poshta_van/) | `nova_poshta_sprinter` | Modern white & red Ukrainian Nova Poshta courier van (`НОВА 07`) with outward-swinging 135° rear double cargo doors (`O` / `Y`), parcels inside, and 1+2 cab seating. | [README](nova_poshta_van/README.md) · [CHANGELOG](nova_poshta_van/CHANGELOG.md) |

## Installation (Local Testing)

Copy any mod's `mod/` directory into your local Dirt Town mods folder:

```powershell
%APPDATA%\Dirt Town\<steam-account-id>\mods\<mod_folder>\
```

For example:
- `bohdan_bus/mod/*` → `%APPDATA%\Dirt Town\<id>\mods\bohdan_bus\`
- `nova_poshta_van/mod/*` → `%APPDATA%\Dirt Town\<id>\mods\nova_poshta_van\`

Launch **Dirt Town** and spawn the vehicle at the **Forward Station**.

## Controls

| Action | Keyboard | Gamepad |
| --- | --- | --- |
| Drive / Reverse | `W` / `S` | `RT` / `LT` |
| Steer | `A` / `D` | Left Stick X |
| Service Brake | `Space` | D-Pad Left |
| Parking Brake | `B` | D-Pad Right |
| Open / Close Doors | `O` | `Y` |

## Development & Validation Workflow

Each mod is self-contained with its own `tools/` pipeline (Python 3.11+ with `Pillow`):

1. **Generate binary `DIGM` v2 mesh:**
   ```powershell
   python bohdan_bus/tools/build_bohdan_mesh.py
   python nova_poshta_van/tools/build_sprinter_mesh.py
   ```
2. **Validate TOML configs, normals/winding, part links, wheel pivots & hinges:**
   ```powershell
   python bohdan_bus/tools/validate_mod.py
   python nova_poshta_van/tools/validate_mod.py
   ```
3. **Optional Blender editing (round-trip `DIGM` v2 import/export):**
   Open `tools/build_*_blender.py` in Blender's Scripting workspace to inspect or edit the mesh and re-export directly back to `.mesh`.
4. **Generate Forward Station thumbnail (`1280×720` JPG):**
   ```powershell
   python <mod>/tools/make_thumbnail.py <source_image>
   ```

## Technical Conventions (Dirt Town Format 2)

- **Coordinate system:** `+X` = Left (LHD driver), `+Y` = Up (`Y = 0` ground), `+Z` = Forward.
- **Mesh format:** Binary `DIGM` v2 with per-vertex RGBA8 colors (no external texture dependencies), strictly outward CCW winding (`(e1 × e2) · n > 0`).
- **Audio (v1):** Procedural 4-cylinder `[[engine_voice]]` synthesis with zero `.wav` dependencies.

## Disclaimer

These are non-commercial, fan-made game modifications for **Dirt Town**. All real-world vehicle designs, company names, and brand marks (such as Bohdan, Nova Poshta, etc.) remain the trademarks of their respective owners.
