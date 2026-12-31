import { EventEmitter } from "node:events";
import {
  encodeFtmsRequestControl,
  encodeFtmsSimulationParameters,
  encodeFtmsStartOrResume,
  parseIndoorBikeData,
} from "../protocols/ftms.js";
import {
  ITrainerAdapter,
  TrainerAdapterEvents,
  TrainerSimulationCommand,
} from "../types.js";

/**
 * Pluggable Bluetooth Low Energy (BLE FTMS `0x1826`) Adapter (`--ble`).
 *
 * Uses dynamic runtime loading of `@stoprocent/noble` or `@abandonware/noble` so that
 * default Windows installations don't require native C++ `node-gyp` or WinUSB Zadig
 * drivers unless BLE mode is explicitly chosen over Wi-Fi WFTNP.
 */
export class BleFtmsTrainerAdapter
  extends EventEmitter<TrainerAdapterEvents>
  implements ITrainerAdapter
{
  public readonly protocol = "ble-ftms" as const;
  private connected = false;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  private peripheral: any = null;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  private controlPointChar: any = null;
  private lastWriteMs = 0;

  public get isConnected(): boolean {
    return this.connected;
  }

  public async connect(): Promise<void> {
    if (this.connected) return;

    // Dynamically import optional BLE stack so default WFTNP / Mock requires zero native modules
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    let nobleMod: any = null;
    for (const pkg of ["@stoprocent/noble", "@abandonware/noble"]) {
      try {
        nobleMod = await import(pkg);
        break;
      } catch {
        // try next optional package
      }
    }

    if (!nobleMod) {
      throw new Error(
        "BLE FTMS mode requires an optional BLE library (`npm install @stoprocent/noble`). " +
          "Tip: On Windows, Wahoo Kickr Core 2 works out-of-the-box with zero drivers over Wi-Fi (`npm start` using WFTNP)!"
      );
    }

    const noble = nobleMod.default ?? nobleMod;

    await new Promise<void>((resolve, reject) => {
      const timeout = setTimeout(() => {
        noble.stopScanning?.();
        reject(new Error("BLE scan timed out waiting for FTMS (0x1826) Kickr Core 2"));
      }, 12000);

      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const onDiscover = async (peripheral: any) => {
        const name: string = peripheral?.advertisement?.localName ?? "FTMS Bike Trainer";
        clearTimeout(timeout);
        noble.off?.("discover", onDiscover);
        await noble.stopScanningAsync?.();

        try {
          await peripheral.connectAsync();
          this.peripheral = peripheral;
          const { characteristics } = await peripheral.discoverSomeServicesAndCharacteristicsAsync(
            ["1826"],
            ["2ad2", "2ad9"]
          );

          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          const bikeData = characteristics.find((c: any) => c.uuid.toLowerCase().includes("2ad2"));
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          const cp = characteristics.find((c: any) => c.uuid.toLowerCase().includes("2ad9"));
          if (!bikeData || !cp) {
            throw new Error("Trainer missing FTMS 0x2AD2 or 0x2AD9 characteristics");
          }

          this.controlPointChar = cp;
          await cp.subscribeAsync?.().catch(() => {});
          await cp.writeAsync(encodeFtmsRequestControl(), false);
          await cp.writeAsync(encodeFtmsStartOrResume(), false);

          bikeData.on("data", (buf: Buffer) => {
            const parsed = parseIndoorBikeData(buf);
            this.emit("sample", {
              watts: parsed.watts ?? 0,
              cadenceRpm: parsed.cadenceRpm ?? 0,
              speedKmh: parsed.speedKmh,
              timestampMs: Date.now(),
              source: "ble-ftms",
            });
          });
          await bikeData.subscribeAsync();

          peripheral.once("disconnect", () => {
            this.connected = false;
            this.emit("disconnected", "BLE peripheral disconnected");
          });

          this.connected = true;
          this.emit("connected", name);
          resolve();
        } catch (err) {
          reject(err instanceof Error ? err : new Error(String(err)));
        }
      };

      noble.on("discover", onDiscover);
      if (noble._state === "poweredOn" || noble.state === "poweredOn") {
        noble.startScanning(["1826"], false);
      } else {
        noble.once("stateChange", (state: string) => {
          if (state === "poweredOn") {
            noble.startScanning(["1826"], false);
          } else {
            clearTimeout(timeout);
            reject(new Error(`Windows Bluetooth adapter state is '${state}'`));
          }
        });
      }
    });
  }

  public async setSimulation(cmd: TrainerSimulationCommand): Promise<void> {
    if (!this.connected || !this.controlPointChar) return;
    const now = Date.now();
    if (now - this.lastWriteMs < 250) return;
    this.lastWriteMs = now;
    const payload = encodeFtmsSimulationParameters(cmd);
    await this.controlPointChar.writeAsync(payload, false).catch((err: unknown) => {
      this.emit("error", err instanceof Error ? err : new Error(String(err)));
    });
  }

  public async disconnect(): Promise<void> {
    this.connected = false;
    if (this.peripheral) {
      await this.peripheral.disconnectAsync?.().catch(() => {});
      this.peripheral = null;
    }
  }
}
