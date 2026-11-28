// 与主进程 IPC 的类型化封装
import React from "react";

export interface PPApi {
  invoke(channel: string, data?: unknown): Promise<any>;
  on(channel: string, cb: (payload: any) => void): () => void;
}

export const pp = (window as any).pp as PPApi | undefined;

export async function call<T = any>(channel: string, data?: unknown): Promise<T> {
  if (!pp) throw new Error("IPC 桥不可用（非 Electron 环境）");
  return (await pp.invoke(channel, data)) as T;
}

export function listen(channel: string, cb: (payload: any) => void): () => void {
  if (!pp) return () => undefined;
  return pp.on(channel, cb);
}

// ---------------- 通用小组件 ----------------
export function Badge(props: { text: string }) {
  return <span className={`badge ${props.text || ""}`}>{props.text || "-"}</span>;
}

export function Empty(props: { text: string }) {
  return <div className="empty">{props.text}</div>;
}

export function Field(props: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <div className="field">
      <label className="lbl">{props.label}</label>
      {props.children}
      {props.hint ? <div className="hint" style={{ marginTop: 4 }}>{props.hint}</div> : null}
    </div>
  );
}

export function Modal(props: { title: string; onClose: () => void; children: React.ReactNode; wide?: boolean }) {
  React.useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && props.onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [props]);
  return (
    <div className="modal-mask" onMouseDown={(e) => e.target === e.currentTarget && props.onClose()}>
      <div className="modal" style={props.wide ? { maxWidth: 900 } : undefined}>
        <h3>{props.title}</h3>
        {props.children}
      </div>
    </div>
  );
}

export function useToast() {
  const [msg, setMsg] = React.useState("");
  const timer = React.useRef(0);
  const toast = (m: string) => {
    setMsg(m);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setMsg(""), 2600);
  };
  const node = msg ? <div className="toast">{msg}</div> : null;
  return { toast, node };
}

// ---------------- 事件订阅 Hook ----------------
export function useEvent(type: string, cb: (data: any) => void): void {
  const ref = React.useRef(cb);
  ref.current = cb;
  React.useEffect(() => {
    return listen("pp:event", (payload: any) => {
      if (payload?.type === type) ref.current(payload.data);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [type]);
}

// ---------------- 常量 ----------------
export const MODE_LABEL: Record<string, string> = {
  cloud: "云端托管",
  local: "本地配置",
  sync: "服务端同步",
};

export const LINK_LABEL: Record<string, string> = {
  connected: "已连接",
  connecting: "连接中",
  disconnected: "未连接",
};
