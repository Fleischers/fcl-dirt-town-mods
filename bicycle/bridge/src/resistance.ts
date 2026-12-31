import { BridgeConfig, GameResistancePacket, TrainerSimulationCommand } from "./types.js";

export interface GradeSmootherConfig {
  minGradePct: number;
  maxGradePct: number;
  maxGradeDeltaPerSec: number;
  baseCrr: number;
  surfaceGradeBoostPct: number;
}

export interface SmoothedResistanceState {
  command: TrainerSimulationCommand;
  /** Normalized 0..100% display metric showing how close trainer is to max resistance. */
  targetResistancePct: number;
  rawEffectiveGradePct: number;
}

/**
 * Translates Dirt Town vehicle slope (%) + surface drag multiplier + wheel-slip
 * into clamped, slew-rate-limited FTMS Indoor Bike Simulation Parameters (0x2AD9 OpCode 0x11).
 */
export class ResistanceSmoother {
  private currentGradePct = 0;
  private currentCrr: number;

  constructor(private readonly cfg: GradeSmootherConfig) {
    this.currentCrr = cfg.baseCrr;
  }

  public static fromBridgeConfig(cfg: BridgeConfig): ResistanceSmoother {
    return new ResistanceSmoother({
      minGradePct: cfg.minGradePct,
      maxGradePct: cfg.maxGradePct,
      maxGradeDeltaPerSec: cfg.maxGradeDeltaPerSec,
      baseCrr: cfg.baseCrr,
      surfaceGradeBoostPct: cfg.surfaceGradeBoostPct,
    });
  }

  public update(packet: GameResistancePacket, dtSec: number): SmoothedResistanceState {
    const dt = Math.max(0.001, Math.min(1.0, dtSec));
    const surfaceMult = Math.max(0.8, Math.min(3.0, Number.isFinite(packet.surfaceMultiplier) ? packet.surfaceMultiplier : 1.0));
    const slip = Math.max(0, Math.min(1.0, packet.slipRatio ?? 0));
    const rawSlope = Number.isFinite(packet.slopePct) ? packet.slopePct : 0;

    // Off-road rolling resistance adds both higher FTMS Crr AND an effective drag grade offset
    // so heavy mud/rut bogging is tangibly felt on the Kickr flywheel even at low crawling speeds.
    const dragGradeOffset = (surfaceMult - 1.0) * this.cfg.surfaceGradeBoostPct + slip * 2.0;
    const rawEffectiveGrade = rawSlope + dragGradeOffset;
    const clampedTargetGrade = Math.max(
      this.cfg.minGradePct,
      Math.min(this.cfg.maxGradePct, rawEffectiveGrade)
    );

    // Slew-rate clamp (maxGradeDeltaPerSec) prevents violent trainer kicks on sharp terrain edges
    const maxStep = this.cfg.maxGradeDeltaPerSec * dt;
    const delta = clampedTargetGrade - this.currentGradePct;
    if (Math.abs(delta) <= maxStep) {
      this.currentGradePct = clampedTargetGrade;
    } else {
      this.currentGradePct += Math.sign(delta) * maxStep;
    }

    // Smooth Crr within FTMS uint8 bounds (0.0001 resolution -> max 0.0255)
    const targetCrr = Math.max(0.0020, Math.min(0.0240, this.cfg.baseCrr * surfaceMult * (1 + slip * 0.35)));
    const crrAlpha = 1 - Math.exp(-3.5 * dt);
    this.currentCrr += (targetCrr - this.currentCrr) * crrAlpha;

    const span = Math.max(1, this.cfg.maxGradePct - this.cfg.minGradePct);
    const targetResistancePct = Math.round(
      Math.max(0, Math.min(100, ((this.currentGradePct - this.cfg.minGradePct) / span) * 100))
    );

    return {
      command: {
        gradePct: Number(this.currentGradePct.toFixed(2)),
        crr: Number(this.currentCrr.toFixed(4)),
        cw: 0.51,
        windSpeedMps: 0,
      },
      targetResistancePct,
      rawEffectiveGradePct: Number(rawEffectiveGrade.toFixed(2)),
    };
  }

  public get gradePct(): number {
    return this.currentGradePct;
  }

  public get crr(): number {
    return this.currentCrr;
  }
}
