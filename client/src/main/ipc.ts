// IPC 桥：渲染进程 ↔ 主进程（本地设备 / 任务 / 配置 / 服务端连接）
import { app, dialog, ipcMain, shell, type WebContents } from "electron";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import * as adb from "./adb";
import { chat } from "./localai";
import { runMacro, runNaturalLanguage, type MacroTask } from "./tasks";
import { seal, type Store } from "./store";
import { ServerLink } from "./serverlink";

let store: Store;
let link: ServerLink;
let win: WebContents | null = null;
let revealSession = false;

export function initIpc(s: Store, l: ServerLink, contents: WebContents): void {
  store = s;
  link = l;
  win = contents;
  registerHandlers();
}

function emit(type: string, data?: unknown): void {
  if (win && !win.isDestroyed()) {
    win.send("pp:event", { type, data, ts: new Date().toISOString() });
  }
}

// ---------------- 本地数据存取 ----------------
interface DataFile<T> {
  items: T[];
}

function dataPath(name: string): string {
  return path.join(app.getPath("userData"), name);
}

function readData<T>(name: string): DataFile<T> {
  try {
    return JSON.parse(fs.readFileSync(dataPath(name), "utf-8"));
  } catch {
    return { items: [] };
  }
}

function writeData<T>(name: string, data: DataFile<T>): void {
  const tmp = dataPath(name) + ".tmp";
  fs.writeFileSync(tmp, JSON.stringify(data, null, 2), "utf-8");
  fs.renameSync(tmp, dataPath(name));
}

// 云端托管模式下本地数据默认隐藏（可临时显示，会记录事件）
function dataHidden(): boolean {
  return store.data.mode === "cloud" && !revealSession;
}

function registerHandlers(): void {
  // ---------------- 应用与配置 ----------------
  ipcMain.handle("app:info", () => ({
    version: app.getVersion(),
    platform: process.platform,
    mode: store.data.mode,
    linkState: link.currentState,
    uid: store.data.uid,
    bound: store.isBound,
    server: { url: store.data.server.url, clientId: store.data.server.clientId, username: store.data.server.username },
    cloudRevision: store.cloudRevision(),
    dataHidden: dataHidden(),
    adbPath: adb.getAdbPath(),
  }));

  ipcMain.handle("config:get", () => store.snapshot());

  ipcMain.handle("config:setMode", (_e, mode: string) => {
    if (!["local", "cloud", "sync"].includes(mode)) throw new Error(`未知模式 ${mode}`);
    store.save({ mode: mode as any });
    revealSession = false;
    link.autoStart();
    emit("config", { mode });
    void link.pushStatus();
    return store.snapshot();
  });

  ipcMain.handle("config:setLocal", (_e, patch: Record<string, any>) => {
    const local = { ...store.data.local, ...(patch.local || {}) };
    if (patch.ai) {
      const ai = { ...local.ai, ...patch.ai };
      if (typeof patch.ai.apiKey === "string" && patch.ai.apiKey) {
        ai.apiKeyEnc = seal(patch.ai.apiKey); // 仅在填写新值时覆盖
      }
      delete (ai as any).apiKey;
      local.ai = ai;
    }
    if (Array.isArray(patch.shellWhitelist)) local.shellWhitelist = patch.shellWhitelist;
    if (typeof patch.adbPath === "string") {
      local.adbPath = patch.adbPath;
      adb.setAdbPath(local.adbPath);
    }
    store.save({ local });
    emit("config", { local: { ...local, ai: { ...local.ai, apiKeyEnc: undefined } } });
    return store.snapshot();
  });

  // ---------------- 服务端绑定（配置地址 → 弹出登录 → 自动获得 ID 绑定） ----------------
  ipcMain.handle("server:login", async (_e, { url, username, password, name }: { url: string; username: string; password: string; name?: string }) => {
    const base = (url || "").replace(/\/+$/, "");
    if (!/^https?:\/\//.test(base)) throw new Error("服务端地址需以 http:// 或 https:// 开头");
    // 1) 用户登录
    const loginResp = await fetch(`${base}/api/v1/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    });
    if (!loginResp.ok) {
      const err = await loginResp.json().catch(() => null);
      throw new Error(err?.error?.message || `登录失败 (${loginResp.status})`);
    }
    const { token } = (await loginResp.json()) as { token: string };
    // 2) 注册/绑定客户端 → 得到客户端 ID 与一次性 secret
    const regResp = await fetch(`${base}/api/v1/clients/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify({
        uid: store.data.uid,
        name: name || username,
        platform: process.platform === "win32" ? "windows" : process.platform === "darwin" ? "macos" : "linux",
        hostname: os.hostname(),
        app_version: app.getVersion(),
        mode: store.data.mode,
      }),
    });
    if (!regResp.ok) {
      const err = await regResp.json().catch(() => null);
      throw new Error(err?.error?.message || `客户端绑定失败 (${regResp.status})`);
    }
    const reg = (await regResp.json()) as { id: number; uid: string; secret: string };
    // 3) 保存绑定信息（secret 加密存储）
    store.save({
      server: { url: base, clientId: reg.id, username, secretEnc: seal(reg.secret), boundAt: new Date().toISOString() },
    });
    link.restart();
    emit("server", { bound: true, url: base, clientId: reg.id });
    return { ok: true, clientId: reg.id };
  });

  ipcMain.handle("server:logout", () => {
    store.save({ server: { url: "", clientId: 0, username: "", secretEnc: "", boundAt: null } });
    link.stop();
    emit("server", { bound: false });
    return { ok: true };
  });

  ipcMain.handle("server:status", () => ({
    state: link.currentState,
    bound: store.isBound,
    url: store.data.server.url,
    clientId: store.data.server.clientId,
    username: store.data.server.username,
    mode: store.data.mode,
  }));

  // ---------------- 设备 ----------------
  ipcMain.handle("devices:list", async () => {
    const devices = await adb.listDevices();
    return { items: devices, hidden: false };
  });

  ipcMain.handle("device:screenshot", (_e, serial: string) => adb.screenshot(serial));

  ipcMain.handle("device:action", async (_e, { action, args }: { action: string; args: Record<string, any> }) => {
    switch (action) {
      case "tap":
        return adb.tap(args.serial, Number(args.x), Number(args.y));
      case "swipe":
        return adb.swipe(args.serial, Number(args.x1), Number(args.y1), Number(args.x2), Number(args.y2), Number(args.duration_ms || 300));
      case "type":
        return adb.typeText(args.serial, String(args.text ?? ""), Boolean(args.enter));
      case "keyevent":
        return adb.keyevent(args.serial, String(args.code || "BACK"));
      case "launch":
        return adb.launchApp(args.serial, String(args.package || ""));
      case "launch_url":
        return adb.launchUrl(args.serial, String(args.url || ""));
      case "stop_app":
        return adb.stopApp(args.serial, String(args.package || ""));
      case "screenshot":
        return adb.screenshot(args.serial);
      case "ui_dump":
        return { elements: await adb.uiDump(args.serial) };
      case "shell":
        return adb.shell(args.serial, String(args.command || ""), store.data.local.shellWhitelist);
      default:
        throw new Error(`未知操作: ${action}`);
    }
  });

  // 本地安装 APK：主进程原生文件对话框 → adb install
  ipcMain.handle("device:installApk", async (_e, serial: string) => {
    const picked = await dialog.showOpenDialog({
      properties: ["openFile"],
      filters: [{ name: "Android 安装包", extensions: ["apk"] }],
    });
    if (picked.canceled || !picked.filePaths[0]) return { ok: false, cancelled: true };
    const output = await adb.installApk(serial, picked.filePaths[0]);
    return { ok: true, output };
  });

  // ---------------- 任务（本地完整功能；云端托管模式下默认隐藏） ----------------
  ipcMain.handle("tasks:list", () => {
    if (dataHidden()) return { hidden: true, items: [] };
    return { hidden: false, items: readData<MacroTask>("tasks.json").items };
  });

  ipcMain.handle("tasks:save", (_e, task: MacroTask) => {
    const file = readData<MacroTask>("tasks.json");
    const now = new Date().toISOString();
    const saved: MacroTask = {
      ...task,
      id: task.id || crypto.randomUUID(),
      created_at: task.created_at || now,
      updated_at: now,
    };
    const idx = file.items.findIndex((t) => t.id === saved.id);
    if (idx >= 0) file.items[idx] = saved;
    else file.items.unshift(saved);
    writeData("tasks.json", file);
    // 同步任务定义到服务端（脱敏 + 加密存储）
    link.enqueue("task", {
      id: saved.id, name: saved.name, description: saved.description,
      serial: saved.serial, steps: saved.steps, updated_at: saved.updated_at,
    });
    return saved;
  });

  ipcMain.handle("tasks:delete", (_e, id: string) => {
    const file = readData<MacroTask>("tasks.json");
    file.items = file.items.filter((t) => t.id !== id);
    writeData("tasks.json", file);
    return { ok: true };
  });

  ipcMain.handle("tasks:runMacro", (_e, task: MacroTask) => {
    void runMacro(
      task,
      (rec) => emit("run-progress", rec),
      (rec) => {
        pushRun(rec);
        link.enqueue("run", { ...rec });
      }
    );
    return { ok: true };
  });

  ipcMain.handle("tasks:runNL", (_e, { name, prompt, serial, maxSteps }: { name: string; prompt: string; serial: string; maxSteps: number }) => {
    const ai = store.effectiveAI();
    void runNaturalLanguage(
      name || "自然语言任务",
      prompt,
      serial,
      { provider: ai.provider, baseUrl: ai.baseUrl, apiKey: ai.apiKey, model: ai.model, maxTokens: ai.maxTokens, timeoutSeconds: ai.timeoutSeconds },
      maxSteps || 10,
      (rec) => emit("run-progress", rec),
      (rec) => {
        pushRun(rec);
        link.enqueue("run", { ...rec });
      }
    );
    return { ok: true };
  });

  ipcMain.handle("runs:list", () => {
    if (dataHidden()) return { hidden: true, items: [] };
    return { hidden: false, items: readData<RunLite>("runs.json").items };
  });

  // ---------------- 云端托管数据隐藏（默认不可显示，可临时显示） ----------------
  ipcMain.handle("ui:revealLocalData", () => {
    if (store.data.mode !== "cloud") return { revealed: true, mode: store.data.mode };
    revealSession = !revealSession;
    if (revealSession) {
      link.enqueue("event", { type: "local_data_revealed", note: "用户在云端托管模式下临时显示本地数据" });
    }
    return { revealed: revealSession, mode: store.data.mode };
  });

  // ---------------- AI 连通性测试 ----------------
  ipcMain.handle("ai:test", async () => {
    const ai = store.effectiveAI();
    const reply = await chat(ai, "你是连通性测试助手。", "请只回复：ok");
    return { ok: true, reply: reply.slice(0, 100) };
  });

  ipcMain.handle("shell:openPath", (_e, p: string) => {
    void shell.openPath(p);
    return { ok: true };
  });
}

// 运行记录落盘（最多保留 200 条）
interface RunLite {
  id: string;
  taskId: string;
  taskName: string;
  kind: string;
  serial: string;
  status: string;
  steps: unknown[];
  started_at: string;
  finished_at?: string;
  error?: string;
}

function pushRun(rec: RunLite): void {
  const file = readData<RunLite>("runs.json");
  file.items.unshift(rec);
  file.items = file.items.slice(0, 200);
  writeData("runs.json", file);
  emit("runs-changed", { count: file.items.length });
}
