// 首次启动向导：创建管理员
import React, { useState } from "react";
import { api } from "../api";

export default function Setup(props: { onDone: () => void }) {
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setError("");
    if (password !== confirm) { setError("两次输入的密码不一致"); return; }
    setBusy(true);
    try {
      await api.post("/api/v1/setup", { username, password, seed_examples: true });
      props.onDone();
    } catch (e: any) {
      setError(e.message);
    } finally { setBusy(false); }
  };

  return (
    <div className="auth-wrap">
      <div className="auth-box">
        <h1>PhonePilot</h1>
        <div className="sub">首次启动：创建管理员账号（密码至少 8 位，含字母和数字）</div>
        <div className="field">
          <label className="lbl">管理员用户名</label>
          <input className="inp" value={username} onChange={(e) => setUsername(e.target.value)} />
        </div>
        <div className="field">
          <label className="lbl">密码</label>
          <input className="inp" type="password" value={password} onChange={(e) => setPassword(e.target.value)} />
        </div>
        <div className="field">
          <label className="lbl">确认密码</label>
          <input className="inp" type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)} />
        </div>
        {error ? <div style={{ color: "var(--danger)", marginBottom: 10 }}>{error}</div> : null}
        <button className="btn" disabled={busy || !password} onClick={submit} style={{ width: "100%" }}>
          {busy ? "创建中..." : "创建管理员"}
        </button>
      </div>
    </div>
  );
}
