// 本地配置存储：敏感值（服务端 secret / AI API Key）用系统钥匙串（safeStorage）加密落盘
import { app, safeStorage } from "electron";
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";

import type { ClientCloudConfig, ClientMode } from "../shared/types";

export interface LocalAIConfig {
  provider: string;
  baseUrl: string;
  model: string;
  maxTokens: number;
  timeoutSeconds: number;
}

export interface ClientStore {
  version: number;
  uid: string;
  mode: ClientMode;
  server: {
    url: string;
    clientId: number;
    username: string;
    secretEnc: string;
    boundAt: string | null;
  };
  local: {
    ai: LocalAIConfig & { apiKeyEnc: string };
    adbPath: string;
    shellWhitelist: string[];
    allowRemoteControl: boolean;
    allowConfigPush: boolean;
    syncTasks: boolean;
    syncRuns: boolean;
  };
  cloud: { revision: string; configEnc: string } | null;
  lastUpdated: string;
}

// safeStorage 不可用（如无钥匙串的 Linux）时的降级前缀
const PLAIN_PREFIX = "plain:";

export function seal(plain: string): string {
  if (!plain) return "";
  if (safeStorage.isEncryptionAvailable()) {
    const buf = safeStorage.encryptString(plain);
    return `b64:${buf.toString("base64")}`;
  }
  return PLAIN_PREFIX + Buffer.from(plain, "utf-8").toString("base64");
}

export function unseal(sealed: string): string {
  if (!sealed) return "";
  try {
    if (sealed.startsWith(PLAIN_PREFIX)) {
      return Buffer.from(sealed.slice(PLAIN_PREFIX.length), "base64").toString("utf-8");
    }
    if (sealed.startsWith("b64:")) {
      return safeStorage.decryptString(Buffer.from(sealed.slice(4), "base64"));
    }
  } catch {
    return "";
  }
  return "";
}

export function defaultStore(): ClientStore {
  return {
    version: 2,
    uid: crypto.randomUUID(),
    mode: "local",
    server: { url: "", clientId: 0, username: "", secretEnc: "", boundAt: null },
    local: {
      ai: { provider: "openai", baseUrl: "https://api.openai.com/v1", model: "gpt-4o-mini", maxTokens: 1024, timeoutSeconds: 60, apiKeyEnc: "" },
      adbPath: "adb",
      shellWhitelist: ["dumpsys", "getprop", "wm ", "pm ", "settings ", "df", "cat ", "input ", "am ", "uiautomator", "screencap"],
      allowRemoteControl: true,
      allowConfigPush: true,
      syncTasks: true,
      syncRuns: true,
    },
    cloud: null,
    lastUpdated: new Date().toISOString(),
  };
}

export class Store {
  data: ClientStore;
  private file: string;

  constructor() {
    const dir = app.getPath("userData");
    fs.mkdirSync(dir, { recursive: true });
    this.file = path.join(dir, "config.json");
    this.data = this.load();
  }

  private load(): ClientStore {
    try {
      const raw = fs.readFileSync(this.file, "utf-8");
      const parsed = JSON.parse(raw) as ClientStore;
      return { ...defaultStore(), ...parsed, local: { ...defaultStore().local, ...parsed.local }, server: { ...defaultStore().server, ...parsed.server } };
    } catch {
      const fresh = defaultStore();
      this.save(fresh);
      return fresh;
    }
  }

  save(next?: Partial<ClientStore>): ClientStore {
    this.data = { ...this.data, ...(next || {}), lastUpdated: new Date().toISOString() };
    const tmp = this.file + ".tmp";
    fs.writeFileSync(tmp, JSON.stringify(this.data, null, 2), "utf-8");
    fs.renameSync(tmp, this.file);
    return this.data;
  }

  get isBound(): boolean {
    return Boolean(this.data.server.url && this.data.server.clientId);
  }

  /**当前生效的 AI 配置：云端托管模式用云端下发配置，否则用本地配置。*/
  effectiveAI(): { provider: string; baseUrl: string; apiKey: string; model: string; maxTokens: number; timeoutSeconds: number } {
    if (this.data.mode === "cloud" && this.data.cloud) {
      const cfg = this.readCloud();
      if (cfg?.ai) {
        return {
          provider: cfg.ai.provider,
          baseUrl: cfg.ai.base_url,
          apiKey: cfg.ai.api_key,
          model: cfg.ai.model,
          maxTokens: cfg.ai.max_tokens,
          timeoutSeconds: cfg.ai.timeout_seconds,
        };
      }
    }
    const ai = this.data.local.ai;
    return {
      provider: ai.provider,
      baseUrl: ai.baseUrl,
      apiKey: unseal(ai.apiKeyEnc),
      model: ai.model,
      maxTokens: ai.maxTokens,
      timeoutSeconds: ai.timeoutSeconds,
    };
  }

  /**当前生效的同步/远程策略：云端托管模式用云端配置，否则用本地设置。*/
  effectiveData(): { syncTasks: boolean; syncRuns: boolean; syncDevices: boolean; allowRemoteScreenshot: boolean; allowRemoteControl: boolean; retentionDays: number } {
    if (this.data.mode === "cloud" && this.data.cloud) {
      const cfg = this.readCloud();
      if (cfg?.data) {
        return {
          syncTasks: cfg.data.sync_tasks,
          syncRuns: cfg.data.sync_runs,
          syncDevices: cfg.data.sync_devices,
          allowRemoteScreenshot: cfg.data.allow_remote_screenshot,
          allowRemoteControl: cfg.data.allow_remote_control,
          retentionDays: cfg.data.retention_days,
        };
      }
    }
    return {
      syncTasks: this.data.local.syncTasks,
      syncRuns: this.data.local.syncRuns,
      syncDevices: true,
      allowRemoteScreenshot: true,
      allowRemoteControl: this.data.local.allowRemoteControl,
      retentionDays: 30,
    };
  }

  writeCloud(config: ClientCloudConfig): void {
    this.save({ cloud: { revision: config.revision, configEnc: seal(JSON.stringify(config)) } });
  }

  readCloud(): ClientCloudConfig | null {
    if (!this.data.cloud?.configEnc) return null;
    try {
      return JSON.parse(unseal(this.data.cloud.configEnc)) as ClientCloudConfig;
    } catch {
      return null;
    }
  }

  cloudRevision(): string {
    return this.data.cloud?.revision || "";
  }

  /**面向 UI 的配置快照（敏感值遮蔽）。*/
  snapshot(): Record<string, unknown> {
    const ai = this.data.local.ai;
    return {
      ...this.data,
      local: { ...this.data.local, ai: { ...ai, apiKeyEnc: undefined, apiKeyMasked: ai.apiKeyEnc ? "(已保存)" : "" } },
      server: { ...this.data.server, secretEnc: undefined, bound: this.isBound },
      effectiveAI: { ...this.effectiveAI(), apiKey: "" },
      cloud: this.data.cloud ? { revision: this.data.cloud.revision } : null,
    };
  }
}
