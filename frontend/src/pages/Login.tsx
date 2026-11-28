// 登录页
import React, { useState } from "react";
import { api, setToken } from "../api";
import type { Me } from "../App";

export default function Login(props: { onLogin: (me: Me) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setBusy(true); setError("");
    try {
      const resp = await api.post("/api/v1/auth/login", { username, password });
      setToken(resp.token);
      props.onLogin(resp.user as Me);
    } catch (e: any) {
      setError(e.message);
    } finally { setBusy(false); }
  };

  return (
    <div className="auth-wrap">
      <div className="auth-box">
        <h1>PhonePilot</h1>
        <div className="sub">自部署 Android 自动化平台</div>
        <div className="field">
          <label className="lbl">用户名</label>
          <input className="inp" value={username} onChange={(e) => setUsername(e.target.value)} autoFocus />
        </div>
        <div className="field">
          <label className="lbl">密码</label>
          <input className="inp" type="password" value={password}
            onChange={(e) => setPassword(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && submit()} />
        </div>
        {error ? <div style={{ color: "var(--danger)", marginBottom: 10 }}>{error}</div> : null}
        <button className="btn" disabled={busy || !username || !password} onClick={submit} style={{ width: "100%" }}>
          {busy ? "登录中..." : "登录"}
        </button>
      </div>
    </div>
  );
}
