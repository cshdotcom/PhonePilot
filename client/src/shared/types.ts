// 共享类型：配置模式 / 云端配置 / 设备 / 服务端协议
export type ClientMode = "local" | "cloud" | "sync";

export interface ClientAIConfig {
  provider: string;
  base_url: string;
  api_key: string;
  model: string;
  max_tokens: number;
  timeout_seconds: number;
}

export interface ClientDataConfig {
  sync_tasks: boolean;
  sync_runs: boolean;
  sync_devices: boolean;
  retention_days: number;
  allow_remote_screenshot: boolean;
  allow_remote_control: boolean;
}

export interface ClientCloudConfig {
  ai: ClientAIConfig;
  data: ClientDataConfig;
  revision: string;
  updated_by?: string;
}

export interface DeviceInfo {
  serial: string;
  model: string;
  android_version: string;
  status: "online" | "offline" | "unauthorized";
  screen_size?: string;
}

export interface UIElement {
  index: number;
  text: string;
  desc: string;
  rid: string;
  cls: string;
  pkg: string;
  bounds: [number, number, number, number];
  clickable: boolean;
  checkable: boolean;
  checked: boolean;
}

export interface StepResult {
  action: string;
  args: Record<string, unknown>;
  status: "ok" | "failed" | "skipped";
  thought?: string;
  error?: string;
  ts: string;
}

export interface RunRecord {
  id: string;
  taskId: string;
  taskName: string;
  kind: "macro" | "nl";
  serial: string;
  status: "running" | "succeeded" | "failed" | "cancelled";
  steps: StepResult[];
  started_at: string;
  finished_at?: string;
  error?: string;
}

// ---------------- 服务端协议 ----------------
export type ServerMessage =
  | { t: "welcome"; client_id: number; uid: string; server_version: string }
  | { t: "config.push"; revision: string; config: ClientCloudConfig }
  | { t: "cmd"; id: string; action: string; args: Record<string, any> }
  | { t: "ping"; ts: number }
  | { t: "kick"; reason: string };

export type ClientMessage =
  | {
      t: "hello";
      uid: string;
      platform: string;
      app_version: string;
      mode: ClientMode;
      config_revision: string;
      devices: DeviceInfo[];
    }
  | { t: "status"; mode: ClientMode; devices: DeviceInfo[]; app_version: string }
  | { t: "cmd.result"; id: string; ok: boolean; data?: Record<string, any>; error?: { code: string; message: string } }
  | { t: "sync"; kind: "run" | "task" | "device" | "event"; payload: Record<string, any> }
  | { t: "pong" };

export const DEFAULT_DATA_CONFIG: ClientDataConfig = {
  sync_tasks: true,
  sync_runs: true,
  sync_devices: true,
  retention_days: 30,
  allow_remote_screenshot: true,
  allow_remote_control: true,
};
