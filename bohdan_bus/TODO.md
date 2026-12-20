# Bohdan A092 City Bus — Dirt Town Native Mod (Format 2)

Native Steam Workshop vehicle mod for **Dirt Town** (Format 2, no loader DLLs): a yellow Ukrainian **Bohdan A092 (Богдан А092)** Kyiv marshrutka bus — **Route 578** (`АА 1754 ТР`).

- **Author:** Fleischers (`https://steamcommunity.com/id/Fleischers/`)
- **Mod ID:** `bohdan_a092_bus`
- **Vehicle Item ID:** `bohdan_a092_yellow`
- **Target Local Mods Path:** `%APPDATA%\Dirt Town\46918538\mods\bohdan_bus\`
- **Size Budget:** Well under 256 MB (v1 is ~0.3–1.5 MB).

---

## Architecture & File Layout

```text
bohdan_bus/
├── TODO.md                         # This checklist & workflow reference
├── tools/
│   ├── build_bohdan_mesh.py        # Direct Python generator -> outputs playable mod/bohdan.mesh (DIGM v2)
│   └── build_bohdan_blender.py     # Blender Python script -> builds editable scene & exports .blend / .obj / .glb
└── mod/                            # Deployable Dirt Town Format 2 mod folder
    ├── mod.toml                    # Format 2 manifest
    ├── bohdan.toml                 # Vehicle physics, axles, seats, lamps, procedural engine voice
    ├── bohdan_rig.toml             # Wheel part -> physics wheel index mapping
    └── bohdan.mesh                 # Compiled DIGM v2 binary mesh (vertex-colored, no external textures)
```

---

## Coordinate System & Format 2 Conventions

Verified directly against `reference/example mod 3857391620/`:

- **Axes:** `+X` = Left (driver side, LHD), `+Y` = Up (`Y = 0` ground), `+Z` = Forward (`-X` = Right / curbside doors).
- **Winding:** Right-handed CCW outward-facing triangles (`(e1 × e2) · normal > 0`).
- **Binary `.mesh` (`DIGM` v2):**
  - Header: `magic="DIGM"`, `version=2`, `n_parts`, `n_draws`, `n_verts`, `n_indices` (`<4s5I`).
  - Part entry (64 B): `name[32s]`, `parent_idx(i32)`, `pos(3f)`, `rot_quat(4f)`.
  - Draw entry (20 B): `part_idx(u32)`, `material_id(u32)`, `first_index(u32)`, `index_count(u32)`, `base_vertex(u32)`.
  - Vertex (28 B): `pos(3f)`, `normal(3f)`, `color_rgba(4B)`.
  - Indices: `uint32` relative to `base_vertex`.
- **Material IDs (from `truck.mesh`):**
  - `10` — Opaque painted / metal / rubber / interior surface (vertex-colored).
  - `5` — Translucent tinted glass (`glass_*`).
  - `6` — Emissive lamp surfaces (`headlamp_*`, `rear_lamp_*`, markers).
  - `11` — Reflective mirror glass (`mirror_glass_*`).
- **Required Node Hierarchy:**
  - `body` (`parent = -1`, pos `[0, 0, 0]`) — chassis root; visual sub-parts parented to `body` (`parent = 0`).
  - `wheel_fr` (`wheel = 0`, `-X, +Z`), `wheel_fl` (`wheel = 1`, `+X, +Z`), `wheel_rr` (`wheel = 2`, `-X, -Z`), `wheel_rl` (`wheel = 3`, `+X, -Z`), all `parent = -1`, local geometry centered at `(0, 0, 0)`.
  - `cab_seat` (`parent = 0`), `cab_wheel` (`parent = -1`) with empty marker children `cab_wheel_axis`, `cab_wheel_grip_l`, `cab_wheel_grip_r`.

---

## Progress Checklist

### 1. Configuration (`mod.toml`, `bohdan.toml`, `bohdan_rig.toml`)
- [x] Format 2 `mod.toml` manifest (`id`, `name`, `author`, `version`, `[[item]]`).
- [x] `bohdan_rig.toml` mapping `wheel_fr/fl/rr/rl` to indices `0..3`.
- [x] `bohdan.toml` vehicle setup:
  - [x] Bohdan A092 dimensions (7.40 m L × 2.36 m W × 2.84 m H, 3.80 m wheelbase, 1.92 m track).
  - [x] Rear-wheel drive (`four_wheel_drive = false`), commercial mass (`5200 kg`), 40° steering angle, tuned suspension & brakes.
  - [x] Driver seat (`cab_seat`) + 13 passenger seats (`[[passenger_seat]]`).
  - [x] Triple-round front headlamps/turn signals, rear lamp clusters, roof clearance markers, exhaust, recovery points.
  - [x] Procedural 4-cylinder engine voice (`[[engine_voice]]`, no `.wav` dependencies for v1).
- [ ] In-game driving tune (suspension stiffness, gear shift points, braking feel, center of mass on hills/mud).

### 2. 3D Model & Details (`bohdan.mesh` & Blender Script)
- [x] Direct Python `DIGM` v2 mesh builder (`tools/build_bohdan_mesh.py`) generating playable `mod/bohdan.mesh`.
- [x] Signature Bohdan A092 styling from Kyiv Route 578 reference photo:
  - [x] Commercial yellow body (`#F2B705`), recessed lower bumper grille & rear bumper.
  - [x] Raked panoramic front windshield, dipping front side windows, black window gaskets, upper vent bars.
  - [x] Right-side (`-X`) front & rear folding doors (behind front wheel & behind rear wheel) with glass + yellow lower panels.
  - [x] Triple-round front light clusters (outer amber turn + dual round chrome/white headlamps) & rear rectangular bus taillights.
  - [x] Overhead curved "antler" side mirrors with reflective glass (`mat = 11`).
  - [x] White raised roof escape hatch, front roof clearance lights, windshield wipers.
  - [x] Interior cabin: floor, dark blue curtains with gold fringe, green-backed passenger seats, grab poles, dashboard, steering wheel (`cab_wheel`).
  - [x] Front windshield & side-window **578** blue/yellow/red route plaques + front & rear Ukrainian plates **`АА 1754 ТР`** (white plate, blue UA left band).
  - [x] 4 independent wheels (`wheel_fl/fr/rl/rr`) with black commercial tires & stamped silver-grey steel rims.
- [x] Blender Python generator (`tools/build_bohdan_blender.py`) for visual editing & export.
- [ ] Optional v2 polish: animated folding doors (hinge/slider joints + control key), working wipers (`[wipers]`), dash gauges (`cab_*.luau`).

### 3. Audio (Deferred to v2)
- [x] v1: Purely procedural 4-cylinder engine voice (no `.wav` files required).
- [ ] v2: Record/source Isuzu 4HE1/4HG1 diesel idle & RPM loops (`samples = [...]` + `start = ...`), air-brake hiss / parking brake click (`[[drive_voice]]`), and classic Bohdan horn (`[[horn]]`).

### 4. Testing & Steam Workshop Publishing
- [x] Copy `bohdan_bus/mod/` to `%APPDATA%\Dirt Town\46918538\mods\bohdan_bus\`.
- [ ] Launch Dirt Town, spawn **Bohdan A092 (Yellow)** at the station, verify:
  - [ ] No warnings/errors in `%APPDATA%\Dirt Town\dirttown.log`.
  - [ ] Wheel pivots, steering direction, spin direction, and ground contact height.
  - [ ] First-person camera (`eye`) framing and third-person chase camera.
  - [ ] Night headlamps, taillights, reverse lights, and glass transparency.
  - [ ] Passenger seat camera positions.
- [ ] Take Workshop preview screenshot (JPG/PNG) and upload via Dirt Town's Workshop uploader.
