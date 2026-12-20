# Nova Poshta Van — Dirt Town Mod

Native **Dirt Town** Format 2 vehicle mod (no DLLs or loaders): a modern Ukrainian **Nova Poshta (Нова Пошта)** white-and-red delivery courier van (`НОВА 07`) with outward-swinging rear double cargo doors and craft cardboard parcels inside.

- **Author:** Fleischers
- **Mod ID:** `nova_poshta_van`
- **Vehicle Item ID:** `nova_poshta_sprinter`
- **Format:** Dirt Town Native Format 2

## Features

- **Modern Nova Poshta Courier Styling:**
  - Sculpted white courier van body & white roof (`4.76 × 1.92 × 1.90 m`) with curved tumblehome upper sides, raked aerodynamic windshield, black front/rear bumpers, triangular front quarter-window corner gusset, and black wing mirrors (`mat = 11`).
  - Signature vivid red rounded downward roof chevron (`▼`) and upward lower chevron (`▲`) paired with chunky matte-black lower side Airbump cladding.
  - Authentic Nova Poshta 4-arrow emblem (forming the white negative-space **`Н`**) and stacked two-line bold red **`НОВА / ПОШТА`** lettering reading left-to-right on both sides and the rear, plus Ukrainian license plates **`НОВА 07`**.
  - Crisp 12-hole silver stamped steel wheels (`r = 0.34 m`) tucked inside tight, completely sealed dark wheelhouse tubs.
- **Open-Glass Cab & Loaded Cargo Bay:**
  - Transparent open cab windows with black rubber gaskets so the dashboard, gearshift, steering wheel (`cab_wheel`), driver seat, 2-person passenger bench (`1+2` cab), and steel partition bulkhead are clearly visible.
  - Cargo bay stocked with craft cardboard Nova Poshta shipping boxes sealed with bright red packing tape and white shipping labels.
- **Interactive Rear Double Cargo Doors (`O` / Gamepad `Y`):**
  - Left and right rear doors (`door_rear_l`, `door_rear_r`) smoothly swing **135° outward** via hydraulic rams and [`mod/sprinter_doors.luau`](mod/sprinter_doors.luau), with toast status notifications.
- **Agile Courier Physics & Audio:**
  - Rear-wheel drive (`four_wheel_drive = false`), `1750 kg` mass, `2.96 m` wheelbase, `1.64 m` track, `38°` steering angle, brisk 5-speed gearing, and procedural 4-cylinder engine voice (`[[engine_voice]]`).

## Directory Structure

```text
nova_poshta_van/
├── README.md
├── CHANGELOG.md
├── mod/                            # Deployable Dirt Town mod folder
│   ├── mod.toml                    # Format 2 manifest
│   ├── sprinter.toml               # Physics, axles, seats, rear doors, lamps, audio
│   ├── sprinter_rig.toml           # Wheel part -> physics wheel index mapping
│   ├── sprinter_doors.luau         # Outward 135° rear double door controller (O / Y)
│   ├── sprinter.mesh               # Compiled DIGM v2 binary mesh
│   └── nova_poshta_sprinter.jpg    # Forward Station thumbnail (1280x720)
└── tools/
    ├── build_sprinter_mesh.py      # Direct Python -> DIGM v2 mesh generator
    ├── build_sprinter_blender.py   # Blender round-trip DIGM v2 importer/exporter
    ├── make_thumbnail.py           # Forward Station card generator (1280x720)
    └── validate_mod.py             # Automated config, mesh & hinge validator
```

## Installation

Copy everything inside `nova_poshta_van/mod/` to:

```text
%APPDATA%\Dirt Town\<steam-account-id>\mods\nova_poshta_van\
```

## Rebuilding & Validating

```powershell
python nova_poshta_van/tools/build_sprinter_mesh.py
python nova_poshta_van/tools/validate_mod.py
```

## Controls

- **`W` / `S`** (`RT` / `LT`) — Drive / Reverse
- **`A` / `D`** (Left Stick X) — Steer
- **`Space`** (D-Pad Left) — Service brake
- **`B`** (D-Pad Right) — Parking brake
- **`O`** (`Y`) — Open / close rear double cargo doors

## Disclaimer

Non-commercial fan-made vehicle mod for **Dirt Town**. "Нова Пошта" / Nova Poshta branding and real-world automotive designs are trademarks of their respective owners.
