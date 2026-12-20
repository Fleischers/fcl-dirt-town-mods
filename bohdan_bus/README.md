# Bohdan A092 (Yellow) — Dirt Town Mod

Native **Dirt Town** Format 2 vehicle mod (no DLLs or loaders): the iconic yellow Ukrainian **Bohdan A092 (Богдан А092)** Kyiv marshrutka city bus — **Route 578** (`AA 1754 TP`).

- **Author:** Fleischers
- **Mod ID:** `bohdan_a092_bus`
- **Vehicle Item ID:** `bohdan_a092_yellow`
- **Format:** Dirt Town Native Format 2

## Features

- **Authentic Kyiv Route 578 Styling:**
  - Commercial yellow body (`#F2B705`), recessed lower bumper grille, rear guard bar, and raised white roof escape hatch.
  - Triple-round front light clusters (outer amber turn signal + dual round chrome-bezel headlamps), 4-round vertical Bohdan tail/turn/backup rear lights, and roof clearance markers.
  - Iconic overhead curved "antler" side mirrors with reflective glass (`mat = 11`).
  - Front windshield, side-window, and rear-window **578** route plaques + front & rear Ukrainian license plates (`AA 1754 TP`).
- **Open-Glass Interior & Seating:**
  - Transparent open windows with black rubber gaskets so the cabin, dark blue gold-fringed curtains, green-backed passenger seats, yellow grab poles, dashboard, and steering wheel are clearly visible from outside.
  - 1 driver seat (`cab_seat`) + 13 passenger seats (`[[passenger_seat]]`).
- **Interactive Pneumatic Doors (`O` / Gamepad `Y`):**
  - Front and rear curbside doors swing smoothly **86° inward** into the recessed step wells via hydraulic rams and [`mod/bohdan_doors.luau`](mod/bohdan_doors.luau), with toast status notifications.
- **Commercial Bus Physics & Audio:**
  - Rear-wheel drive (`four_wheel_drive = false`), `5200 kg` mass, `3.80 m` wheelbase, `1.92 m` track, `0.44 m` commercial wheels, `40°` steering angle, and procedural 4-cylinder engine voice (`[[engine_voice]]`).

## Directory Structure

```text
bohdan_bus/
├── README.md
├── CHANGELOG.md
├── TODO.md
├── mod/                            # Deployable Dirt Town mod folder
│   ├── mod.toml                    # Format 2 manifest
│   ├── bohdan.toml                 # Physics, axles, seats, doors, lamps, audio
│   ├── bohdan_rig.toml             # Wheel part -> physics wheel index mapping
│   ├── bohdan_doors.luau           # Inward pneumatic door controller (O / Y)
│   ├── bohdan.mesh                 # Compiled DIGM v2 binary mesh
│   └── bohdan_a092_yellow.jpg      # Forward Station thumbnail (1280x720)
└── tools/
    ├── build_bohdan_mesh.py        # Direct Python -> DIGM v2 mesh generator
    ├── build_bohdan_blender.py     # Blender round-trip DIGM v2 importer/exporter
    ├── make_thumbnail.py           # Forward Station card generator (1280x720)
    └── validate_mod.py             # Automated config & mesh validator
```

## Installation

Copy everything inside `bohdan_bus/mod/` to:

```text
%APPDATA%\Dirt Town\<steam-account-id>\mods\bohdan_bus\
```

## Rebuilding & Validating

```powershell
python bohdan_bus/tools/build_bohdan_mesh.py
python bohdan_bus/tools/validate_mod.py
```

## Controls

- **`W` / `S`** (`RT` / `LT`) — Drive / Reverse
- **`A` / `D`** (Left Stick X) — Steer
- **`Space`** (D-Pad Left) — Service brake
- **`B`** (D-Pad Right) — Parking brake
- **`O`** (`Y`) — Open / close pneumatic passenger doors

## Disclaimer

Non-commercial fan-made vehicle mod for **Dirt Town**. Any depicted real-world vehicle designs or municipal route markings belong to their respective owners.
