import { TrainerSimulationCommand } from "../types.js";

/** Standard 128-bit Bluetooth SIG Base UUIDs (big-endian string form used by WFTNP & BLE). */
export const FTMS_SERVICE_UUID = "00001826-0000-1000-8000-00805f9b34fb";
export const FTMS_INDOOR_BIKE_DATA_UUID = "00002ad2-0000-1000-8000-00805f9b34fb";
export const FTMS_CONTROL_POINT_UUID = "00002ad9-0000-1000-8000-00805f9b34fb";
export const FTMS_STATUS_UUID = "00002ada-0000-1000-8000-00805f9b34fb";

export const CPS_SERVICE_UUID = "00001818-0000-1000-8000-00805f9b34fb";
export const CPS_MEASUREMENT_UUID = "00002a63-0000-1000-8000-00805f9b34fb";

export interface ParsedFtmsBikeData {
  speedKmh?: number;
  cadenceRpm?: number;
  watts?: number;
  resistanceLevel?: number;
  heartRateBpm?: number;
}

export interface CrankState {
  revs: number;
  time1024: number;
}

/**
 * Parses Bluetooth SIG FTMS Indoor Bike Data (`0x2AD2`) notification buffer.
 * Official GATT Specification Supplement Table 4.9 bit layout (little-endian):
 *  - Bit 0 (0x0001): More Data (0 => Instantaneous Speed uint16 0.01 km/h IS present!)
 *  - Bit 1 (0x0002): Average Speed present (uint16, 2B)
 *  - Bit 2 (0x0004): Instantaneous Cadence present (uint16, 0.5 RPM, 2B)
 *  - Bit 3 (0x0008): Average Cadence present (uint16, 2B)
 *  - Bit 4 (0x0010): Total Distance present (uint24, 3B)
 *  - Bit 5 (0x0020): Resistance Level present (sint16, 2B)
 *  - Bit 6 (0x0040): Instantaneous Power present (sint16, 1 W, 2B)
 *  - Bit 7 (0x0080): Average Power present (sint16, 2B)
 *  - Bit 8 (0x0100): Expended Energy present (5B)
 *  - Bit 9 (0x0200): Heart Rate present (uint8, 1B)
 */
export function parseIndoorBikeData(buf: Buffer): ParsedFtmsBikeData {
  if (buf.length < 2) return {};
  const flags = buf.readUInt16LE(0);
  let offset = 2;
  const out: ParsedFtmsBikeData = {};

  // Bit 0 inverted: Instantaneous Speed present when More Data == 0
  if ((flags & 0x0001) === 0) {
    if (offset + 2 > buf.length) return out;
    out.speedKmh = Number((buf.readUInt16LE(offset) * 0.01).toFixed(2));
    offset += 2;
  }

  // Bit 1: Average Speed
  if ((flags & 0x0002) !== 0) {
    offset += 2;
  }

  // Bit 2: Instantaneous Cadence (0.5 RPM resolution)
  if ((flags & 0x0004) !== 0) {
    if (offset + 2 > buf.length) return out;
    out.cadenceRpm = Number((buf.readUInt16LE(offset) * 0.5).toFixed(1));
    offset += 2;
  }

  // Bit 3: Average Cadence
  if ((flags & 0x0008) !== 0) {
    offset += 2;
  }

  // Bit 4: Total Distance (uint24 = 3 bytes)
  if ((flags & 0x0010) !== 0) {
    offset += 3;
  }

  // Bit 5: Resistance Level (sint16)
  if ((flags & 0x0020) !== 0) {
    if (offset + 2 > buf.length) return out;
    out.resistanceLevel = buf.readInt16LE(offset);
    offset += 2;
  }

  // Bit 6: Instantaneous Power (sint16, 1 Watt)
  if ((flags & 0x0040) !== 0) {
    if (offset + 2 > buf.length) return out;
    out.watts = Math.max(0, buf.readInt16LE(offset));
    offset += 2;
  }

  // Bit 7: Average Power
  if ((flags & 0x0080) !== 0) {
    offset += 2;
  }

  // Bit 8: Expended Energy (uint16 + uint16 + uint8 = 5 bytes)
  if ((flags & 0x0100) !== 0) {
    offset += 5;
  }

  // Bit 9: Heart Rate (uint8)
  if ((flags & 0x0200) !== 0 && offset + 1 <= buf.length) {
    out.heartRateBpm = buf.readUInt8(offset);
  }

  return out;
}

/**
 * Fallback parser for BLE Cycling Power Measurement (`0x2A63`).
 * Bytes 0..1: Flags (uint16 LE)
 * Bytes 2..3: Instantaneous Power (sint16 LE, Watts)
 * Optional fields skipped up to Bit 5 (0x0020) Crank Revolution Data.
 */
export function parseCyclingPowerMeasurement(
  buf: Buffer,
  prevCrank?: CrankState
): { watts?: number; cadenceRpm?: number; nextCrank?: CrankState } {
  if (buf.length < 4) return {};
  const flags = buf.readUInt16LE(0);
  const watts = Math.max(0, buf.readInt16LE(2));
  let offset = 4;

  // Bit 0: Pedal Power Balance (1B)
  if (flags & 0x0001) offset += 1;
  // Bit 2: Accumulated Torque (2B)
  if (flags & 0x0004) offset += 2;
  // Bit 4: Wheel Revolution Data (uint32 + uint16 = 6B)
  if (flags & 0x0010) offset += 6;

  // Bit 5: Crank Revolution Data (uint16 revs + uint16 lastEventTime in 1/1024s = 4B)
  let cadenceRpm: number | undefined;
  let nextCrank = prevCrank;
  if ((flags & 0x0020) !== 0 && offset + 4 <= buf.length) {
    const revs = buf.readUInt16LE(offset);
    const time1024 = buf.readUInt16LE(offset + 2);
    nextCrank = { revs, time1024 };
    if (prevCrank) {
      const dRevs = (revs - prevCrank.revs) & 0xffff;
      const dTicks = (time1024 - prevCrank.time1024) & 0xffff;
      if (dRevs > 0 && dTicks > 0) {
        const dtSec = dTicks / 1024;
        const rpm = (dRevs / dtSec) * 60;
        if (rpm >= 0 && rpm <= 220) {
          cadenceRpm = Number(rpm.toFixed(1));
        }
      } else if (dRevs === 0 && dTicks === 0) {
        cadenceRpm = undefined;
      }
    }
  }

  return { watts, cadenceRpm, nextCrank };
}

/** FTMS Control Point (`0x2AD9`) OpCode `0x00`: Request Control. */
export function encodeFtmsRequestControl(): Buffer {
  return Buffer.from([0x00]);
}

/** FTMS Control Point (`0x2AD9`) OpCode `0x07`: Start or Resume training session. */
export function encodeFtmsStartOrResume(): Buffer {
  return Buffer.from([0x07]);
}

/**
 * Encodes FTMS Control Point (`0x2AD9`) OpCode `0x11`:
 * Set Indoor Bike Simulation Parameters (7 bytes total, little-endian):
 *  - Byte 0:    0x11 (OpCode)
 *  - Bytes 1-2: Wind Speed sint16 (0.001 m/s)
 *  - Bytes 3-4: Grade sint16 (0.01 %)
 *  - Byte 5:    Crr uint8 (0.0001)
 *  - Byte 6:    Cw uint8 (0.01 kg/m)
 */
export function encodeFtmsSimulationParameters(cmd: TrainerSimulationCommand): Buffer {
  const buf = Buffer.alloc(7);
  const windRaw = Math.max(-32768, Math.min(32767, Math.round(cmd.windSpeedMps * 1000)));
  const gradeRaw = Math.max(-20000, Math.min(20000, Math.round(cmd.gradePct * 100)));
  const crrRaw = Math.max(0, Math.min(255, Math.round(cmd.crr * 10000)));
  const cwRaw = Math.max(0, Math.min(255, Math.round(cmd.cw * 100)));

  buf.writeUInt8(0x11, 0);
  buf.writeInt16LE(windRaw, 1);
  buf.writeInt16LE(gradeRaw, 3);
  buf.writeUInt8(crrRaw, 5);
  buf.writeUInt8(cwRaw, 6);
  return buf;
}
