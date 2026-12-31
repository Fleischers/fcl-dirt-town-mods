import * as dgram from "node:dgram";
import * as fs from "node:fs";
import * as http from "node:http";
import * as path from "node:path";
import { BridgeConfig, BridgeTelemetrySnapshot, GameResistancePacket } from "../types.js";

export interface IpcCallbacks {
  onResistancePacket: (pkt: GameResistancePacket, source: "http" | "udp" | "file" | "modloader-log") => void;
  onMockOverride?: (watts: number, cadenceRpm: number) => void;
  getSnapshot: () => BridgeTelemetrySnapshot;
}

const LOG_MARKER = "[KICKR_RESISTANCE]";

/**
 * Multi-transport Local IPC Hub between Node.js Bridge and Dirt Town:
 *  1. HTTP Server on 127.0.0.1:8765 (`GET /telemetry`, `POST /resistance`, `POST /mock`, `GET /` live web HUD)
 *  2. UDP Socket on 127.0.0.1:8766 (low-latency JSON datagrams)
 *  3. Atomic JSON file IPC (`telemetry.json` written atomically, `resistance.json` polled)
 *  4. Dirt Town Mod Loader `mods/modloader.log` real-time tail parser (`[KICKR_RESISTANCE] {...}`)
 */
export class BridgeIpcHub {
  private httpServer: http.Server | null = null;
  private udpSocket: dgram.Socket | null = null;
  private fileTimer: NodeJS.Timeout | null = null;
  private logTimer: NodeJS.Timeout | null = null;
  private lastResistanceMtimeMs = 0;
  private logOffsetBytes = 0;
  private resolvedLogPath: string | null = null;

  public readonly telemetryFilePath: string;
  public readonly resistanceFilePath: string;

  constructor(
    private readonly cfg: BridgeConfig,
    private readonly cb: IpcCallbacks
  ) {
    this.telemetryFilePath = path.join(cfg.ipcDir, "telemetry.json");
    this.resistanceFilePath = path.join(cfg.ipcDir, "resistance.json");
  }

  public async start(): Promise<void> {
    fs.mkdirSync(this.cfg.ipcDir, { recursive: true });
    this.resolvedLogPath = this.resolveModLoaderLogPath();
    if (this.resolvedLogPath && fs.existsSync(this.resolvedLogPath)) {
      // Seek to end on startup so we only process live session packets
      this.logOffsetBytes = fs.statSync(this.resolvedLogPath).size;
    }

    await this.startHttp();
    await this.startUdp();
    this.startFileAndLogLoops();
  }

  public get activeLogPath(): string | null {
    return this.resolvedLogPath;
  }

  private resolveModLoaderLogPath(): string | null {
    if (this.cfg.modLoaderLogPath) {
      return this.cfg.modLoaderLogPath;
    }
    const candidates = [
      "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Dirt Town\\mods\\modloader.log",
      "D:\\SteamLibrary\\steamapps\\common\\Dirt Town\\mods\\modloader.log",
      "C:\\SteamLibrary\\steamapps\\common\\Dirt Town\\mods\\modloader.log",
      "E:\\SteamLibrary\\steamapps\\common\\Dirt Town\\mods\\modloader.log",
    ];
    for (const candidate of candidates) {
      try {
        if (fs.existsSync(candidate)) return candidate;
      } catch {
        // Ignore inaccessible drives
      }
    }
    return null;
  }

  private startHttp(): Promise<void> {
    return new Promise((resolve, reject) => {
      this.httpServer = http.createServer((req, res) => {
        res.setHeader("Access-Control-Allow-Origin", "*");
        res.setHeader("Access-Control-Allow-Methods", "GET, POST, OPTIONS");
        res.setHeader("Access-Control-Allow-Headers", "Content-Type");

        if (req.method === "OPTIONS") {
          res.writeHead(204);
          res.end();
          return;
        }

        const url = req.url ?? "/";
        if (req.method === "GET" && url.startsWith("/telemetry")) {
          const snap = this.cb.getSnapshot();
          res.writeHead(200, { "Content-Type": "application/json; charset=utf-8" });
          res.end(JSON.stringify(snap));
          return;
        }

        if (req.method === "POST" && url.startsWith("/resistance")) {
          this.readBody(req, (body) => {
            const parsed = this.tryParseResistance(body);
            if (!parsed) {
              res.writeHead(400, { "Content-Type": "application/json" });
              res.end(JSON.stringify({ error: "Invalid resistance payload" }));
              return;
            }
            this.cb.onResistancePacket(parsed, "http");
            res.writeHead(200, { "Content-Type": "application/json" });
            res.end(JSON.stringify({ ok: true, snapshot: this.cb.getSnapshot() }));
          });
          return;
        }

        if (req.method === "POST" && url.startsWith("/mock")) {
          this.readBody(req, (body) => {
            try {
              const data = JSON.parse(body) as { watts?: number; cadenceRpm?: number };
              if (typeof data.watts === "number" || typeof data.cadenceRpm === "number") {
                const cur = this.cb.getSnapshot();
                this.cb.onMockOverride?.(
                  data.watts ?? cur.watts,
                  data.cadenceRpm ?? cur.cadenceRpm
                );
              }
              res.writeHead(200, { "Content-Type": "application/json" });
              res.end(JSON.stringify({ ok: true, snapshot: this.cb.getSnapshot() }));
            } catch {
              res.writeHead(400, { "Content-Type": "application/json" });
              res.end(JSON.stringify({ error: "Invalid mock payload" }));
            }
          });
          return;
        }

        if (req.method === "GET" && (url === "/" || url === "/hud")) {
          res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
          res.end(this.renderWebHudHtml());
          return;
        }

        res.writeHead(404, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ error: "Not found" }));
      });

      this.httpServer.once("error", reject);
      this.httpServer.listen(this.cfg.httpPort, "127.0.0.1", () => {
        resolve();
      });
    });
  }

  private startUdp(): Promise<void> {
    return new Promise((resolve, reject) => {
      this.udpSocket = dgram.createSocket("udp4");
      this.udpSocket.once("error", reject);
      this.udpSocket.on("message", (msg, rinfo) => {
        const text = msg.toString("utf8").trim();
        if (text === "get" || text === "ping") {
          const payload = Buffer.from(JSON.stringify(this.cb.getSnapshot()), "utf8");
          this.udpSocket?.send(payload, rinfo.port, rinfo.address);
          return;
        }
        const parsed = this.tryParseResistance(text);
        if (parsed) {
          this.cb.onResistancePacket(parsed, "udp");
        }
      });
      this.udpSocket.bind(this.cfg.udpPort, "127.0.0.1", () => {
        resolve();
      });
    });
  }

  private startFileAndLogLoops(): void {
    // 15 Hz atomic telemetry.json writer + resistance.json reader
    this.fileTimer = setInterval(() => {
      this.writeAtomicTelemetry(this.cb.getSnapshot());
      this.pollResistanceFile();
    }, 66);

    // 15 Hz Extended Luau modloader.log tail reader
    this.logTimer = setInterval(() => {
      this.pollModLoaderLog();
    }, 66);
  }

  public writeAtomicTelemetry(snapshot: BridgeTelemetrySnapshot): void {
    const tmpPath = `${this.telemetryFilePath}.${process.pid}.tmp`;
    try {
      fs.writeFileSync(tmpPath, JSON.stringify(snapshot), "utf8");
      fs.renameSync(tmpPath, this.telemetryFilePath);
    } catch {
      try {
        if (fs.existsSync(tmpPath)) fs.unlinkSync(tmpPath);
      } catch {
        // Ignore transient Windows file lock during reader poll
      }
    }
  }

  private pollResistanceFile(): void {
    try {
      if (!fs.existsSync(this.resistanceFilePath)) return;
      const stat = fs.statSync(this.resistanceFilePath);
      if (stat.mtimeMs <= this.lastResistanceMtimeMs) return;
      this.lastResistanceMtimeMs = stat.mtimeMs;
      const raw = fs.readFileSync(this.resistanceFilePath, "utf8");
      const parsed = this.tryParseResistance(raw);
      if (parsed) {
        this.cb.onResistancePacket(parsed, "file");
      }
    } catch {
      // Ignore partial read if external writer is mid-rename
    }
  }

  private pollModLoaderLog(): void {
    if (!this.resolvedLogPath) {
      this.resolvedLogPath = this.resolveModLoaderLogPath();
      if (!this.resolvedLogPath) return;
    }
    try {
      if (!fs.existsSync(this.resolvedLogPath)) return;
      const stat = fs.statSync(this.resolvedLogPath);
      if (stat.size < this.logOffsetBytes) {
        // Game restarted and truncated modloader.log
        this.logOffsetBytes = 0;
      }
      if (stat.size === this.logOffsetBytes) return;

      const bytesToRead = Math.min(65536, stat.size - this.logOffsetBytes);
      const start = stat.size - bytesToRead;
      const fd = fs.openSync(this.resolvedLogPath, "r");
      const buf = Buffer.alloc(bytesToRead);
      fs.readSync(fd, buf, 0, bytesToRead, start);
      fs.closeSync(fd);
      this.logOffsetBytes = stat.size;

      const lines = buf.toString("utf8").split(/\r?\n/);
      let latestPacket: GameResistancePacket | null = null;
      for (const line of lines) {
        const idx = line.indexOf(LOG_MARKER);
        if (idx >= 0) {
          const jsonPart = line.slice(idx + LOG_MARKER.length).trim();
          const parsed = this.tryParseResistance(jsonPart);
          if (parsed) latestPacket = parsed;
        }
      }
      if (latestPacket) {
        this.cb.onResistancePacket(latestPacket, "modloader-log");
      }
    } catch {
      // Ignore transient sharing violations
    }
  }

  private tryParseResistance(raw: string): GameResistancePacket | null {
    try {
      const obj = JSON.parse(raw) as Record<string, unknown>;
      const slopePct = Number(obj.slopePct ?? obj.slope ?? 0);
      if (!Number.isFinite(slopePct)) return null;
      const surface = typeof obj.surface === "string" ? obj.surface : "dirt";
      const surfaceMultiplier = Number(obj.surfaceMultiplier ?? obj.drag ?? 1.0);
      return {
        slopePct,
        surface,
        surfaceMultiplier: Number.isFinite(surfaceMultiplier) ? surfaceMultiplier : 1.0,
        slipRatio: typeof obj.slipRatio === "number" ? obj.slipRatio : undefined,
        speedMps: typeof obj.speedMps === "number" ? obj.speedMps : undefined,
        gameThrottle: typeof obj.gameThrottle === "number" ? obj.gameThrottle : undefined,
        seq: typeof obj.seq === "number" ? obj.seq : undefined,
        timestampMs: Date.now(),
      };
    } catch {
      return null;
    }
  }

  private readBody(req: http.IncomingMessage, done: (body: string) => void): void {
    const chunks: Buffer[] = [];
    req.on("data", (c: Buffer) => chunks.push(c));
    req.on("end", () => done(Buffer.concat(chunks).toString("utf8")));
  }

  private renderWebHudHtml(): string {
    return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Dirt Town × Wahoo Kickr Core 2 HUD</title>
<style>
  body { margin: 0; background: #0d1117; color: #e6edf3; font-family: ui-monospace, SFMono-Regular, Consolas, monospace; display: flex; align-items: center; justify-content: center; min-height: 100vh; }
  .hud { background: rgba(22, 27, 34, 0.95); border: 1px solid #30363d; border-radius: 12px; padding: 20px 28px; box-shadow: 0 12px 32px rgba(0,0,0,0.45); min-width: 680px; }
  .title { font-size: 13px; color: #8b949e; text-transform: uppercase; letter-spacing: 0.08em; margin-bottom: 12px; display: flex; justify-content: space-between; }
  .grid { display: grid; grid-template-columns: repeat(5, 1fr); gap: 16px; text-align: center; }
  .metric { background: #0d1117; border: 1px solid #21262d; border-radius: 8px; padding: 12px 10px; }
  .val { font-size: 26px; font-weight: 700; color: #58a6ff; }
  .lbl { font-size: 11px; color: #8b949e; margin-top: 4px; }
  .bar-wrap { margin-top: 14px; background: #21262d; height: 10px; border-radius: 5px; overflow: hidden; }
  .bar { height: 100%; background: linear-gradient(90deg, #2ea043, #f0883e, #f85149); width: 0%; transition: width 0.08s linear; }
</style>
</head>
<body>
  <div class="hud">
    <div class="title">
      <span>Dirt Town × Kickr Core 2 Bridge</span>
      <span id="proto">--</span>
    </div>
    <div class="grid">
      <div class="metric"><div class="val" id="watts">0 W</div><div class="lbl">WATTS</div></div>
      <div class="metric"><div class="val" id="cad">0 RPM</div><div class="lbl">CADENCE</div></div>
      <div class="metric"><div class="val" id="slope">0.0%</div><div class="lbl" id="surf">SLOPE (DIRT)</div></div>
      <div class="metric"><div class="val" id="res">0%</div><div class="lbl" id="grade">TARGET RES (0.0%)</div></div>
      <div class="metric"><div class="val" id="thr">0%</div><div class="lbl">THROTTLE</div></div>
    </div>
    <div class="bar-wrap"><div class="bar" id="bar"></div></div>
  </div>
<script>
async function tick() {
  try {
    const r = await fetch('/telemetry');
    const d = await r.json();
    document.getElementById('proto').textContent = d.protocol.toUpperCase() + (d.connected ? ' • ONLINE' : ' • OFFLINE');
    document.getElementById('watts').textContent = d.watts + ' W';
    document.getElementById('cad').textContent = d.cadenceRpm + ' RPM';
    document.getElementById('slope').textContent = (d.rawSlopePct >= 0 ? '+' : '') + d.rawSlopePct.toFixed(1) + '%';
    document.getElementById('surf').textContent = 'SLOPE (' + d.surface.toUpperCase() + ' ' + d.surfaceMultiplier.toFixed(2) + 'x)';
    document.getElementById('res').textContent = d.targetResistancePct + '%';
    document.getElementById('grade').textContent = 'SIM GRADE (' + (d.targetGradePct >= 0 ? '+' : '') + d.targetGradePct.toFixed(1) + '%)';
    document.getElementById('thr').textContent = d.throttlePct + '%';
    document.getElementById('bar').style.width = d.throttlePct + '%';
  } catch {}
}
setInterval(tick, 100);
tick();
</script>
</body>
</html>`;
  }

  public async stop(): Promise<void> {
    if (this.fileTimer) {
      clearInterval(this.fileTimer);
      this.fileTimer = null;
    }
    if (this.logTimer) {
      clearInterval(this.logTimer);
      this.logTimer = null;
    }
    if (this.udpSocket) {
      this.udpSocket.close();
      this.udpSocket = null;
    }
    if (this.httpServer) {
      await new Promise<void>((resolve) => this.httpServer?.close(() => resolve()));
      this.httpServer = null;
    }
  }
}
