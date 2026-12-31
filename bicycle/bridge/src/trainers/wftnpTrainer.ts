import * as dgram from "node:dgram";
import { EventEmitter } from "node:events";
import * as net from "node:net";
import {
  CPS_MEASUREMENT_UUID,
  CPS_SERVICE_UUID,
  CrankState,
  encodeFtmsRequestControl,
  encodeFtmsSimulationParameters,
  encodeFtmsStartOrResume,
  FTMS_CONTROL_POINT_UUID,
  FTMS_INDOOR_BIKE_DATA_UUID,
  FTMS_SERVICE_UUID,
  parseCyclingPowerMeasurement,
  parseIndoorBikeData,
} from "../protocols/ftms.js";
import {
  ITrainerAdapter,
  TrainerAdapterEvents,
  TrainerSample,
  TrainerSimulationCommand,
} from "../types.js";

const DIRCON_VERSION = 0x01;
const MSG_DISCOVER_SERVICES = 0x01;
const MSG_DISCOVER_CHARACTERISTICS = 0x02;
const MSG_WRITE_CHARACTERISTIC = 0x04;
const MSG_ENABLE_NOTIFICATIONS = 0x05;
const MSG_NOTIFICATION = 0x06;

const MDNS_ADDR = "224.0.0.251";
const MDNS_PORT = 5353;
const WFTNP_SERVICE = "_wahoo-fitness-tnp._tcp.local";

export interface WftnpTrainerOptions {
  host?: string;
  port?: number;
  discoveryTimeoutMs?: number;
}

export function uuidToBytes(uuid: string): Buffer {
  const hex = uuid.replace(/-/g, "").toLowerCase();
  if (hex.length !== 32) {
    throw new Error(`Expected 128-bit UUID string, got ${uuid}`);
  }
  return Buffer.from(hex, "hex");
}

export function bytesToUuid(buf: Buffer, offset = 0): string {
  const h = buf.subarray(offset, offset + 16).toString("hex").toLowerCase();
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20, 32)}`;
}

export function encodeDirconPacket(
  msgId: number,
  seqNum: number,
  payload: Buffer = Buffer.alloc(0),
  respCode = 0
): Buffer {
  const header = Buffer.alloc(6);
  header.writeUInt8(DIRCON_VERSION, 0);
  header.writeUInt8(msgId & 0xff, 1);
  header.writeUInt8(seqNum & 0xff, 2);
  header.writeUInt8(respCode & 0xff, 3);
  header.writeUInt16BE(payload.length, 4);
  return payload.length > 0 ? Buffer.concat([header, payload]) : header;
}

/**
 * Default Windows Trainer Adapter: Wahoo Direct Connect / Wi-Fi (`WFTNP` / `DIRCON`).
 *
 * Why WFTNP is the default on Windows for Wahoo Kickr Core 2:
 *  - Kickr Core 2 includes native 2.4 GHz Wi-Fi Direct Connect (`_wahoo-fitness-tnp._tcp.local`).
 *  - Uses standard Node TCP (`net.Socket` + `TCP_NODELAY`) & UDP mDNS (`dgram`) with ZERO
 *    Zadig WinUSB driver replacements (which would otherwise break Bluetooth Xbox controllers!)
 *    and ZERO `node-gyp` C++ build failures on Node v24.
 */
export class WftnpTrainerAdapter
  extends EventEmitter<TrainerAdapterEvents>
  implements ITrainerAdapter
{
  public readonly protocol = "wftnp" as const;
  private socket: net.Socket | null = null;
  private connected = false;
  private controlAcquired = false;
  private seq = 1;
  private rxBuffer = Buffer.alloc(0);
  private pending = new Map<
    number,
    { resolve: (payload: Buffer) => void; reject: (err: Error) => void; timer: NodeJS.Timeout }
  >();

  private latestWatts = 0;
  private latestCadence = 0;
  private latestSpeedKmh = 0;
  private crankState?: CrankState;
  private lastCadenceUpdateMs = 0;
  private lastCommandMs = 0;
  private lastGradeSent = Number.NaN;
  private lastCrrSent = Number.NaN;

  constructor(private readonly opts: WftnpTrainerOptions = {}) {
    super();
  }

  public get isConnected(): boolean {
    return this.connected;
  }

  public async connect(): Promise<void> {
    if (this.connected) return;

    let host = this.opts.host;
    let port = this.opts.port ?? 36866;
    let label = host ? `${host}:${port}` : "";

    if (!host) {
      const discovered = await this.discoverKickrViaMdns(this.opts.discoveryTimeoutMs ?? 6000);
      host = discovered.host;
      port = discovered.port;
      label = `${discovered.name} (${host}:${port})`;
    }

    await new Promise<void>((resolve, reject) => {
      const sock = new net.Socket();
      sock.setNoDelay(true);
      sock.setKeepAlive(true, 5000);

      const onConnectError = (err: Error) => {
        sock.destroy();
        reject(err);
      };

      sock.once("error", onConnectError);
      sock.connect(port, host!, () => {
        sock.off("error", onConnectError);
        this.socket = sock;
        this.connected = true;

        sock.on("data", (chunk: Buffer) => this.onSocketData(chunk));
        sock.on("error", (err: Error) => this.emit("error", err));
        sock.on("close", () => {
          const wasConnected = this.connected;
          this.connected = false;
          this.controlAcquired = false;
          this.rejectAllPending(new Error("WFTNP TCP socket closed"));
          if (wasConnected) {
            this.emit("disconnected", "WFTNP TCP connection closed");
          }
        });
        resolve();
      });
    });

    // Perform DIRCON GATT handshake: Discover Services -> Discover FTMS Characteristics -> Subscribe & Request Control
    await this.initializeFtmsOverDircon();
    this.emit("connected", label || `Wahoo KICKR CORE 2 (${host}:${port})`);
  }

  private async initializeFtmsOverDircon(): Promise<void> {
    const servicesBuf = await this.sendRequest(MSG_DISCOVER_SERVICES, Buffer.alloc(0));
    const services = new Set<string>();
    for (let off = 0; off + 16 <= servicesBuf.length; off += 16) {
      services.add(bytesToUuid(servicesBuf, off));
    }

    if (services.has(FTMS_SERVICE_UUID)) {
      await this.sendRequest(MSG_DISCOVER_CHARACTERISTICS, uuidToBytes(FTMS_SERVICE_UUID));
      // Enable notifications on FTMS Indoor Bike Data (0x2AD2) and Control Point indications (0x2AD9)
      await this.enableNotifications(FTMS_INDOOR_BIKE_DATA_UUID);
      await this.enableNotifications(FTMS_CONTROL_POINT_UUID).catch(() => {
        // Non-fatal if firmware omits explicit CCCD on 0x2AD9 over DIRCON
      });
      // Request FTMS Control (0x00) and Start/Resume session (0x07)
      await this.writeCharacteristic(FTMS_CONTROL_POINT_UUID, encodeFtmsRequestControl());
      await this.writeCharacteristic(FTMS_CONTROL_POINT_UUID, encodeFtmsStartOrResume());
      this.controlAcquired = true;
    }

    // Also subscribe to Cycling Power Measurement (0x2A63) if exposed for high-rate power updates
    if (services.has(CPS_SERVICE_UUID)) {
      await this.sendRequest(MSG_DISCOVER_CHARACTERISTICS, uuidToBytes(CPS_SERVICE_UUID)).catch(() => {});
      await this.enableNotifications(CPS_MEASUREMENT_UUID).catch(() => {});
    }
  }

  private async enableNotifications(charUuid: string): Promise<void> {
    const payload = Buffer.concat([uuidToBytes(charUuid), Buffer.from([0x01])]);
    await this.sendRequest(MSG_ENABLE_NOTIFICATIONS, payload);
  }

  private async writeCharacteristic(charUuid: string, data: Buffer): Promise<void> {
    const payload = Buffer.concat([uuidToBytes(charUuid), data]);
    await this.sendRequest(MSG_WRITE_CHARACTERISTIC, payload);
  }

  public async setSimulation(cmd: TrainerSimulationCommand): Promise<void> {
    if (!this.connected || !this.controlAcquired) return;
    const now = Date.now();
    // Rate-limit DIRCON control point writes to <= 4 Hz and skip redundant identical frames
    const gradeDiff = Math.abs(cmd.gradePct - this.lastGradeSent);
    const crrDiff = Math.abs(cmd.crr - this.lastCrrSent);
    if (now - this.lastCommandMs < 250 && (Number.isNaN(gradeDiff) ? false : gradeDiff < 0.05 && crrDiff < 0.0003)) {
      return;
    }
    if (!Number.isNaN(gradeDiff) && gradeDiff < 0.03 && crrDiff < 0.0002 && now - this.lastCommandMs < 2000) {
      return;
    }

    this.lastCommandMs = now;
    this.lastGradeSent = cmd.gradePct;
    this.lastCrrSent = cmd.crr;
    const ftmsPayload = encodeFtmsSimulationParameters(cmd);
    await this.writeCharacteristic(FTMS_CONTROL_POINT_UUID, ftmsPayload).catch((err: unknown) => {
      this.emit("error", err instanceof Error ? err : new Error(String(err)));
    });
  }

  private sendRequest(msgId: number, payload: Buffer, timeoutMs = 4000): Promise<Buffer> {
    if (!this.socket || !this.connected) {
      return Promise.reject(new Error("WFTNP socket not connected"));
    }
    const seqNum = this.seq;
    this.seq = (this.seq % 250) + 1;
    const frame = encodeDirconPacket(msgId, seqNum, payload);

    return new Promise<Buffer>((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(seqNum);
        reject(new Error(`WFTNP request msgId=0x${msgId.toString(16)} seq=${seqNum} timed out`));
      }, timeoutMs);

      this.pending.set(seqNum, { resolve, reject, timer });
      this.socket!.write(frame, (err) => {
        if (err) {
          clearTimeout(timer);
          this.pending.delete(seqNum);
          reject(err);
        }
      });
    });
  }

  private onSocketData(chunk: Buffer): void {
    this.rxBuffer = Buffer.concat([this.rxBuffer, chunk]);
    while (this.rxBuffer.length >= 6) {
      const msgId = this.rxBuffer.readUInt8(1);
      const seqNum = this.rxBuffer.readUInt8(2);
      const respCode = this.rxBuffer.readUInt8(3);
      const dataLen = this.rxBuffer.readUInt16BE(4);
      if (this.rxBuffer.length < 6 + dataLen) break;

      const payload = this.rxBuffer.subarray(6, 6 + dataLen);
      this.rxBuffer = this.rxBuffer.subarray(6 + dataLen);

      if (msgId === MSG_NOTIFICATION) {
        this.handleNotification(payload);
        continue;
      }

      const waiter = this.pending.get(seqNum);
      if (waiter) {
        clearTimeout(waiter.timer);
        this.pending.delete(seqNum);
        if (respCode !== 0) {
          waiter.reject(new Error(`DIRCON error response code ${respCode} for msgId 0x${msgId.toString(16)}`));
        } else {
          waiter.resolve(payload);
        }
      }
    }
  }

  private handleNotification(payload: Buffer): void {
    if (payload.length < 17) return;
    const charUuid = bytesToUuid(payload, 0);
    const data = payload.subarray(16);
    const now = Date.now();

    if (charUuid === FTMS_INDOOR_BIKE_DATA_UUID) {
      const parsed = parseIndoorBikeData(data);
      if (typeof parsed.watts === "number") this.latestWatts = parsed.watts;
      if (typeof parsed.cadenceRpm === "number") {
        this.latestCadence = parsed.cadenceRpm;
        this.lastCadenceUpdateMs = now;
      }
      if (typeof parsed.speedKmh === "number") this.latestSpeedKmh = parsed.speedKmh;
      this.emitSample(now);
    } else if (charUuid === CPS_MEASUREMENT_UUID) {
      const parsed = parseCyclingPowerMeasurement(data, this.crankState);
      this.crankState = parsed.nextCrank;
      if (typeof parsed.watts === "number") this.latestWatts = parsed.watts;
      if (typeof parsed.cadenceRpm === "number") {
        this.latestCadence = parsed.cadenceRpm;
        this.lastCadenceUpdateMs = now;
      } else if (now - this.lastCadenceUpdateMs > 2500) {
        // Decay stale crank cadence to 0 if crank events ceased
        this.latestCadence = 0;
      }
      this.emitSample(now);
    }
  }

  private emitSample(timestampMs: number): void {
    const sample: TrainerSample = {
      watts: this.latestWatts,
      cadenceRpm: this.latestCadence,
      speedKmh: this.latestSpeedKmh,
      timestampMs,
      source: "wftnp",
    };
    this.emit("sample", sample);
  }

  private discoverKickrViaMdns(timeoutMs: number): Promise<{ name: string; host: string; port: number }> {
    return new Promise((resolve, reject) => {
      const udp = dgram.createSocket({ type: "udp4", reuseAddr: true });
      let srvPort = 36866;
      let srvTarget = "";
      let instanceName = "Wahoo KICKR CORE 2";
      const ipv4ByHost = new Map<string, string>();
      let settled = false;

      const finish = (err?: Error, res?: { name: string; host: string; port: number }) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        try {
          udp.close();
        } catch {
          // ignore
        }
        if (err) reject(err);
        else if (res) resolve(res);
      };

      const timer = setTimeout(() => {
        finish(
          new Error(
            `No Wahoo WFTNP trainer discovered via mDNS (${WFTNP_SERVICE}) within ${timeoutMs}ms. ` +
              `Ensure your Kickr Core 2 is on the same Wi-Fi network, or pass --host <IP> directly.`
          )
        );
      }, timeoutMs);

      udp.on("error", (err) => finish(err));

      udp.on("message", (msg, rinfo) => {
        const parsed = parseMdnsPacket(msg);
        for (const rec of parsed) {
          if (rec.type === "PTR" && rec.name.toLowerCase().includes("_wahoo-fitness-tnp._tcp")) {
            instanceName = rec.target ?? instanceName;
          } else if (rec.type === "SRV" && rec.name.toLowerCase().includes("_wahoo-fitness-tnp._tcp")) {
            srvPort = rec.port ?? srvPort;
            srvTarget = (rec.target ?? "").toLowerCase();
          } else if (rec.type === "A" && rec.ip) {
            ipv4ByHost.set(rec.name.toLowerCase(), rec.ip);
          }
        }

        if (srvTarget) {
          const ip = ipv4ByHost.get(srvTarget) ?? rinfo.address;
          finish(undefined, { name: instanceName, host: ip, port: srvPort });
        }
      });

      udp.bind(MDNS_PORT, () => {
        try {
          udp.addMembership(MDNS_ADDR);
        } catch {
          // Non-fatal if OS interface default membership handling applies
        }
        const query = buildMdnsPtrQuery(WFTNP_SERVICE);
        udp.send(query, MDNS_PORT, MDNS_ADDR);
      });
    });
  }

  private rejectAllPending(err: Error): void {
    for (const [, p] of this.pending) {
      clearTimeout(p.timer);
      p.reject(err);
    }
    this.pending.clear();
  }

  public async disconnect(): Promise<void> {
    this.connected = false;
    this.controlAcquired = false;
    this.rejectAllPending(new Error("Disconnecting WFTNP adapter"));
    if (this.socket) {
      this.socket.destroy();
      this.socket = null;
    }
  }
}

function buildMdnsPtrQuery(serviceName: string): Buffer {
  const labels = serviceName.split(".");
  const qnameParts: Buffer[] = [];
  for (const lbl of labels) {
    const b = Buffer.from(lbl, "utf8");
    qnameParts.push(Buffer.from([b.length]), b);
  }
  qnameParts.push(Buffer.from([0x00])); // root terminator

  const header = Buffer.alloc(12);
  header.writeUInt16BE(0x0000, 0); // Transaction ID 0 for mDNS
  header.writeUInt16BE(0x0000, 2); // Standard query
  header.writeUInt16BE(0x0001, 4); // QDCOUNT = 1

  const tail = Buffer.alloc(4);
  tail.writeUInt16BE(12, 0); // QTYPE = PTR (12)
  tail.writeUInt16BE(0x0001, 2); // QCLASS = IN (1)

  return Buffer.concat([header, ...qnameParts, tail]);
}

interface MdnsRecord {
  name: string;
  type: "PTR" | "SRV" | "A" | "OTHER";
  target?: string;
  port?: number;
  ip?: string;
}

function readDnsName(buf: Buffer, startOffset: number): { name: string; nextOffset: number } {
  const labels: string[] = [];
  let offset = startOffset;
  let jumped = false;
  let nextOffset = startOffset;
  let hops = 0;

  while (offset < buf.length && hops < 32) {
    hops++;
    const len = buf.readUInt8(offset);
    if (len === 0) {
      if (!jumped) nextOffset = offset + 1;
      break;
    }
    if ((len & 0xc0) === 0xc0) {
      if (offset + 1 >= buf.length) break;
      const ptr = ((len & 0x3f) << 8) | buf.readUInt8(offset + 1);
      if (!jumped) nextOffset = offset + 2;
      offset = ptr;
      jumped = true;
      continue;
    }
    offset += 1;
    if (offset + len > buf.length) break;
    labels.push(buf.subarray(offset, offset + len).toString("utf8"));
    offset += len;
    if (!jumped) nextOffset = offset;
  }

  return { name: labels.join("."), nextOffset };
}

function parseMdnsPacket(buf: Buffer): MdnsRecord[] {
  if (buf.length < 12) return [];
  const qdCount = buf.readUInt16BE(4);
  const anCount = buf.readUInt16BE(6);
  const nsCount = buf.readUInt16BE(8);
  const arCount = buf.readUInt16BE(10);

  let offset = 12;
  for (let i = 0; i < qdCount; i++) {
    const q = readDnsName(buf, offset);
    offset = q.nextOffset + 4;
    if (offset > buf.length) return [];
  }

  const totalRr = anCount + nsCount + arCount;
  const records: MdnsRecord[] = [];
  for (let i = 0; i < totalRr && offset < buf.length; i++) {
    const rrName = readDnsName(buf, offset);
    offset = rrName.nextOffset;
    if (offset + 10 > buf.length) break;
    const rtype = buf.readUInt16BE(offset);
    const rdLength = buf.readUInt16BE(offset + 8);
    offset += 10;
    if (offset + rdLength > buf.length) break;

    if (rtype === 12) {
      // PTR
      const target = readDnsName(buf, offset).name;
      records.push({ name: rrName.name, type: "PTR", target });
    } else if (rtype === 33 && rdLength >= 6) {
      // SRV
      const port = buf.readUInt16BE(offset + 4);
      const target = readDnsName(buf, offset + 6).name;
      records.push({ name: rrName.name, type: "SRV", port, target });
    } else if (rtype === 1 && rdLength === 4) {
      // A (IPv4)
      const ip = `${buf[offset]}.${buf[offset + 1]}.${buf[offset + 2]}.${buf[offset + 3]}`;
      records.push({ name: rrName.name, type: "A", ip });
    }
    offset += rdLength;
  }

  return records;
}
