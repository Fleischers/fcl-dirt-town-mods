import assert from "node:assert/strict";
import * as fs from "node:fs";
import * as net from "node:net";
import * as os from "node:os";
import * as path from "node:path";
import { describe, it } from "node:test";
import { BridgeIpcHub } from "../ipc/ipcServer.js";
import {
  encodeFtmsSimulationParameters,
  FTMS_CONTROL_POINT_UUID,
  FTMS_INDOOR_BIKE_DATA_UUID,
  FTMS_SERVICE_UUID,
  parseIndoorBikeData,
} from "../protocols/ftms.js";
import { ResistanceSmoother } from "../resistance.js";
import { ThrottleMapper } from "../throttle.js";
import {
  bytesToUuid,
  encodeDirconPacket,
  uuidToBytes,
  WftnpTrainerAdapter,
} from "../trainers/wftnpTrainer.js";
import { BridgeConfig, GameResistancePacket } from "../types.js";

describe("FTMS 0x2AD2 & 0x2AD9 Binary Codec", () => {
  it("parses Indoor Bike Data (0x2AD2) speed, cadence, and power", () => {
    // Flags: Bit 0 = 0 (Inst Speed present), Bit 2 = 1 (0x0004 Inst Cadence), Bit 6 = 1 (0x0040 Inst Power)
    const buf = Buffer.alloc(8);
    buf.writeUInt16LE(0x0044, 0);
    buf.writeUInt16LE(2850, 2); // 28.50 km/h
    buf.writeUInt16LE(176, 4); // 176 * 0.5 = 88.0 RPM
    buf.writeInt16LE(245, 6); // 245 W

    const parsed = parseIndoorBikeData(buf);
    assert.equal(parsed.speedKmh, 28.5);
    assert.equal(parsed.cadenceRpm, 88);
    assert.equal(parsed.watts, 245);
  });

  it("encodes Set Indoor Bike Simulation Parameters (0x2AD9 OpCode 0x11) in little-endian", () => {
    const pkt = encodeFtmsSimulationParameters({
      windSpeedMps: 0,
      gradePct: 5.25,
      crr: 0.0058,
      cw: 0.51,
    });
    assert.equal(pkt.length, 7);
    assert.equal(pkt.readUInt8(0), 0x11);
    assert.equal(pkt.readInt16LE(1), 0);
    assert.equal(pkt.readInt16LE(3), 525);
    assert.equal(pkt.readUInt8(5), 58);
    assert.equal(pkt.readUInt8(6), 51);

    const downhill = encodeFtmsSimulationParameters({
      windSpeedMps: -1.5,
      gradePct: -3.5,
      crr: 0.004,
      cw: 0.51,
    });
    assert.equal(downhill.readInt16LE(1), -1500);
    assert.equal(downhill.readInt16LE(3), -350);
  });
});

describe("ThrottleMapper & ResistanceSmoother", () => {
  it("scales watts above deadzone and decays smoothly when cadence drops to 0", () => {
    const mapper = new ThrottleMapper({
      ftpFullThrottleWatts: 250,
      deadzoneWatts: 25,
      minCadenceRpm: 15,
      coastingDecayPerSec: 2.5,
      throttleAttackPerSec: 10.0,
    });

    // Below deadzone -> 0
    assert.equal(mapper.update(18, 80, 0.1), 0);

    // Pedaling at full threshold watts -> approaches 1.0
    let thr = 0;
    for (let i = 0; i < 15; i++) {
      thr = mapper.update(250, 90, 0.05);
    }
    assert.ok(thr > 0.95, `Expected throttle > 0.95, got ${thr}`);

    // Stop pedaling (cadence = 0) -> exponential coasting decay down to 0
    const mid = mapper.update(200, 0, 0.3);
    assert.ok(mid < thr && mid > 0.1, `Expected decaying coast throttle, got ${mid}`);
    for (let i = 0; i < 20; i++) {
      thr = mapper.update(0, 0, 0.15);
    }
    assert.equal(thr, 0);
  });

  it("clamps gradient min/max bounds and slew-limits sudden terrain spikes", () => {
    const smoother = new ResistanceSmoother({
      minGradePct: -8,
      maxGradePct: 16,
      maxGradeDeltaPerSec: 4.0,
      baseCrr: 0.004,
      surfaceGradeBoostPct: 2.5,
    });

    // Sudden +30% cliff wall in mud (1.8x) -> after 0.5s, grade can rise by at most 4.0 * 0.5 = 2.0%
    const step1 = smoother.update({ slopePct: 30, surface: "mud", surfaceMultiplier: 1.8 }, 0.5);
    assert.equal(step1.command.gradePct, 2.0);

    // After 10 seconds, clamped strictly at maxGradePct = 16.0%
    let finalState = step1;
    for (let i = 0; i < 25; i++) {
      finalState = smoother.update({ slopePct: 30, surface: "mud", surfaceMultiplier: 1.8 }, 0.5);
    }
    assert.equal(finalState.command.gradePct, 16.0);
    assert.ok(finalState.command.crr > 0.0065, `Expected elevated mud Crr, got ${finalState.command.crr}`);
  });
});

describe("WFTNP (DIRCON) TCP Handshake & Two-Way IPC", () => {
  it("completes DIRCON handshake, streams 0x2AD2 samples, and writes 0x2AD9 0x11 grade packets", async () => {
    const writesReceived: Buffer[] = [];
    let clientSocket: net.Socket | null = null;

    // Spin up a mock Wahoo Kickr Core 2 DIRCON TCP server on localhost
    const server = net.createServer((sock) => {
      clientSocket = sock;
      let rx = Buffer.alloc(0);
      sock.on("data", (chunk) => {
        rx = Buffer.concat([rx, chunk]);
        while (rx.length >= 6) {
          const msgId = rx.readUInt8(1);
          const seq = rx.readUInt8(2);
          const len = rx.readUInt16BE(4);
          if (rx.length < 6 + len) break;
          const payload = rx.subarray(6, 6 + len);
          rx = rx.subarray(6 + len);

          if (msgId === 0x01) {
            // Discover Services -> return FTMS (0x1826)
            sock.write(encodeDirconPacket(0x01, seq, uuidToBytes(FTMS_SERVICE_UUID), 0));
          } else if (msgId === 0x02) {
            // Discover Characteristics -> service UUID + [2AD2 notify, 2AD9 write]
            const c1 = Buffer.concat([uuidToBytes(FTMS_INDOOR_BIKE_DATA_UUID), Buffer.from([0x04])]);
            const c2 = Buffer.concat([uuidToBytes(FTMS_CONTROL_POINT_UUID), Buffer.from([0x02])]);
            sock.write(encodeDirconPacket(0x02, seq, Buffer.concat([uuidToBytes(FTMS_SERVICE_UUID), c1, c2]), 0));
          } else if (msgId === 0x05) {
            // Enable notifications
            sock.write(encodeDirconPacket(0x05, seq, payload.subarray(0, 16), 0));
          } else if (msgId === 0x04) {
            // Write characteristic
            const charUuid = bytesToUuid(payload, 0);
            if (charUuid === FTMS_CONTROL_POINT_UUID) {
              writesReceived.push(Buffer.from(payload.subarray(16)));
            }
            sock.write(encodeDirconPacket(0x04, seq, payload.subarray(0, 16), 0));
          }
        }
      });
    });

    await new Promise<void>((res) => server.listen(0, "127.0.0.1", () => res()));
    const port = (server.address() as net.AddressInfo).port;

    const adapter = new WftnpTrainerAdapter({ host: "127.0.0.1", port });
    await adapter.connect();
    assert.equal(adapter.isConnected, true);

    // Verify FTMS Request Control (0x00) and Start (0x07) were written
    assert.equal(writesReceived.length, 2);
    assert.equal(writesReceived[0][0], 0x00);
    assert.equal(writesReceived[1][0], 0x07);

    // Push a simulated 0x2AD2 notification (220W, 90 RPM) from trainer -> bridge
    const samplePromise = new Promise<{ watts: number; cadenceRpm: number }>((resolve) => {
      adapter.once("sample", (s) => resolve(s));
    });
    const bikeBuf = Buffer.alloc(8);
    bikeBuf.writeUInt16LE(0x0044, 0);
    bikeBuf.writeUInt16LE(2500, 2);
    bikeBuf.writeUInt16LE(180, 4); // 90 RPM
    bikeBuf.writeInt16LE(220, 6); // 220 W
    const notifPayload = Buffer.concat([uuidToBytes(FTMS_INDOOR_BIKE_DATA_UUID), bikeBuf]);
    clientSocket!.write(encodeDirconPacket(0x06, 0, notifPayload, 0));

    const sample = await samplePromise;
    assert.equal(sample.watts, 220);
    assert.equal(sample.cadenceRpm, 90);

    // Send two-way simulation grade command (bridge -> trainer)
    await adapter.setSimulation({ gradePct: 6.5, crr: 0.0056, cw: 0.51, windSpeedMps: 0 });
    assert.equal(writesReceived.length, 3);
    assert.equal(writesReceived[2][0], 0x11);
    assert.equal(writesReceived[2].readInt16LE(3), 650);

    await adapter.disconnect();
    await new Promise<void>((res) => server.close(() => res()));
  });

  it("exposes HTTP IPC, atomic telemetry.json, and tails Extended Luau modloader.log", async () => {
    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "kickr-ipc-test-"));
    const fakeLog = path.join(tmpDir, "modloader.log");
    fs.writeFileSync(fakeLog, "[Init] DirtTownModLoader started\n", "utf8");

    let receivedFromLog: GameResistancePacket | null = null;
    const cfg: BridgeConfig = {
      mode: "mock",
      wftnpPort: 36866,
      ftpFullThrottleWatts: 260,
      deadzoneWatts: 25,
      minCadenceRpm: 15,
      coastingDecayPerSec: 1.8,
      throttleAttackPerSec: 6.0,
      minGradePct: -8,
      maxGradePct: 16,
      maxGradeDeltaPerSec: 3,
      baseCrr: 0.004,
      surfaceGradeBoostPct: 2.5,
      httpPort: 18765,
      udpPort: 18766,
      ipcDir: tmpDir,
      modLoaderLogPath: fakeLog,
      enableKeyInjector: false,
      throttleScanCode: 0x11,
      injectAnyWindow: false,
    };

    const hub = new BridgeIpcHub(cfg, {
      onResistancePacket: (pkt, src) => {
        if (src === "modloader-log") receivedFromLog = pkt;
      },
      getSnapshot: () => ({
        seq: 42,
        timestampMs: Date.now(),
        connected: true,
        protocol: "mock",
        watts: 210,
        cadenceRpm: 85,
        throttle: 0.78,
        throttlePct: 78,
        rawSlopePct: 4.5,
        surface: "mud",
        surfaceMultiplier: 1.85,
        targetGradePct: 6.6,
        targetCrr: 0.0074,
        targetResistancePct: 61,
      }),
    });

    await hub.start();
    hub.writeAtomicTelemetry({
      seq: 42,
      timestampMs: Date.now(),
      connected: true,
      protocol: "mock",
      watts: 210,
      cadenceRpm: 85,
      throttle: 0.78,
      throttlePct: 78,
      rawSlopePct: 4.5,
      surface: "mud",
      surfaceMultiplier: 1.85,
      targetGradePct: 6.6,
      targetCrr: 0.0074,
      targetResistancePct: 61,
    });

    // Verify HTTP /telemetry endpoint
    const resp = await fetch("http://127.0.0.1:18765/telemetry");
    assert.equal(resp.status, 200);
    const json = (await resp.json()) as { watts: number; throttlePct: number };
    assert.equal(json.watts, 210);
    assert.equal(json.throttlePct, 78);

    // Verify atomic telemetry.json file
    assert.equal(fs.existsSync(hub.telemetryFilePath), true);

    // Simulate Extended Luau writing a [KICKR_RESISTANCE] line to mods/modloader.log
    fs.appendFileSync(
      fakeLog,
      `[12:00:01] [Luau] [KICKR_RESISTANCE] {"slopePct":7.4,"surface":"mud","surfaceMultiplier":1.85,"slipRatio":0.32}\n`,
      "utf8"
    );

    await new Promise((r) => setTimeout(r, 180));
    assert.ok(receivedFromLog !== null, "Expected BridgeIpcHub to tail [KICKR_RESISTANCE] from modloader.log");
    assert.equal((receivedFromLog as GameResistancePacket).slopePct, 7.4);
    assert.equal((receivedFromLog as GameResistancePacket).surface, "mud");

    await hub.stop();
    fs.rmSync(tmpDir, { recursive: true, force: true });
  });
});
