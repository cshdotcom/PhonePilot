// adb 命令封装：所有操作走 adb CLI，兼容 Windows / macOS / Linux
import { spawn } from "node:child_process";

import type { DeviceInfo, UIElement } from "../shared/types";
import { parseUiDump } from "../shared/uidump";

export class AdbError extends Error {
  code: string;
  constructor(message: string, code = "ACTION_FAILED") {
    super(message);
    this.code = code;
  }
}

let adbPath = "adb";

export function setAdbPath(p: string): void {
  adbPath = p || "adb";
}

export function getAdbPath(): string {
  return adbPath;
}

interface RunResult {
  code: number;
  stdout: Buffer;
  stderr: string;
}

function run(args: string[], timeoutMs = 20000, binary = false): Promise<RunResult> {
  return new Promise((resolve, reject) => {
    const child = spawn(adbPath, args, { windowsHide: true });
    const out: Buffer[] = [];
    let err = "";
    const timer = setTimeout(() => {
      child.kill("SIGKILL");
      reject(new AdbError(`adb ${args[0]} 超时（${timeoutMs}ms）`, "ADB_TIMEOUT"));
    }, timeoutMs);
    child.stdout.on("data", (d: Buffer) => out.push(d));
    child.stderr.on("data", (d: Buffer) => {
      err += d.toString("utf-8");
    });
    child.on("error", (e) => {
      clearTimeout(timer);
      reject(new AdbError(`无法启动 adb（${adbPath}）：${e.message}`, "ADB_MISSING"));
    });
    child.on("close", (code) => {
      clearTimeout(timer);
      resolve({ code: code ?? 1, stdout: Buffer.concat(out), stderr: err });
    });
  });
}

async function runText(args: string[], timeoutMs = 20000): Promise<string> {
  const r = await run(args, timeoutMs);
  if (r.code !== 0 && r.stderr) {
    throw new AdbError(r.stderr.trim().slice(0, 400));
  }
  return binaryStrip(r.stdout.toString("utf-8"));
}

/**Windows 下 adb shell 输出的 \r\n 统一处理。*/
function binaryStrip(s: string): string {
  return s.replace(/\r\n/g, "\n");
}

function quote(s: string): string {
  return `'${s.replace(/'/g, "'\\''")}'`;
}

// ---------------- 基础 ----------------
export async function adbVersion(): Promise<string> {
  const v = await runText(["version"]);
  return v.split("\n")[0] || "adb";
}

export async function listDevices(): Promise<DeviceInfo[]> {
  const out = await runText(["devices", "-l"], 15000);
  const devices: DeviceInfo[] = [];
  for (const line of out.split("\n").slice(1)) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    const [serial, ...rest] = trimmed.split(/\s+/);
    if (!serial || serial === "*") continue;
    const status = trimmed.includes("unauthorized") ? "unauthorized" : trimmed.includes("offline") ? "offline" : "online";
    const modelMatch = rest.find((x) => x.startsWith("model:"));
    devices.push({
      serial,
      model: modelMatch ? modelMatch.slice("model:".length) : "",
      android_version: "",
      status: status as DeviceInfo["status"],
    });
  }
  // 补充 Android 版本（在线设备）
  for (const d of devices) {
    if (d.status === "online") {
      try {
        d.android_version = await getProp(d.serial, "ro.build.version.release");
        d.screen_size = (await shellRaw(d.serial, "wm size")).split("\n")[0]?.replace("Physical size:", "").trim();
      } catch {
        /* 忽略单项失败 */
      }
    }
  }
  return devices;
}

export async function getProp(serial: string, key: string): Promise<string> {
  return (await runText(["-s", serial, "shell", "getprop", key])).trim();
}

export async function getProps(serial: string): Promise<Record<string, string>> {
  const out = await runText(["-s", serial, "shell", "getprop"]);
  const props: Record<string, string> = {};
  for (const line of out.split("\n")) {
    const m = line.match(/^\[([^]]+)\]:\s*\[(.*)\]$/);
    if (m) props[m[1]] = m[2];
  }
  return props;
}

// ---------------- 观察 ----------------
export async function screenshot(serial: string): Promise<string> {
  const r = await run(["-s", serial, "exec-out", "screencap", "-p"], 30000);
  if (r.code !== 0) throw new AdbError("截图失败：" + (r.stderr || r.code));
  return r.stdout.toString("base64");
}

export async function uiDump(serial: string): Promise<UIElement[]> {
  const dump = await runText(["-s", serial, "shell", "uiautomator", "dump", "/sdcard/window_dump.xml"], 30000);
  if (!dump.includes("dumped")) {
    // 有些设备直接把 XML 打到 stdout
    if (dump.includes("<hierarchy")) return parseUiDump(dump);
    throw new AdbError("UI 树获取失败: " + dump.slice(0, 200));
  }
  const xml = await runText(["-s", serial, "shell", "cat", "/sdcard/window_dump.xml"]);
  return parseUiDump(xml);
}

export async function foreground(serial: string): Promise<string> {
  const out = await runText(["-s", serial, "shell", "dumpsys", "window", "|", "grep", "-E", quote("mCurrentFocus|mFocusedApp")]);
  const m = out.match(/([a-z0-9._]+)\/[a-zA-Z0-9._]+}/);
  return m ? m[1] : "";
}

export async function screenLocked(serial: string): Promise<boolean> {
  try {
    const out = await runText(["-s", serial, "shell", "dumpsys", "window", "|", "grep", "mDreamingLockscreen"]);
    return out.includes("true");
  } catch {
    return false;
  }
}

export async function currentIme(serial: string): Promise<string> {
  return (await runText(["-s", serial, "shell", "settings", "get", "secure", "default_input_method"])).trim();
}

// ---------------- 输入 ----------------
export async function tap(serial: string, x: number, y: number): Promise<void> {
  await runText(["-s", serial, "shell", "input", "tap", String(x), String(y)]);
}

export async function longpress(serial: string, x: number, y: number, durationMs = 800): Promise<void> {
  await swipeRaw(serial, x, y, x, y, durationMs);
}

async function swipeRaw(serial: string, x1: number, y1: number, x2: number, y2: number, durationMs: number): Promise<void> {
  await runText(["-s", serial, "shell", "input", "swipe", String(x1), String(y1), String(x2), String(y2), String(durationMs)]);
}

export async function swipe(serial: string, x1: number, y1: number, x2: number, y2: number, durationMs = 300): Promise<void> {
  await swipeRaw(serial, x1, y1, x2, y2, durationMs);
}

export function escapeInputText(s: string): string {
  return s.replace(/%/g, "\\%").replace(/'/g, "\\'").replace(/"/g, '\\"').replace(/ /g, "%s");
}

export async function typeText(serial: string, text: string, enter = false): Promise<void> {
  await runText(["-s", serial, "shell", "input", "text", escapeInputText(text)]);
  if (enter) await runText(["-s", serial, "shell", "input", "keyevent", "66"]);
}

const KEYCODES: Record<string, string> = {
  HOME: "3", BACK: "4", RECENTS: "187", ENTER: "66", DELETE: "67", POWER: "26",
  VOLUME_UP: "24", VOLUME_DOWN: "25", TAB: "61", ESC: "111", SPACE: "62",
  DPAD_UP: "19", DPAD_DOWN: "20", DPAD_LEFT: "21", DPAD_RIGHT: "22",
};

export async function keyevent(serial: string, code: string): Promise<void> {
  const name = code.toUpperCase().replace(/^KEYCODE_/, "");
  const mapped = KEYCODES[name] ?? (/^\d+$/.test(name) ? name : null);
  if (!mapped) throw new AdbError(`未知按键: ${code}`);
  await runText(["-s", serial, "shell", "input", "keyevent", mapped]);
}

// ---------------- 应用 ----------------
export async function launchApp(serial: string, pkg: string): Promise<string> {
  return runText(["-s", serial, "shell", "monkey", "-p", pkg, "-c", "android.intent.category.LAUNCHER", "1"]);
}

export async function launchUrl(serial: string, url: string): Promise<string> {
  return runText(["-s", serial, "shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", url]);
}

export async function stopApp(serial: string, pkg: string): Promise<string> {
  return runText(["-s", serial, "shell", "am", "force-stop", pkg]);
}

export async function installApk(serial: string, apkPath: string): Promise<string> {
  const out = await runText(["-s", serial, "install", "-r", apkPath], 300000);
  if (/Failure|Error/i.test(out)) throw new AdbError("安装失败: " + out.slice(0, 300));
  return out.trim() || "Success";
}

export async function uninstallApp(serial: string, pkg: string): Promise<string> {
  return runText(["-s", serial, "uninstall", pkg], 60000);
}

export async function clearData(serial: string, pkg: string): Promise<string> {
  return runText(["-s", serial, "shell", "pm", "clear", pkg]);
}

export async function grantPermission(serial: string, pkg: string, permission: string): Promise<string> {
  return runText(["-s", serial, "shell", "pm", "grant", pkg, permission]);
}

// ---------------- shell（白名单） ----------------
export function checkWhitelist(command: string, whitelist: string[]): boolean {
  const cmd = command.trim();
  return whitelist.some((w) => w.trim() && cmd.startsWith(w.trim()));
}

export async function shellRaw(serial: string, command: string): Promise<string> {
  return runText(["-s", serial, "shell", command], 30000);
}

export async function shell(serial: string, command: string, whitelist: string[]): Promise<{ exit_code: number; output: string }> {
  if (!checkWhitelist(command, whitelist)) {
    throw new AdbError(`命令不在白名单内: ${command}`, "SHELL_NOT_ALLOWED");
  }
  const r = await run(["-s", serial, "shell", command], 30000);
  return { exit_code: r.code, output: binaryStrip(r.stdout.toString("utf-8")).slice(0, 20000) };
}
