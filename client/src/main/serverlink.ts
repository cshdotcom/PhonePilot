// 服务端连接：登录绑定 / WebSocket 链路 / 云端配置接收 / 远程命令执行 / 脱敏同步
import { app } from "electron";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import WebSocket from "ws";

import * as adb from "./adb";
import { unseal, type Store } from "./store";
import { desensitizeObj } from "../shared/desensitize";
import type { ClientCloudConfig, ClientMessage, DeviceInfo, ServerMessage } from "../shared/types";

export type LinkState = "disconnected" | "connecting" | "connected";

export interface LinkEvents {
  onStateChange: (state: LinkState) => void;
  onConfigPush: (config: ClientCloudConfig) => void;
  onLog: (level: "info" | "warn" | "error", message: string) => void;
}

interface SyncItem {
  kind: "run" | "task" | "device" | "event";
  payload: Record<string, any>;
}

const QUEUE_FILE = "sync-queue.json";
const QUEUE_LIMIT = 500;
const STATUS_INTERVAL_MS = 20_000;

export class ServerLink {
  private ws: WebSocket | null = null;
  private state: LinkState = "disconnected";
  private closedByUser = false;
  private queue: SyncItem[] = [];
  private statusTimer: NodeJS.Timeout | null = null;
  private reconnectTimer: NodeJS.Timeout | null = null;
  private reconnectAttempt = 0;
  private cachedDevices: DeviceInfo[] = [];

  constructor(private store: Store, private events: LinkEvents) {
    const file = path.join(app.getPath("userData"), QUEUE_FILE);
    try {
      this.queue = JSON.parse(fs.readFileSync(file, "utf-8"));
    } catch {
      this.queue = [];
    }
  }

  get currentState(): LinkState {
    return this.state;
  }

  // ---------------- 生命周期 ----------------
  restart(): void {
    this.stop();
    this.connect();
  }

  stop(): void {
    this.closedByUser = true;
    if (this.statusTimer) clearInterval(this.statusTimer);
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer);
    if (this.ws) {
      try {
        this.ws.close(1000, "客户端主动断开");
      } catch {
        /* ignore */
      }
      this.ws = null;
    }
    this.setState("disconnected");
  }

  /**根据模式自动决定是否连接：本地配置模式默认不连服务端。*/
  autoStart(): void {
    const mode = this.store.data.mode;
    if (mode === "local") {
      this.events.onLog("info", "当前为本地配置模式：不与服务端同步（仍可手动连接）");
      this.stop();
      return;
    }
    if (!this.store.isBound) {
      this.events.onLog("info", "尚未绑定服务端：设置 → 服务端 → 填写地址并登录");
      return;
    }
    this.connect();
  }

  connect(): void {
    if (this.ws || !this.store.isBound) return;
    this.closedByUser = false;
    const { url, clientId } = this.store.data.server;
    const secret = unseal(this.store.data.server.secretEnc);
    const wsBase = url.replace(/^http/, "ws").replace(/\/+$/, "");
    this.setState("connecting");
    const ws = new WebSocket(`${wsBase}/api/v1/client-link?client_id=${clientId}&secret=${encodeURIComponent(secret)}`);
    this.ws = ws;

    ws.on("open", () => {
      this.reconnectAttempt = 0;
      this.setState("connected");
      this.events.onLog("info", `已连接服务端 ${url}（客户端 ID ${clientId}）`);
      this.sendHello();
      this.flushQueue();
      if (this.statusTimer) clearInterval(this.statusTimer);
      this.statusTimer = setInterval(() => this.pushStatus(), STATUS_INTERVAL_MS);
    });

    ws.on("message", (raw) => {
      try {
        this.handleMessage(JSON.parse(String(raw)) as ServerMessage);
      } catch (e) {
        this.events.onLog("warn", `消息处理异常: ${e}`);
      }
    });

    ws.on("close", () => {
      if (this.statusTimer) clearInterval(this.statusTimer);
      this.ws = null;
      this.setState("disconnected");
      if (!this.closedByUser && this.store.data.mode !== "local") {
        const delay = Math.min(30, 2 ** this.reconnectAttempt++);
        this.events.onLog("info", `与服务端断开，${delay}s 后重连...`);
        this.reconnectTimer = setTimeout(() => this.connect(), delay * 1000);
      }
    });

    ws.on("error", (e) => {
      this.events.onLog("warn", `连接错误: ${e.message}`);
    });
  }

  // ---------------- 发送 ----------------
  private send(msg: ClientMessage): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(msg));
    }
  }

  private sendHello(): void {
    this.send({
      t: "hello",
      uid: this.store.data.uid,
      platform: process.platform === "win32" ? "windows" : process.platform === "darwin" ? "macos" : "linux",
      app_version: app.getVersion(),
      mode: this.store.data.mode,
      config_revision: this.store.cloudRevision(),
      devices: this.cachedDevices,
    });
  }

  async pushStatus(): Promise<void> {
    try {
      this.cachedDevices = await adb.listDevices().catch(() => this.cachedDevices);
    } catch {
      this.cachedDevices = [];
    }
    this.send({ t: "status", mode: this.store.data.mode, devices: this.cachedDevices, app_version: app.getVersion() });
    const data = this.store.effectiveData();
    if (data.syncDevices && (this.store.data.mode === "cloud" || this.store.data.mode === "sync")) {
      // 数据面：设备信息同步（脱敏 + 服务端加密存储）
      this.enqueue("device", { devices: this.cachedDevices.map((d) => ({ ...d })), ts: new Date().toISOString() }, false);
    }
  }

  // ---------------- 接收 ----------------
  private async handleMessage(msg: ServerMessage): Promise<void> {
    switch (msg.t) {
      case "welcome":
        // welcome 到达即认为已建立，hello 在 open 时已发送
        break;
      case "ping":
        this.send({ t: "pong" });
        break;
      case "config.push":
        this.applyCloudConfig(msg.config, msg.revision);
        break;
      case "kick":
        this.events.onLog("warn", `服务端断开连接：${msg.reason || ""}`);
        this.closedByUser = true;
        this.stop();
        break;
      case "cmd":
        await this.handleCommand(msg.id, msg.action, msg.args || {});
        break;
    }
  }

  private applyCloudConfig(config: ClientCloudConfig, revision: string): void {
    if (!this.store.data.local.allowConfigPush) {
      this.events.onLog("warn", "收到云端配置下发，但本客户端已关闭「允许配置下发」（设置 → 同步与控制）");
      return;
    }
    this.store.writeCloud({ ...config, revision });
    // 云端下发 → 进入云端托管模式（本地数据默认隐藏）
    this.store.save({ mode: "cloud" });
    this.events.onLog("info", `已应用云端下发配置（版本 ${revision}），当前模式：云端托管`);
    this.events.onConfigPush(config);
    this.send({ t: "status", mode: "cloud", devices: this.cachedDevices, app_version: app.getVersion() });
  }

  private ok(id: string, data: Record<string, any> = {}): void {
    this.send({ t: "cmd.result", id, ok: true, data });
  }

  private fail(id: string, code: string, message: string): void {
    this.send({ t: "cmd.result", id, ok: false, error: { code, message } });
  }

  private async handleCommand(id: string, action: string, args: Record<string, any>): Promise<void> {
    const dataPolicy = this.store.effectiveData();
    const controlActions = new Set([
      "tap", "longpress", "swipe", "type", "keyevent", "launch", "launch_url", "stop_app",
      "install", "uninstall", "clear_data", "grant", "shell", "set_mode", "sync_now",
    ]);
    if (controlActions.has(action) && !dataPolicy.allowRemoteControl) {
      this.fail(id, "REMOTE_CONTROL_DISABLED", "客户端已禁止远程控制");
      return;
    }
    if ((action === "screenshot" || action === "observe" || action === "ui_dump") && !dataPolicy.allowRemoteScreenshot) {
      this.fail(id, "SCREENSHOT_DISABLED", "云端策略已禁止远程截图");
      return;
    }
    const serial = String(args.serial || "");
    try {
      switch (action) {
        case "adb_version":
          return this.ok(id, { version: await adb.adbVersion() });
        case "list_devices": {
          const devices = await adb.listDevices();
          this.cachedDevices = devices;
          return this.ok(id, { devices });
        }
        case "get_props":
          return this.ok(id, { props: await adb.getProps(serial) });
        case "screenshot":
          return this.ok(id, { png_base64: await adb.screenshot(serial), size: 0 });
        case "ui_dump":
          return this.ok(id, { elements: await adb.uiDump(serial) });
        case "observe": {
          const [png, elements, fg, locked, ime] = await Promise.all([
            adb.screenshot(serial).catch(() => ""),
            adb.uiDump(serial).catch(() => []),
            adb.foreground(serial).catch(() => ""),
            adb.screenLocked(serial).catch(() => false),
            adb.currentIme(serial).catch(() => ""),
          ]);
          return this.ok(id, {
            png_base64: png, elements, foreground: fg, locked,
            screen_on: true, orientation: "portrait", ime,
            width: 1080, height: 1920,
          });
        }
        case "tap":
          await adb.tap(serial, Number(args.x), Number(args.y));
          return this.ok(id, {});
        case "longpress":
          await adb.longpress(serial, Number(args.x), Number(args.y), Number(args.duration_ms || 800));
          return this.ok(id, {});
        case "swipe":
          await adb.swipe(serial, Number(args.x1), Number(args.y1), Number(args.x2), Number(args.y2), Number(args.duration_ms || 300));
          return this.ok(id, {});
        case "type":
          await adb.typeText(serial, String(args.text ?? ""), Boolean(args.enter));
          return this.ok(id, {});
        case "keyevent":
          await adb.keyevent(serial, String(args.code || "BACK"));
          return this.ok(id, {});
        case "launch":
          return this.ok(id, { output: await adb.launchApp(serial, String(args.package || "")) });
        case "launch_url":
          return this.ok(id, { output: await adb.launchUrl(serial, String(args.url || "")) });
        case "stop_app":
          return this.ok(id, { output: await adb.stopApp(serial, String(args.package || "")) });
        case "install": {
          const output = await this.installFromUrl(serial, String(args.url || ""));
          return this.ok(id, { output });
        }
        case "uninstall":
          return this.ok(id, { output: await adb.uninstallApp(serial, String(args.package || "")) });
        case "clear_data":
          return this.ok(id, { output: await adb.clearData(serial, String(args.package || "")) });
        case "grant":
          return this.ok(id, { output: await adb.grantPermission(serial, String(args.package || ""), String(args.permission || "")) });
        case "shell": {
          const r = await adb.shell(serial, String(args.command || ""), this.store.data.local.shellWhitelist);
          return this.ok(id, r);
        }
        case "foreground":
          return this.ok(id, { package: await adb.foreground(serial) });
        case "screen_locked":
          return this.ok(id, { locked: await adb.screenLocked(serial) });
        case "ime":
          return this.ok(id, { ime: await adb.currentIme(serial) });
        case "set_mode": {
          // 服务端远程切换客户端模式（须客户端允许远程控制）
          const mode = String(args.mode || "local") as "local" | "cloud" | "sync";
          if (!["local", "cloud", "sync"].includes(mode)) return this.fail(id, "BAD_MODE", `未知模式 ${mode}`);
          this.store.save({ mode });
          this.events.onLog("info", `服务端将模式切换为 ${mode}`);
          this.autoStart();
          return this.ok(id, { mode });
        }
        case "sync_now":
          await this.pushStatus();
          await this.flushQueue();
          return this.ok(id, { flushed: true });
        default:
          return this.fail(id, "UNKNOWN_ACTION", `未知命令: ${action}`);
      }
    } catch (e: any) {
      this.events.onLog("warn", `远程命令 ${action} 失败: ${e.message}`);
      this.fail(id, e.code || "ACTION_FAILED", String(e.message || e));
    }
  }

  /**从服务端签名 URL 下载 APK 并安装到设备。*/
  private async installFromUrl(serial: string, url: string): Promise<string> {
    if (!url) throw new Error("缺少安装包 URL");
    const resp = await fetch(url);
    if (!resp.ok) throw new Error(`下载失败 HTTP ${resp.status}`);
    const buf = Buffer.from(await resp.arrayBuffer());
    const tmp = path.join(os.tmpdir(), `phonepilot-${Date.now()}.apk`);
    fs.writeFileSync(tmp, buf);
    try {
      return await adb.installApk(serial, tmp);
    } finally {
      try {
        fs.unlinkSync(tmp);
      } catch {
        /* ignore */
      }
    }
  }

  // ---------------- 同步（数据面：先脱敏，再发送；离线缓冲） ----------------
  enqueue(kind: SyncItem["kind"], payload: Record<string, any>, immediate = true): void {
    const mode = this.store.data.mode;
    if (mode === "local") return; // 本地配置模式：不同步服务端
    const data = this.store.effectiveData();
    if (kind === "task" && !data.syncTasks) return;
    if (kind === "run" && !data.syncRuns) return;
    if (kind === "device" && !data.syncDevices) return;
    const item: SyncItem = {
      kind,
      payload: desensitizeObj(payload) as Record<string, any>, // 客户端侧脱敏
    };
    this.queue.push(item);
    if (this.queue.length > QUEUE_LIMIT) this.queue.splice(0, this.queue.length - QUEUE_LIMIT);
    this.persistQueue();
    if (immediate) this.flushQueue();
  }

  flushQueue(): void {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return;
    const items = [...this.queue];
    this.queue = [];
    for (const item of items) {
      this.send({ t: "sync", kind: item.kind, payload: item.payload });
    }
    this.persistQueue();
    if (items.length) this.events.onLog("info", `已向服务端同步 ${items.length} 条数据（已脱敏）`);
  }

  private persistQueue(): void {
    try {
      fs.writeFileSync(path.join(app.getPath("userData"), QUEUE_FILE), JSON.stringify(this.queue), "utf-8");
    } catch {
      /* ignore */
    }
  }

  private setState(state: LinkState): void {
    if (this.state !== state) {
      this.state = state;
      this.events.onStateChange(state);
    }
  }
}
