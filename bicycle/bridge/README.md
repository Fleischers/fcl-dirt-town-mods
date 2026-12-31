# Dirt Town × Wahoo Kickr Core 2 Bridge (`/bridge`)

Zero-runtime-dependency Node.js / TypeScript two-way smart trainer bridge for **Dirt Town** on Windows.

## Quick Start

```powershell
cd bicycle/bridge
npm.cmd install
npm.cmd run build

# 1. MVP Test with Interactive Keyboard Simulator (no bike needed):
npm.cmd run mock

# 2. Live Wahoo Kickr Core 2 over Wi-Fi (WFTNP / Direct Connect auto-discovery):
npm.cmd start

# 3. Connect directly to a known Kickr Core 2 LAN IP:
npm.cmd start -- --host 192.168.1.50

# 4. Optional Bluetooth Low Energy (FTMS 0x1826) mode:
npm.cmd install @stoprocent/noble
npm.cmd start -- --ble
```

## `--mock` Keyboard Controls

| Key | Action |
| --- | --- |
| `Up` / `W` / `+` | `+25 W` power (auto-engages `75 RPM` cadence) |
| `Down` / `S` / `-` | `-25 W` power |
| `Left` / `Right` | `-5` / `+5 RPM` cadence |
| `Space` / `0` | Freewheel / coast (`0 W`, `0 RPM`) — tests coasting decay |
| `1` .. `5` | Power presets (`90 W`, `160 W`, `220 W`, `280 W`, `420 W`) |
| `G` / `B` | Simulate `+2%` / `-2%` Dirt Town terrain grade |
| `Q` / `Ctrl+C` | Clean stop (releases held throttle key) |

## Local IPC & Live Web HUD

- **Live Web Overlay HUD:** `http://127.0.0.1:8765`
- **HTTP JSON API:** `GET http://127.0.0.1:8765/telemetry`, `POST http://127.0.0.1:8765/resistance`
- **UDP Fast Socket:** `127.0.0.1:8766`
- **Atomic File Fallback:** `%TEMP%\dirt-town-kickr\telemetry.json` & `resistance.json`
- **Extended Luau Log Stream:** Tails `[KICKR_RESISTANCE] {...}` lines from `<Dirt Town>\mods\modloader.log`
