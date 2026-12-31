import * as os from "node:os";
import * as path from "node:path";
import { BridgeIpcHub } from "./ipc/ipcServer.js";
import { WinKeyPwmInjector } from "./ipc/winKeyInjector.js";
import { ResistanceSmoother } from "./resistance.js";
import { ThrottleMapper } from "./throttle.js";
import { BleFtmsTrainerAdapter } from "./trainers/bleFtmsTrainer.js";
import { MockTrainerAdapter } from "./trainers/mockTrainer.js";
import { WftnpTrainerAdapter } from "./trainers/wftnpTrainer.js";
import {
  BridgeConfig,
  BridgeTelemetrySnapshot,
  GameResistancePacket,
  ITrainerAdapter,
  TrainerSample,
} from "./types.js";

function parseArgs(argv: string[]): BridgeConfig {
  const has = (flag: string) => argv.includes(flag);
  const val = (flag: string): string | undefined => {
    const idx = argv.indexOf(flag);
    return idx >= 0 && idx + 1 < argv.length ? argv[idx + 1] : undefined;
  };
  const num = (flag: string, fallback: number): number => {
    const raw = val(flag);
    if (raw === undefined) return fallback;
    const n = Number(raw);
    return Number.isFinite(n) ? n : fallback;
  };

  let mode: BridgeConfig["mode"] = "wftnp";
  if (has("--mock")) mode = "mock";
  else if (has("--ble")) mode = "ble-ftms";

  return {
    mode,
    wftnpHost: val("--host"),
    wftnpPort: num("--port", 36866),
    ftpFullThrottleWatts: num("--full-watts", 260),
    deadzoneWatts: num("--deadzone-watts", 25),
    minCadenceRpm: num("--min-cadence", 15),
    coastingDecayPerSec: num("--coast-decay", 1.8),
    throttleAttackPerSec: num("--attack-rate", 6.0),
    minGradePct: num("--min-grade", -8.0),
    maxGradePct: num("--max-grade", 16.0),
    maxGradeDeltaPerSec: num("--max-grade-delta", 3.0),
    baseCrr: num("--base-crr", 0.004),
    surfaceGradeBoostPct: num("--surface-boost", 2.5),
    httpPort: num("--http-port", 8765),
    udpPort: num("--udp-port", 8766),
    ipcDir: val("--ipc-dir") ?? path.join(os.tmpdir(), "dirt-town-kickr"),
    modLoaderLogPath: val("--modloader-log"),
    enableKeyInjector: !has("--no-key-inject"),
    throttleScanCode: val("--key") === "up" ? 0x148 : 0x11, // default 0x11 ('W')
    injectAnyWindow: has("--inject-any-window"),
  };
}

async function main(): Promise<void> {
  if (process.argv.includes("--help") || process.argv.includes("-h")) {
    console.log(`
Dirt Town × Wahoo Kickr Core 2 Two-Way Bridge
Usage:
  npm run mock                         Start in interactive keyboard simulation mode (--mock)
  npm start                            Auto-discover Kickr Core 2 over Wi-Fi (WFTNP / mDNS)
  npm start -- --host 192.168.1.50     Connect directly to Kickr Core 2 IP over WFTNP TCP
  npm start -- --ble                   Connect over Bluetooth Low Energy (FTMS 0x1826)

Options:
  --full-watts <W>         Watts mapped to 100% vehicle throttle (default: 260)
  --deadzone-watts <W>     Minimum watts before throttle engages (default: 25)
  --min-cadence <RPM>      Minimum cadence before coasting decay kicks in (default: 15)
  --min-grade <%>          Minimum simulated downhill grade (default: -8.0)
  --max-grade <%>          Maximum simulated uphill grade (default: 16.0)
  --max-grade-delta <%/s>  Maximum grade slew rate per second (default: 3.0)
  --modloader-log <path>   Explicit path to <Dirt Town>\\mods\\modloader.log
  --key <w|up>             Key scan-code pulsed for Dirt Town throttle (default: w)
  --no-key-inject          Disable Windows SendInput PWM throttle injection
  --http-port <port>       Local HTTP & Live Web HUD port on 127.0.0.1 (default: 8765)
`);
    return;
  }

  const cfg = parseArgs(process.argv.slice(2));
  const throttleMapper = ThrottleMapper.fromBridgeConfig(cfg);
  const resistanceSmoother = ResistanceSmoother.fromBridgeConfig(cfg);
  const keyInjector = cfg.enableKeyInjector
    ? new WinKeyPwmInjector(cfg.throttleScanCode, cfg.injectAnyWindow)
    : null;

  let seq = 0;
  let latestSample: TrainerSample = {
    watts: 0,
    cadenceRpm: 0,
    timestampMs: Date.now(),
    source: cfg.mode,
  };
  let latestGamePacket: GameResistancePacket = {
    slopePct: 0,
    surface: "dirt",
    surfaceMultiplier: 1.0,
    slipRatio: 0,
  };
  let lastResistancePct = 33;
  let shuttingDown = false;

  let trainer: ITrainerAdapter;
  let mockAdapter: MockTrainerAdapter | null = null;

  const shutdown = async () => {
    if (shuttingDown) return;
    shuttingDown = true;
    clearInterval(physicsLoop);
    keyInjector?.stop();
    await ipc.stop().catch(() => {});
    await trainer.disconnect().catch(() => {});
    process.stdout.write("\n[Bridge] Cleanly stopped (throttle released).\n");
    process.exit(0);
  };

  if (cfg.mode === "mock") {
    mockAdapter = new MockTrainerAdapter({
      interactiveKeyboard: true,
      onManualGradeDelta: (delta) => {
        latestGamePacket = {
          ...latestGamePacket,
          slopePct: Math.max(-20, Math.min(25, latestGamePacket.slopePct + delta)),
        };
      },
      onQuitRequested: () => {
        void shutdown();
      },
    });
    trainer = mockAdapter;
  } else if (cfg.mode === "ble-ftms") {
    trainer = new BleFtmsTrainerAdapter();
  } else {
    trainer = new WftnpTrainerAdapter({
      host: cfg.wftnpHost,
      port: cfg.wftnpPort,
    });
  }

  const getSnapshot = (): BridgeTelemetrySnapshot => {
    const thr = throttleMapper.value;
    return {
      seq,
      timestampMs: Date.now(),
      connected: trainer.isConnected,
      protocol: trainer.protocol,
      watts: Math.round(latestSample.watts),
      cadenceRpm: Math.round(latestSample.cadenceRpm),
      throttle: Number(thr.toFixed(3)),
      throttlePct: Math.round(thr * 100),
      rawSlopePct: Number(latestGamePacket.slopePct.toFixed(2)),
      surface: latestGamePacket.surface,
      surfaceMultiplier: Number(latestGamePacket.surfaceMultiplier.toFixed(2)),
      targetGradePct: Number(resistanceSmoother.gradePct.toFixed(2)),
      targetCrr: Number(resistanceSmoother.crr.toFixed(4)),
      targetResistancePct: lastResistancePct,
    };
  };

  const ipc = new BridgeIpcHub(cfg, {
    onResistancePacket: (pkt) => {
      latestGamePacket = pkt;
    },
    onMockOverride: (watts, cadenceRpm) => {
      mockAdapter?.setMetrics(watts, cadenceRpm);
    },
    getSnapshot,
  });

  trainer.on("sample", (sample) => {
    latestSample = sample;
  });
  trainer.on("connected", (name) => {
    console.log(`[Trainer] Connected: ${name}`);
  });
  trainer.on("disconnected", (reason) => {
    console.log(`\n[Trainer] Disconnected: ${reason}`);
  });
  trainer.on("error", (err) => {
    console.error(`\n[Trainer Error] ${err.message}`);
  });

  await ipc.start();
  keyInjector?.start();

  console.log("=======================================================================");
  console.log(" Dirt Town × Wahoo Kickr Core 2 Bridge");
  console.log(` Mode:       ${cfg.mode.toUpperCase()} (Full Throttle = ${cfg.ftpFullThrottleWatts}W, Deadzone = ${cfg.deadzoneWatts}W)`);
  console.log(` Web HUD:    http://127.0.0.1:${cfg.httpPort}   (UDP: 127.0.0.1:${cfg.udpPort})`);
  console.log(` JSON IPC:   ${ipc.telemetryFilePath}`);
  console.log(` Log Tail:   ${ipc.activeLogPath ?? "(waiting for Dirt Town mods/modloader.log)"}`);
  console.log(` Key PWM:    ${cfg.enableKeyInjector ? `ACTIVE (ScanCode 0x${cfg.throttleScanCode.toString(16)} when Dirt Town focused)` : "DISABLED"}`);
  if (cfg.mode === "mock") {
    console.log(" Mock Keys:  [Up/W] +25W  [Down/S] -25W  [Left/Right] -/+5 RPM  [Space/0] Coast");
    console.log("             [1..5] Power Presets (90W..420W)  [G/B] +2%/-2% Slope  [Q] Quit");
  }
  console.log("=======================================================================");

  let lastTickMs = Date.now();
  let hudDivider = 0;

  // 20 Hz control & smoothing loop
  const physicsLoop = setInterval(() => {
    const now = Date.now();
    const dtSec = Math.max(0.005, (now - lastTickMs) / 1000);
    lastTickMs = now;
    seq++;

    // If trainer stopped sending samples for >2.5s, treat cadence/watts as 0 for safety
    const sampleAgeMs = now - latestSample.timestampMs;
    const activeWatts = sampleAgeMs < 2500 ? latestSample.watts : 0;
    const activeCadence = sampleAgeMs < 2500 ? latestSample.cadenceRpm : 0;

    const thr = throttleMapper.update(activeWatts, activeCadence, dtSec);
    keyInjector?.setThrottle(thr);

    const smoothed = resistanceSmoother.update(latestGamePacket, dtSec);
    lastResistancePct = smoothed.targetResistancePct;
    void trainer.setSimulation(smoothed.command);

    hudDivider = (hudDivider + 1) % 2;
    if (hudDivider === 0 && process.stdout.isTTY) {
      const snap = getSnapshot();
      const signSlope = snap.rawSlopePct >= 0 ? "+" : "";
      const signGrade = snap.targetGradePct >= 0 ? "+" : "";
      const line =
        `Watts: ${String(snap.watts).padStart(4)} W | ` +
        `Cadence: ${String(snap.cadenceRpm).padStart(3)} RPM | ` +
        `Slope: ${(signSlope + snap.rawSlopePct.toFixed(1) + "%").padStart(6)} (${snap.surface} ${snap.surfaceMultiplier.toFixed(2)}x) | ` +
        `Target Res: ${String(snap.targetResistancePct).padStart(3)}% (${signGrade}${snap.targetGradePct.toFixed(1)}%) | ` +
        `Throttle: ${String(snap.throttlePct).padStart(3)}%   `;
      process.stdout.write(`\r${line}`);
    }
  }, 50);

  process.on("SIGINT", () => void shutdown());
  process.on("SIGTERM", () => void shutdown());

  try {
    await trainer.connect();
  } catch (err) {
    console.error(`\n[Bridge] Failed to connect trainer (${cfg.mode}): ${(err as Error).message}`);
    await shutdown();
  }
}

void main();
