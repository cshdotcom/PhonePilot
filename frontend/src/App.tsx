// 应用根组件：登录态 + 侧边导航 + 页面切换
import React, { useEffect, useState } from "react";
import { api, authToken, clearToken } from "./api";
import { Empty } from "./ui";
import Setup from "./pages/Setup";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import Devices from "./pages/Devices";
import Clients from "./pages/Clients";
import Tasks from "./pages/Tasks";
import Runs, { RunDetail } from "./pages/Runs";
import Schedules from "./pages/Schedules";
import Approvals from "./pages/Approvals";
import Settings from "./pages/Settings";
import Audit from "./pages/Audit";
import AppCards from "./pages/AppCards";

export type Page =
  | "dashboard" | "devices" | "clients" | "tasks" | "runs" | "runDetail"
  | "schedules" | "approvals" | "settings" | "audit" | "appcards";

export interface Me { id: number; username: string; role: string }

const NAV: Array<{ key: Page; label: string }> = [
  { key: "dashboard", label: "仪表盘" },
  { key: "devices", label: "设备" },
  { key: "clients", label: "客户端" },
  { key: "tasks", label: "任务" },
  { key: "runs", label: "运行" },
  { key: "schedules", label: "调度" },
  { key: "approvals", label: "审批" },
  { key: "appcards", label: "应用卡片" },
  { key: "audit", label: "审计" },
  { key: "settings", label: "设置" },
];

export default function App() {
  const [booted, setBooted] = useState(false);
  const [needed, setNeeded] = useState(false);
  const [me, setMe] = useState<Me | null>(null);
  const [page, setPage] = useState<Page>("dashboard");
  const [param, setParam] = useState<any>(null);

  useEffect(() => {
    (async () => {
      try {
        const st = await api.get("/api/v1/setup/status");
        setNeeded(!!st.needed);
        if (!st.needed && authToken) {
          try { setMe(await api.get("/api/v1/auth/me")); } catch { /* 未登录 */ }
        }
      } catch {
        /* 网络错误也进入登录页 */
      }
      setBooted(true);
    })();
  }, []);

  const nav = (p: Page, params?: any) => { setPage(p); setParam(params || null); };

  if (!booted) return <div className="auth-wrap"><Empty text="加载中..." /></div>;
  if (needed) return <Setup onDone={() => { setNeeded(false); }} />;
  if (!me) return <Login onLogin={(u) => setMe(u)} />;

  return (
    <div className="app">
      <div className="sidebar">
        <div className="brand">PhonePilot<small>Android 自动化平台</small></div>
        <div className="nav">
          {NAV.map((n) => (
            <button key={n.key} className={page === n.key ? "active" : ""} onClick={() => nav(n.key)}>
              {n.label}
            </button>
          ))}
        </div>
        <div className="foot">
          <div>{me.username} · {me.role}</div>
          <button className="btn ghost small" style={{ marginTop: 8 }} onClick={() => { clearToken(); setMe(null); }}>
            退出登录
          </button>
        </div>
      </div>
      <div className="main">
        {page === "dashboard" && <Dashboard me={me} nav={nav} />}
        {page === "devices" && <Devices me={me} />}
        {page === "clients" && <Clients me={me} />}
        {page === "tasks" && <Tasks me={me} nav={nav} />}
        {page === "runs" && <Runs me={me} nav={nav} />}
        {page === "runDetail" && <RunDetail runId={param?.runId} me={me} nav={nav} />}
        {page === "schedules" && <Schedules me={me} />}
        {page === "approvals" && <Approvals me={me} />}
        {page === "appcards" && <AppCards me={me} />}
        {page === "audit" && <Audit me={me} />}
        {page === "settings" && <Settings me={me} />}
      </div>
    </div>
  );
}
