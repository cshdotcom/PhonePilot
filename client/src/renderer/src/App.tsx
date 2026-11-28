// 客户端根组件：概览 / 设备 / 任务 / 运行 / 设置
import React, { useEffect, useState } from "react";
import { Badge, Empty, LINK_LABEL, MODE_LABEL, call, listen } from "./bridge";
import Overview from "./pages/Overview";
import Devices from "./pages/Devices";
import Tasks from "./pages/Tasks";
import Runs from "./pages/Runs";
import Settings from "./pages/Settings";

type Page = "overview" | "devices" | "tasks" | "runs" | "settings";

export interface AppInfo {
  version: string;
  platform: string;
  mode: string;
  linkState: string;
  uid: string;
  bound: boolean;
  server: { url: string; clientId: number; username: string };
  cloudRevision: string;
  dataHidden: boolean;
}

const NAV: Array<{ key: Page; label: string }> = [
  { key: "overview", label: "概览" },
  { key: "devices", label: "设备" },
  { key: "tasks", label: "任务" },
  { key: "runs", label: "运行" },
  { key: "settings", label: "设置" },
];

export default function App() {
  const [booted, setBooted] = useState(false);
  const [info, setInfo] = useState<AppInfo | null>(null);
  const [page, setPage] = useState<Page>("overview");

  const reload = React.useCallback(() => {
    call<AppInfo>("app:info").then(setInfo).catch(() => setInfo(null));
  }, []);

  useEffect(() => {
    reload();
    const off = listen("pp:event", () => reload());
    setBooted(true);
    return off;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (!booted) return <div className="auth-wrap"><Empty text="加载中..." /></div>;

  return (
    <div className="app">
      <div className="sidebar">
        <div className="brand">PhonePilot<small>桌面客户端 v{info?.version}</small></div>
        <div className="nav">
          {NAV.map((n) => (
            <button key={n.key} className={page === n.key ? "active" : ""} onClick={() => setPage(n.key)}>
              {n.label}
            </button>
          ))}
        </div>
        <div className="foot">
          <div style={{ marginBottom: 6 }}>
            {info ? <Badge text={info.linkState === "connected" ? "online" : "offline"} /> : null}
            <span className="hint" style={{ marginLeft: 6 }}>{LINK_LABEL[info?.linkState || "disconnected"]}</span>
          </div>
          <div className="hint">模式：{MODE_LABEL[info?.mode || "local"]}</div>
          <div className="hint" style={{ marginTop: 2 }}>
            {info?.bound ? `已绑定 #${info.server.clientId}` : "未绑定服务端"}
          </div>
        </div>
      </div>
      <div className="main">
        {page === "overview" && <Overview info={info} nav={setPage} reload={reload} />}
        {page === "devices" && <Devices />}
        {page === "tasks" && <Tasks info={info} />}
        {page === "runs" && <Runs info={info} />}
        {page === "settings" && <Settings info={info} reload={reload} />}
      </div>
    </div>
  );
}
