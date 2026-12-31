import { EventEmitter } from "node:events";
import * as readline from "node:readline";
import {
  ITrainerAdapter,
  TrainerAdapterEvents,
  TrainerSample,
  TrainerSimulationCommand,
} from "../types.js";

export interface MockTrainerOptions {
  initialWatts?: number;
  initialCadenceRpm?: number;
  interactiveKeyboard?: boolean;
  sampleHz?: number;
  onManualGradeDelta?: (deltaPct: number) => void;
  onQuitRequested?: () => void;
}

/**
 * Interactive CLI / Keyboard Mock Smart Trainer (--mock).
 * Lets you test Dirt Town throttle + two-way resistance without getting on the bike.
 */
export class MockTrainerAdapter
  extends EventEmitter<TrainerAdapterEvents>
  implements ITrainerAdapter
{
  public readonly protocol = "mock" as const;
  private connected = false;
  private watts: number;
  private cadenceRpm: number;
  private lastSim: TrainerSimulationCommand = {
    gradePct: 0,
    crr: 0.004,
    cw: 0.51,
    windSpeedMps: 0,
  };
  private timer: NodeJS.Timeout | null = null;
  private keyHandler: ((str: string, key: readline.Key) => void) | null = null;

  constructor(private readonly opts: MockTrainerOptions = {}) {
    super();
    this.watts = opts.initialWatts ?? 0;
    this.cadenceRpm = opts.initialCadenceRpm ?? 0;
  }

  public get isConnected(): boolean {
    return this.connected;
  }

  public get currentSim(): TrainerSimulationCommand {
    return this.lastSim;
  }

  public setMetrics(watts: number, cadenceRpm: number): void {
    this.watts = Math.max(0, Math.min(2000, Math.round(watts)));
    this.cadenceRpm = Math.max(0, Math.min(180, Math.round(cadenceRpm)));
  }

  public async connect(): Promise<void> {
    if (this.connected) return;
    this.connected = true;
    const hz = Math.max(1, Math.min(30, this.opts.sampleHz ?? 10));
    const intervalMs = Math.round(1000 / hz);

    if (this.opts.interactiveKeyboard !== false && process.stdin.isTTY) {
      readline.emitKeypressEvents(process.stdin);
      if (typeof process.stdin.setRawMode === "function") {
        process.stdin.setRawMode(true);
      }
      process.stdin.resume();

      this.keyHandler = (_str: string, key: readline.Key) => {
        if (!key) return;
        if (key.ctrl && key.name === "c") {
          this.opts.onQuitRequested?.();
          return;
        }
        switch (key.name) {
          case "q":
            this.opts.onQuitRequested?.();
            break;
          case "up":
          case "w":
            this.watts = Math.min(1200, this.watts + 25);
            if (this.cadenceRpm < 65) this.cadenceRpm = 75;
            break;
          case "down":
          case "s":
            this.watts = Math.max(0, this.watts - 25);
            if (this.watts === 0) this.cadenceRpm = 0;
            break;
          case "right":
            this.cadenceRpm = Math.min(150, this.cadenceRpm + 5);
            break;
          case "left":
            this.cadenceRpm = Math.max(0, this.cadenceRpm - 5);
            break;
          case "space":
          case "0":
            // Freewheel / stop pedaling to test coasting decay
            this.watts = 0;
            this.cadenceRpm = 0;
            break;
          case "1":
            this.setMetrics(90, 70);
            break;
          case "2":
            this.setMetrics(160, 82);
            break;
          case "3":
            this.setMetrics(220, 88);
            break;
          case "4":
            this.setMetrics(280, 95);
            break;
          case "5":
            this.setMetrics(420, 108);
            break;
          case "g":
            this.opts.onManualGradeDelta?.(2.0);
            break;
          case "b":
            this.opts.onManualGradeDelta?.(-2.0);
            break;
          default:
            if (_str === "+" || _str === "=") {
              this.watts = Math.min(1200, this.watts + 25);
              if (this.cadenceRpm < 65) this.cadenceRpm = 75;
            } else if (_str === "-") {
              this.watts = Math.max(0, this.watts - 25);
            } else if (_str === "]") {
              this.cadenceRpm = Math.min(150, this.cadenceRpm + 5);
            } else if (_str === "[") {
              this.cadenceRpm = Math.max(0, this.cadenceRpm - 5);
            }
            break;
        }
      };
      process.stdin.on("keypress", this.keyHandler);
    }

    this.timer = setInterval(() => {
      if (!this.connected) return;
      // Estimate virtual wheel speed in km/h given watts + simulated grade
      const effectiveDrag = Math.max(0.003, this.lastSim.crr + Math.max(-0.04, this.lastSim.gradePct / 100));
      const speedKmh = this.watts > 5 ? Math.min(60, (this.watts / (78 * 9.81 * effectiveDrag)) * 3.6 * 0.45) : 0;
      const sample: TrainerSample = {
        watts: this.watts,
        cadenceRpm: this.cadenceRpm,
        speedKmh: Number(speedKmh.toFixed(1)),
        timestampMs: Date.now(),
        source: "mock",
      };
      this.emit("sample", sample);
    }, intervalMs);

    this.emit("connected", "Mock Wahoo KICKR CORE 2 (CLI Simulator)");
  }

  public async setSimulation(cmd: TrainerSimulationCommand): Promise<void> {
    this.lastSim = { ...cmd };
  }

  public async disconnect(): Promise<void> {
    this.connected = false;
    if (this.timer) {
      clearInterval(this.timer);
      this.timer = null;
    }
    if (this.keyHandler && process.stdin.isTTY) {
      process.stdin.off("keypress", this.keyHandler);
      if (typeof process.stdin.setRawMode === "function") {
        process.stdin.setRawMode(false);
      }
      this.keyHandler = null;
    }
    this.emit("disconnected", "Mock trainer stopped");
  }
}
