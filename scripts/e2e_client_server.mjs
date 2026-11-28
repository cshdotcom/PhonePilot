#!/usr/bin/env node
// E2E 冒烟：真实网络下的 服务端 ↔ 客户端 协议全链路验证
// 运行：node scripts/e2e_client_server.mjs（需先在 client/ 执行 npm install）
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "..");
const require = createRequire(import.meta.url);
const WebSocket = require(path.join(ROOT, "client/node_modules/ws/index.js"));

const PORT = process.env.E2E_PORT ? Number(process.env.E2E_PORT) : 8021;
const BASE = `http://127.0.0.1:${PORT}`;
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "pp-e2e-"));

function log(msg) {
  console.log(`[e2e] ${msg}`);
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function api(method, p, body, token) {
  const headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  const r = await fetch(`${BASE}${p}`, { method, headers, body: body ? JSON.stringify(body) : undefined });
  const text = await r.text();
  let data = null;
  try { data = JSON.parse(text); } catch { data = text; }
  return { status: r.status, data };
}

async function waitHealthy(timeoutMs = 30000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const r = await fetch(`${BASE}/api/v1/health`);
      if (r.ok) return true;
    } catch { /* retry */ }
    await sleep(300);
  }
  return false;
}

const waitRecv = (ws, predicate, timeoutMs = 10000) =>
  new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("等待消息超时")), timeoutMs);
    const on = (raw) => {
      try {
        const msg = JSON.parse(String(raw));
        if (predicate(msg)) {
          clearTimeout(timer);
          ws.off("message", on);
          resolve(msg);
        }
      } catch { /* 忽略非 JSON */ }
    };
    ws.on("message", on);
  });

async function main() {
  // 1) 启动服务端（真实 uvicorn + SQLite）
  const env = {
    ...process.env,
    PHONEPILOT_DATABASE_URL: `sqlite:///${tmp}/e2e.db`,
    PHONEPILOT_SECRET_KEY: "e2e-secret",
    PHONEPILOT_START_WORKER: "0",
    PHONEPILOT_START_SCHEDULER: "0",
    PHONEPILOT_STATIC_DIR: "",
    PHONEPILOT_PORT: String(PORT),
  };
  const server = spawn("python3", ["-m", "uvicorn", "phonepilot.main:create_app", "--factory", "--host", "127.0.0.1", "--port", String(PORT)], {
    cwd: ROOT,
    env,
    stdio: ["ignore", "pipe", "pipe"],
  });
  const logs = [];
  server.stdout.on("data", (d) => logs.push(d.toString()));
  server.stderr.on("data", (d) => logs.push(d.toString()));
  const cleanup = (code) => {
    server.kill("SIGKILL");
    process.exit(code);
  };

  try {
    if (!(await waitHealthy())) {
      console.error(logs.join(""));
      throw new Error("服务端启动失败");
    }
    log("服务端已启动（uvicorn + SQLite）");

    // 2) 初始化管理员并登录
    await api("POST", "/api/v1/setup", { username: "admin", password: "admin12345" });
    const login = await api("POST", "/api/v1/auth/login", { username: "admin", password: "admin12345" });
    const token = login.data.token;
    log(`管理员登录 OK（token ${token.slice(0, 12)}…）`);

    // 3) 客户端注册（登录用户身份 → 得到 ID + secret）
    const reg = await api("POST", "/api/v1/clients/register", {
      uid: "e2e-uid-node-0001", name: "E2E 测试客户端", platform: "linux",
      hostname: os.hostname(), app_version: "1.1.0", mode: "local",
    }, token);
    if (reg.status !== 201) throw new Error("注册失败: " + JSON.stringify(reg.data));
    const { id: clientId, secret } = reg.data;
    log(`客户端绑定 OK（ID ${clientId}，secret ${secret.slice(0, 10)}…）`);

    // 4) WebSocket 网关：hello 上线 + 设备上报
    const ws = new WebSocket(`ws://127.0.0.1:${PORT}/api/v1/client-link?client_id=${clientId}&secret=${encodeURIComponent(secret)}`);
    await new Promise((res, rej) => {
      ws.once("open", res);
      ws.once("error", rej);
      setTimeout(() => rej(new Error("WS 连接超时")), 8000);
    });
    await waitRecv(ws, (m) => m.t === "welcome");
    log("WebSocket 已连接，收到 welcome");
    ws.send(JSON.stringify({
      t: "hello", uid: "e2e-uid-node-0001", platform: "linux", app_version: "1.1.0",
      mode: "sync", config_revision: "",
      devices: [{ serial: "E2E_DEVICE_1", model: "Pixel E2E", android_version: "15", status: "online" }],
    }));

    await sleep(600);
    const list1 = await api("GET", "/api/v1/clients", null, token);
    const me1 = list1.data.items.find((c) => c.id === clientId);
    if (!me1 || me1.status !== "online" || me1.mode !== "sync" || me1.device_count !== 1) {
      throw new Error("客户端在线状态异常: " + JSON.stringify(me1));
    }
    log(`客户端上线 OK（mode=${me1.mode}，设备 ${me1.device_count} 台）`);

    const devices = await api("GET", "/api/v1/devices", null, token);
    const remote = devices.data.items.find((d) => d.source === "client");
    if (!remote || remote.serial !== `E2E_DEVICE_1@c${clientId}`) {
      throw new Error("客户端中继设备未登记: " + JSON.stringify(devices.data.items));
    }
    log(`中继设备登记 OK（serial=${remote.serial}）`);

    // 5) 云端配置下发 → 客户端实时收到 config.push
    const push = api("PUT", `/api/v1/clients/${clientId}/config`, {
      ai: { provider: "openai", base_url: "https://api.openai.com/v1", api_key: "sk-e2e-123456", model: "gpt-4o-mini" },
      data: { sync_tasks: true, sync_runs: true, retention_days: 15 },
    }, token);
    const cfgMsg = await waitRecv(ws, (m) => m.t === "config.push");
    const pushRes = await push;
    if (!pushRes.data.ok || cfgMsg.config.ai.api_key !== "sk-e2e-123456") {
      throw new Error("配置下发失败: " + JSON.stringify(pushRes.data));
    }
    log("云端配置下发 OK（客户端实时收到 config.push）");

    // 6) 远程控制：服务端命令 → 客户端执行 → 回传
    const cmdPromise = api("POST", `/api/v1/clients/${clientId}/commands`, { action: "screenshot", args: {} }, token);
    const cmdMsg = await waitRecv(ws, (m) => m.t === "cmd");
    ws.send(JSON.stringify({ t: "cmd.result", id: cmdMsg.id, ok: true, data: { png_base64: "ZTIy", size: 3 } }));
    const cmdRes = await cmdPromise;
    if (cmdRes.data?.data?.png_base64 !== "ZTIy") throw new Error("远程命令失败: " + JSON.stringify(cmdRes.data));
    log("远程控制 OK（screenshot 命令往返成功）");

    // 7) 设备动作经 RoutingBackend 透明转发
    const tapPromise = api("POST", `/api/v1/devices/${remote.id}/tap`, { x: 500, y: 900 }, token);
    const tapMsg = await waitRecv(ws, (m) => m.t === "cmd" && m.action === "tap");
    if (tapMsg.args.serial !== "E2E_DEVICE_1") throw new Error("tap 命令应使用真实序列号: " + JSON.stringify(tapMsg));
    ws.send(JSON.stringify({ t: "cmd.result", id: tapMsg.id, ok: true, data: {} }));
    const tapRes = await tapPromise;
    if (tapRes.status !== 200) throw new Error("远程设备 tap 失败: " + JSON.stringify(tapRes.data));
    log("远程设备动作 OK（tap 经 RoutingBackend 透明转发）");

    // 8) 脱敏同步：手机号/IMEI 不得明文入库
    ws.send(JSON.stringify({ t: "sync", kind: "run", payload: {
      task: "E2E 同步任务", phone: "13812345678", imei: "123456789012345", status: "succeeded",
    }}));
    await sleep(600);
    const sync = await api("GET", `/api/v1/clients/${clientId}/sync-data?kind=run`, null, token);
    const payload = sync.data.items?.[0]?.payload;
    if (!payload || payload.phone !== "138****5678") throw new Error("同步数据脱敏异常: " + JSON.stringify(sync.data));
    const raw = fs.readFileSync(`${tmp}/e2e.db`, "utf-8");
    for (const secretText of ["13812345678", "123456789012345", "sk-e2e-123456"]) {
      if (raw.includes(secretText)) throw new Error(`敏感值 ${secretText} 以明文出现在数据库文件中！`);
    }
    log("脱敏与加密存储 OK（库文件无明文敏感值）");

    // 9) 断开 → 离线
    ws.close(1000, "e2e done");
    await sleep(700);
    const list2 = await api("GET", "/api/v1/clients", null, token);
    const me2 = list2.data.items.find((c) => c.id === clientId);
    if (me2.status !== "offline") throw new Error("断开后应离线: " + JSON.stringify(me2));
    log("断开离线 OK");

    console.log("\n================ E2E 全链路通过 ================");
    cleanup(0);
  } catch (e) {
    console.error("\n================ E2E 失败 ================");
    console.error(e);
    console.error(logs.slice(-30).join(""));
    cleanup(1);
  }
}

main();
