// 通用 UI 组件
import React, { useEffect, useRef, useState } from "react";

export function Card(props: { children: React.ReactNode; className?: string }) {
  return <div className={`card ${props.className || ""}`}>{props.children}</div>;
}

export function Stat(props: { label: string; value: React.ReactNode; sub?: string }) {
  return (
    <div className="card stat">
      <div className="label">{props.label}</div>
      <div className="value">{props.value}</div>
      {props.sub ? <div className="sub">{props.sub}</div> : null}
    </div>
  );
}

export function Badge(props: { text: string }) {
  const cls = props.text || "";
  return <span className={`badge ${cls}`}>{props.text || "-"}</span>;
}

export function Modal(props: { title: string; onClose: () => void; children: React.ReactNode; wide?: boolean }) {
  useEffect(() => {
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

export function Field(props: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <div className="field">
      <label className="lbl">{props.label}</label>
      {props.children}
      {props.hint ? <div className="hint" style={{ marginTop: 4 }}>{props.hint}</div> : null}
    </div>
  );
}

export function Empty(props: { text: string }) {
  return <div className="empty">{props.text}</div>;
}

export function useToast() {
  const [msg, setMsg] = useState<string>("");
  const timer = useRef<number>(0);
  const toast = (m: string) => {
    setMsg(m);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setMsg(""), 2600);
  };
  const node = msg ? <div className="toast">{msg}</div> : null;
  return { toast, node };
}

// 简单数据加载 hook：可轮询
export function useData<T>(loader: () => Promise<T>, deps: any[] = [], intervalMs = 0) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const alive = useRef(true);
  const load = React.useCallback(async () => {
    try {
      const d = await loader();
      if (alive.current) { setData(d); setError(""); }
    } catch (e: any) {
      if (alive.current) setError(e.message || String(e));
    } finally {
      if (alive.current) setLoading(false);
    }
  }, deps); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    alive.current = true;
    load();
    let t = 0;
    if (intervalMs > 0) t = window.setInterval(load, intervalMs);
    return () => { alive.current = false; window.clearInterval(t); };
  }, [load, intervalMs]);
  return { data, error, loading, reload: load };
}
