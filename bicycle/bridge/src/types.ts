import { EventEmitter } from "node:events";

/** Live rider metrics emitted by any trainer adapter (WFTNP, BLE FTMS, or Mock). */
export interface TrainerSample {
  /** Instantaneous power in watts (>= 0). */
  watts: number;
  /** Instantaneous crank cadence in RPM (>= 0). */
  cadenceRpm: number;
  /** Virtual wheel speed reported by trainer in km/h (optional). */
  speedKmh?: number;
  /** Monotonic timestamp (Date.now() ms). */
  timestampMs: number;
  /** Active transport protocol label. */
  source: "mock" | "wftnp" | "ble-ftms";
}

/** Simulation parameters sent to the smart trainer via FTMS 0x2AD9 OpCode 0x11. */
export interface TrainerSimulationCommand {
  /** Clamped & smoothed effective grade percentage (e.g. -10.0 to +16.0). */
  gradePct: number;
  /** Coefficient of rolling resistance Crr (e.g. 0.0040 asphalt -> 0.0120 mud). */
  crr: number;
  /** Aerodynamic wind resistance coefficient Cw in kg/m (default 0.51). */
  cw: number;
  /** Headwind speed in m/s (default 0). */
  windSpeedMps: number;
}

/** Incoming terrain/vehicle telemetry received from Dirt Town (Extended Luau). */
export interface GameResistancePacket {
  /** Vehicle pitch / terrain slope in percent (-100..+100). */
  slopePct: number;
  /** Detected surface category ("asphalt" | "gravel" | "dirt" | "mud" | "water" | "unknown"). */
  surface: string;
  /** Rolling resistance multiplier (1.0 = paved asphalt, >1.0 = off-road drag). */
  surfaceMultiplier: number;
  /** Estimated wheel-slip / bogging ratio (0.0 .. 1.0). */
  slipRatio?: number;
  /** In-game forward speed in m/s. */
  speedMps?: number;
  /** Observed in-game throttle [0..1]. */
  gameThrottle?: number;
  /** Sequence / timestamp from game. */
  seq?: number;
  timestampMs?: number;
}

/** Outgoing snapshot published by the bridge to Dirt Town & debug HUDs. */
export interface BridgeTelemetrySnapshot {
  seq: number;
  timestampMs: number;
  connected: boolean;
  protocol: "mock" | "wftnp" | "ble-ftms";
  watts: number;
  cadenceRpm: number;
  throttle: number;
  throttlePct: number;
  rawSlopePct: number;
  surface: string;
  surfaceMultiplier: number;
  targetGradePct: number;
  targetCrr: number;
  targetResistancePct: number;
}

export interface TrainerAdapterEvents {
  sample: [sample: TrainerSample];
  connected: [deviceName: string];
  disconnected: [reason: string];
  error: [err: Error];
}

/**
 * Protocol-agnostic Smart Trainer interface.
 * Implementations:
 *  - MockTrainerAdapter (--mock CLI / keyboard controls)
 *  - WftnpTrainerAdapter (Wahoo Kickr Core 2 Wi-Fi Direct Connect / _wahoo-fitness-tnp._tcp.local)
 *  - BleFtmsTrainerAdapter (Standard Bluetooth Low Energy FTMS 0x1826 pluggable transport)
 */
export interface ITrainerAdapter extends EventEmitter<TrainerAdapterEvents> {
  readonly protocol: "mock" | "wftnp" | "ble-ftms";
  readonly isConnected: boolean;
  connect(): Promise<void>;
  disconnect(): Promise<void>;
  setSimulation(cmd: TrainerSimulationCommand): Promise<void>;
}

export interface BridgeConfig {
  mode: "mock" | "wftnp" | "ble-ftms";
  /** Optional explicit WFTNP host IP (bypasses mDNS discovery if set). */
  wftnpHost?: string;
  /** Optional explicit WFTNP TCP port (default 36866). */
  wftnpPort: number;
  /** Watts required for 100% full vehicle throttle (default 280 W). */
  ftpFullThrottleWatts: number;
  /** Minimum watts below which throttle stays 0 (default 25 W). */
  deadzoneWatts: number;
  /** Minimum cadence RPM required to engage drive torque (default 15 RPM). */
  minCadenceRpm: number;
  /** Exponential coasting decay rate (1/s) when cadence drops to 0 (default 1.8 /s). */
  coastingDecayPerSec: number;
  /** Throttle attack smoothing rate (1/s) when pedaling (default 6.0 /s). */
  throttleAttackPerSec: number;
  /** Minimum simulated gradient sent to Kickr Core 2 (default -8.0%). */
  minGradePct: number;
  /** Maximum simulated gradient sent to Kickr Core 2 (default +16.0%, Kickr Core 2 max spec). */
  maxGradePct: number;
  /** Maximum grade change per second to prevent violent resistance spikes (default 3.0 %/s). */
  maxGradeDeltaPerSec: number;
  /** Base asphalt Crr (default 0.0040). */
  baseCrr: number;
  /** Extra flat-equivalent grade % added per +1.0x surface drag above asphalt (default 2.5%). */
  surfaceGradeBoostPct: number;
  /** Local HTTP server port on 127.0.0.1 (default 8765). */
  httpPort: number;
  /** Local UDP port on 127.0.0.1 (default 8766). */
  udpPort: number;
  /** Shared atomic JSON IPC directory (default %TEMP%\dirt-town-kickr). */
  ipcDir: string;
  /** Optional path to Dirt Town's mods/modloader.log for Extended Luau log-tail IPC. */
  modLoaderLogPath?: string;
  /** Enable Windows SendInput scan-code PWM throttle injection into Dirt Town window. */
  enableKeyInjector: boolean;
  /** Scan-code for forward throttle key in Dirt Town (0x11 = 'W', 0x148 = Up Arrow). */
  throttleScanCode: number;
  /** Allow throttle injection even when Dirt Town isn't foreground (for testing only). */
  injectAnyWindow: boolean;
}
