import { ChildProcessWithoutNullStreams, spawn } from "node:child_process";

/**
 * Zero-dependency Windows Hardware Scan-Code PWM Throttle Injector.
 *
 * Why this exists:
 * Dirt Town's Format 2 / Extended Luau sandbox exposes `machine.throttle()` as READ-ONLY
 * and binds `[[road_drive]] throttle = "throttle.value"` directly to hardware controls
 * (keyboard / XInput / DirectInput). By pulsing the forward drive scan-code (`0x11` = 'W'
 * or `0x148` = Up Arrow) at 20 Hz with duty cycle = `throttle` [0..1] ONLY while the
 * "Dirt Town" window is focused, Dirt Town's `engine_inertia` + vehicle mass smoothly
 * integrates the pulses into continuous proportional wheel torque—while keeping Xbox
 * controller Left Stick steering and LT / D-Pad braking 100% untouched.
 */
export class WinKeyPwmInjector {
  private worker: ChildProcessWithoutNullStreams | null = null;
  private throttle = 0;
  private pwmTimer: NodeJS.Timeout | null = null;
  private releaseTimeout: NodeJS.Timeout | null = null;
  private keyDown = false;

  constructor(
    private readonly scanCode = 0x11,
    private readonly anyWindow = false
  ) {}

  public start(): void {
    if (process.platform !== "win32" || this.worker) return;

    const psScript = `
$code = @"
using System;
using System.Text;
using System.Runtime.InteropServices;

public static class KickrInput {
    [DllImport("user32.dll")]
    private static extern IntPtr GetForegroundWindow();

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int count);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern uint SendInput(uint nInputs, INPUT[] pInputs, int cbSize);

    [StructLayout(LayoutKind.Sequential)]
    public struct INPUT {
        public uint type;
        public InputUnion U;
    }

    [StructLayout(LayoutKind.Explicit)]
    public struct InputUnion {
        [FieldOffset(0)] public MOUSEINPUT mi;
        [FieldOffset(0)] public KEYBDINPUT ki;
    }

    [StructLayout(LayoutKind.Sequential)]
    public struct MOUSEINPUT {
        public int dx;
        public int dy;
        public uint mouseData;
        public uint dwFlags;
        public uint time;
        public IntPtr dwExtraInfo;
    }

    [StructLayout(LayoutKind.Sequential)]
    public struct KEYBDINPUT {
        public ushort wVk;
        public ushort wScan;
        public uint dwFlags;
        public uint time;
        public IntPtr dwExtraInfo;
    }

    public static bool IsDirtTownActive() {
        IntPtr h = GetForegroundWindow();
        if (h == IntPtr.Zero) return false;
        StringBuilder sb = new StringBuilder(256);
        if (GetWindowText(h, sb, 256) > 0) {
            string title = sb.ToString();
            return title.IndexOf("Dirt Town", StringComparison.OrdinalIgnoreCase) >= 0;
        }
        return false;
    }

    public static void SendScan(ushort scan, bool up) {
        ushort code = (ushort)(scan & 0xFF);
        uint flags = 0x0008u; // KEYEVENTF_SCANCODE
        if ((scan & 0x100) != 0) flags |= 0x0001u; // KEYEVENTF_EXTENDEDKEY
        if (up) flags |= 0x0002u; // KEYEVENTF_KEYUP
        INPUT[] inputs = new INPUT[1];
        inputs[0].type = 1; // INPUT_KEYBOARD
        inputs[0].U.ki.wScan = code;
        inputs[0].U.ki.dwFlags = flags;
        SendInput(1, inputs, Marshal.SizeOf(typeof(INPUT)));
    }
}
"@
Add-Type -TypeDefinition $code -Language CSharp
$held = $false
$scan = [uint16]${this.scanCode}
$anyWin = $${this.anyWindow ? "true" : "false"}
while (($line = [Console]::In.ReadLine()) -ne $null) {
    if ($line -eq "DOWN") {
        if ($anyWin -or [KickrInput]::IsDirtTownActive()) {
            if (-not $held) {
                [KickrInput]::SendScan($scan, $false)
                $held = $true
            }
        } elseif ($held) {
            [KickrInput]::SendScan($scan, $true)
            $held = $false
        }
    } elseif ($line -eq "UP") {
        if ($held) {
            [KickrInput]::SendScan($scan, $true)
            $held = $false
        }
    } elseif ($line -eq "QUIT") {
        if ($held) {
            [KickrInput]::SendScan($scan, $true)
            $held = $false
        }
        break
    }
}
`;

    this.worker = spawn(
      "powershell.exe",
      ["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", psScript],
      { stdio: "pipe", windowsHide: true }
    );
    this.worker.on("error", () => {
      this.worker = null;
    });

    // 20 Hz (50 ms) PWM window
    const periodMs = 50;
    this.pwmTimer = setInterval(() => {
      if (!this.worker) return;
      if (this.releaseTimeout) {
        clearTimeout(this.releaseTimeout);
        this.releaseTimeout = null;
      }

      const duty = Math.max(0, Math.min(1, this.throttle));
      if (duty <= 0.02) {
        this.sendKeyUp();
        return;
      }
      if (duty >= 0.96) {
        this.sendKeyDown();
        return;
      }

      const onMs = Math.max(6, Math.round(periodMs * duty));
      this.sendKeyDown();
      this.releaseTimeout = setTimeout(() => {
        this.sendKeyUp();
      }, onMs);
    }, periodMs);
  }

  public setThrottle(value: number): void {
    this.throttle = Math.max(0, Math.min(1, value));
    if (this.throttle <= 0.01) {
      this.sendKeyUp();
    }
  }

  private sendKeyDown(): void {
    if (!this.worker || !this.worker.stdin.writable) return;
    this.worker.stdin.write("DOWN\n");
    this.keyDown = true;
  }

  private sendKeyUp(): void {
    if (!this.worker || !this.worker.stdin.writable) return;
    if (this.keyDown) {
      this.worker.stdin.write("UP\n");
      this.keyDown = false;
    }
  }

  public stop(): void {
    if (this.pwmTimer) {
      clearInterval(this.pwmTimer);
      this.pwmTimer = null;
    }
    if (this.releaseTimeout) {
      clearTimeout(this.releaseTimeout);
      this.releaseTimeout = null;
    }
    if (this.worker && this.worker.stdin.writable) {
      try {
        this.worker.stdin.write("QUIT\n");
        this.worker.stdin.end();
      } catch {
        // ignore shutdown errors
      }
    }
    this.worker = null;
    this.keyDown = false;
  }
}
