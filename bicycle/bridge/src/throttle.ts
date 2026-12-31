import { BridgeConfig } from "./types.js";

export interface ThrottleMapperConfig {
  ftpFullThrottleWatts: number;
  deadzoneWatts: number;
  minCadenceRpm: number;
  coastingDecayPerSec: number;
  throttleAttackPerSec: number;
}

/**
 * Maps live rider (Watts, Cadence RPM) to smooth Dirt Town vehicle throttle [0.0 .. 1.0].
 * - Below deadzoneWatts or when cadence drops below minCadenceRpm, target torque drops to 0
 *   and current throttle decays smoothly (simulated flywheel / coasting momentum).
 * - Uses a gentle 0.88 gamma curve above deadzone for precise low-speed off-road crawling.
 */
export class ThrottleMapper {
  private currentThrottle = 0;

  constructor(private readonly cfg: ThrottleMapperConfig) {}

  public static fromBridgeConfig(cfg: BridgeConfig): ThrottleMapper {
    return new ThrottleMapper({
      ftpFullThrottleWatts: cfg.ftpFullThrottleWatts,
      deadzoneWatts: cfg.deadzoneWatts,
      minCadenceRpm: cfg.minCadenceRpm,
      coastingDecayPerSec: cfg.coastingDecayPerSec,
      throttleAttackPerSec: cfg.throttleAttackPerSec,
    });
  }

  public update(watts: number, cadenceRpm: number, dtSec: number): number {
    const dt = Math.max(0.001, Math.min(1.0, dtSec));
    const isPedaling = cadenceRpm >= this.cfg.minCadenceRpm && watts >= this.cfg.deadzoneWatts;

    if (!isPedaling) {
      // Coasting decay when rider stops pedaling (cadence -> 0) or drops below deadzone
      this.currentThrottle *= Math.exp(-this.cfg.coastingDecayPerSec * dt);
      if (this.currentThrottle < 0.01) {
        this.currentThrottle = 0;
      }
      return this.currentThrottle;
    }

    const span = Math.max(10, this.cfg.ftpFullThrottleWatts - this.cfg.deadzoneWatts);
    const normalized = Math.min(1, Math.max(0, (watts - this.cfg.deadzoneWatts) / span));
    // Slight convex response (gamma 0.88) gives responsive crawling torque in mud/hills
    const target = Math.pow(normalized, 0.88);

    const rate = target >= this.currentThrottle
      ? this.cfg.throttleAttackPerSec
      : this.cfg.coastingDecayPerSec * 1.5;
    const alpha = 1 - Math.exp(-rate * dt);
    this.currentThrottle += (target - this.currentThrottle) * alpha;
    this.currentThrottle = Math.min(1, Math.max(0, this.currentThrottle));
    return this.currentThrottle;
  }

  public get value(): number {
    return this.currentThrottle;
  }

  public reset(): void {
    this.currentThrottle = 0;
  }
}
