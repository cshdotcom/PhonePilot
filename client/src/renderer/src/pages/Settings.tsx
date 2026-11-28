// 设置：服务端绑定（地址 → 登录 → 自动获得 ID）/ 配置模式 / 本地 AI / adb / 同步与控制策略
import React, { useEffect, useState } from "react";
import { Badge, Empty, Field, Modal, call, useEvent, useToast } from "../bridge";
import type { AppInfo } from "../App";

export default function Settings(props: { info: AppInfo | null; reload: () => void }) {
  const info = props.info;
  const [config, setConfig] = useState<any>(null);
  const [loginOpen, setLoginOpen] = useState(false);
  const { toast, node } = useToast();

  const reload = React.useCallback(() => {
    call<any>("config:get").then(setConfig).catch((e: any) => toast(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    reload();
  }, [reload]);

  useEvent("config-push", () => {
    toast("收到云端下发的配置，已应用（云端托管模式）");
    reload();
    props.reload();
  });

  if (!info || !config) return <Empty text="加载中..." />;

  return (
    <div>
      {node}
      <h2 className="page-title">设置</h2>

      {/* 服务端绑定 */}
      <div className="card">
        <strong>服务端</strong>
        <p className="hint" style={{ marginTop: 6 }}>
          填写自部署 PhonePilot 服务端地址并登录，即可将本客户端绑定到服务端：登录成功后自动获得客户端 ID，
          服务端可对客户端下发配置（AI / 数据策略）并进行在线控制。
        </p>
        <div className="row" style={{ marginTop: 10 }}>
          {info.bound ? (
            <>
              <Badge text={info.linkState === "connected" ? "online" : "offline"} />
              <span className="hint">{info.server.url} · 客户端 ID #{info.server.clientId} · 账号 {info.server.username}</span>
            </>
          ) : (
            <span className="hint">未绑定服务端（当前为完全本地模式）</span>
          )}
          <span className="spacer" />
          {info.bound ? (
            <button className="btn ghost" onClick={() => setLoginOpen(true)}>重新绑定</button>
          ) : (
            <button className="btn" onClick={() => setLoginOpen(true)}>配置服务端地址并登录</button>
          )}
        </div>
      </div>

      {/* 配置模式 */}
      <ModeCard info={info} reload={props.reload} toast={toast} />

      {/* 本地 AI 配置 */}
      <LocalAICard config={config} onSaved={reload} toast={toast} />

      {/* 本地设备与安全 */}
      <LocalCard config={config} onSaved={reload} toast={toast} />

      <div className="card">
        <strong>关于</strong>
        <div className="hint" style={{ marginTop: 6 }}>
          PhonePilot Client v{info.version} · {info.platform} · 客户端 UID <code className="pill">{info.uid}</code>
          <br />MIT 开源 · 数据脱敏后加密同步 · 本地密钥用系统钥匙串加密存储
        </div>
      </div>

      {loginOpen ? (
        <LoginModal
          info={info}
          onClose={() => setLoginOpen(false)}
          onDone={() => { setLoginOpen(false); props.reload(); reload(); }}
        />
      ) : null}
    </div>
  );
}

function ModeCard(props: { info: AppInfo; reload: () => void; toast: (m: string) => void }) {
  const modes = [
    { key: "local", label: "本地配置", desc: "使用本地配置，不与服务端同步任何数据" },
    { key: "sync", label: "服务端同步", desc: "本地配置 + 任务/运行记录脱敏后同步服务端（加密存储），允许在线控制" },
    { key: "cloud", label: "云端托管", desc: "配置由服务端统一下发；本地数据默认隐藏；数据仍脱敏加密同步" },
  ];
  const [busy, setBusy] = useState(false);

  const pick = async (mode: string) => {
    setBusy(true);
    try {
      await call("config:setMode", mode);
      props.toast(`已切换到「${mode === "local" ? "本地配置" : mode === "sync" ? "服务端同步" : "云端托管"}」`);
      props.reload();
    } catch (e: any) {
      props.toast(e.message);
    }
    setBusy(false);
  };

  return (
    <div className="card" style={{ marginTop: 14 }}>
      <strong>配置模式</strong>
      <div className="grid cols-3" style={{ marginTop: 10 }}>
        {modes.map((m) => (
          <button
            key={m.key}
            className={`btn ${props.info.mode === m.key ? "" : "ghost"}`}
            disabled={busy}
            onClick={() => pick(m.key)}
            style={{ textAlign: "left" }}
          >
            <div><strong>{m.label}</strong>{props.info.mode === m.key ? " ✓" : ""}</div>
            <div className="hint">{m.desc}</div>
          </button>
        ))}
      </div>
    </div>
  );
}

function LocalAICard(props: { config: any; onSaved: () => void; toast: (m: string) => void }) {
  const ai = props.config?.local?.ai;
  const [baseUrl, setBaseUrl] = useState(ai?.baseUrl || "");
  const [model, setModel] = useState(ai?.model || "");
  const [apiKey, setApiKey] = useState("");
  const [maxTokens, setMaxTokens] = useState(ai?.maxTokens || 1024);
  const [timeoutSec, setTimeoutSec] = useState(ai?.timeoutSeconds || 60);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    setBusy(true);
    try {
      await call("config:setLocal", { ai: { baseUrl, model, maxTokens: Number(maxTokens), timeoutSeconds: Number(timeoutSec), ...(apiKey ? { apiKey } : {}) } });
      props.toast("本地 AI 配置已保存（API Key 加密存储）");
      setApiKey("");
      props.onSaved();
    } catch (e: any) {
      props.toast(e.message);
    }
    setBusy(false);
  };

  const test = async () => {
    setBusy(true);
    try {
      const r = await call<any>("ai:test");
      props.toast(`AI 连通正常：${r.reply}`);
    } catch (e: any) {
      props.toast(e.message);
    }
    setBusy(false);
  };

  return (
    <div className="card" style={{ marginTop: 14 }}>
      <strong>本地 AI 配置（OpenAI 兼容：OpenAI / DeepSeek / Qwen / GLM 等）</strong>
      <div className="grid cols-2" style={{ marginTop: 10 }}>
        <Field label="Base URL"><input className="inp" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder="https://api.openai.com/v1" /></Field>
        <Field label="模型"><input className="inp" value={model} onChange={(e) => setModel(e.target.value)} placeholder="gpt-4o-mini" /></Field>
        <Field label="API Key" hint={ai?.apiKeyEnc ? "已保存（加密），留空表示不修改" : "未设置"}>
          <input className="inp" type="password" value={apiKey} onChange={(e) => setApiKey(e.target.value)} placeholder="sk-..." />
        </Field>
        <div className="row">
          <Field label="Max Tokens"><input className="inp" type="number" value={maxTokens} onChange={(e) => setMaxTokens(Number(e.target.value))} /></Field>
          <Field label="超时（秒）"><input className="inp" type="number" value={timeoutSec} onChange={(e) => setTimeoutSec(Number(e.target.value))} /></Field>
        </div>
      </div>
      <div className="row" style={{ marginTop: 10 }}>
        <button className="btn" disabled={busy} onClick={save}>{busy ? "保存中..." : "保存"}</button>
        <button className="btn ghost" disabled={busy} onClick={test}>测试连通性</button>
      </div>
    </div>
  );
}

function LocalCard(props: { config: any; onSaved: () => void; toast: (m: string) => void }) {
  const local = props.config?.local;
  const [adbPath, setAdbPath] = useState(local?.adbPath || "adb");
  const [whitelist, setWhitelist] = useState<string>(String((local?.shellWhitelist || []).join("\n")));
  const [allowControl, setAllowControl] = useState(local?.allowRemoteControl ?? true);
  const [allowPush, setAllowPush] = useState(local?.allowConfigPush ?? true);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    setBusy(true);
    try {
      await call("config:setLocal", {
        adbPath,
        shellWhitelist: whitelist.split("\n").map((s) => s.trim()).filter(Boolean),
        allowRemoteControl: allowControl,
        allowConfigPush: allowPush,
      });
      props.toast("已保存");
      props.onSaved();
    } catch (e: any) {
      props.toast(e.message);
    }
    setBusy(false);
  };

  return (
    <div className="card" style={{ marginTop: 14 }}>
      <strong>本地设备与安全</strong>
      <div className="grid cols-2" style={{ marginTop: 10 }}>
        <Field label="adb 路径" hint="需安装 Android platform-tools；留空则使用 PATH 中的 adb">
          <input className="inp" value={adbPath} onChange={(e) => setAdbPath(e.target.value)} placeholder="adb 或 C:\platform-tools\adb.exe" />
        </Field>
        <Field label="Shell 白名单（前缀匹配，每行一条）">
          <textarea className="inp" rows={5} value={whitelist} onChange={(e) => setWhitelist(e.target.value)} />
        </Field>
      </div>
      <div className="row" style={{ marginTop: 10 }}>
        <label className="hint"><input type="checkbox" checked={allowControl} onChange={(e) => setAllowControl(e.target.checked)} /> 允许服务端远程控制本机设备（含本客户端页面上的手动操作同源）</label>
        <label className="hint"><input type="checkbox" checked={allowPush} onChange={(e) => setAllowPush(e.target.checked)} /> 允许服务端下发配置（云端托管模式）</label>
      </div>
      <div className="row" style={{ marginTop: 10 }}>
        <button className="btn" disabled={busy} onClick={save}>{busy ? "保存中..." : "保存"}</button>
      </div>
    </div>
  );
}

// 登录绑定：配置完服务端地址后弹出登录界面 → 登录成功自动获得客户端 ID
function LoginModal(props: { info: AppInfo; onClose: () => void; onDone: () => void }) {
  const [url, setUrl] = useState(props.info.server.url || "http://127.0.0.1:8000");
  const [username, setUsername] = useState(props.info.server.username || "");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState<{ clientId: number } | null>(null);
  const { toast } = useToast();

  const submit = async () => {
    setError("");
    setBusy(true);
    try {
      const r = await call<any>("server:login", { url, username, password, name: name || undefined });
      setDone({ clientId: r.clientId });
      toast(`绑定成功！客户端 ID：${r.clientId}`);
      setTimeout(props.onDone, 1200);
    } catch (e: any) {
      setError(e.message || String(e));
    }
    setBusy(false);
  };

  return (
    <Modal title="绑定服务端" onClose={props.onClose}>
      {done ? (
        <div className="card" style={{ textAlign: "center" }}>
          <strong style={{ color: "var(--ok, #22c55e)" }}>绑定成功</strong>
          <div className="hint" style={{ marginTop: 8 }}>已自动获得客户端 ID #{done.clientId}，正在连接服务端…</div>
        </div>
      ) : (
        <>
          <Field label="服务端地址" hint="PhonePilot 服务端部署地址（docker compose 或 pip 部署）">
            <input className="inp" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="http://192.168.1.10:8000" />
          </Field>
          <Field label="客户端名称（可选）"><input className="inp" value={name} onChange={(e) => setName(e.target.value)} placeholder="如：书房的 Mac" /></Field>
          <Field label="用户名"><input className="inp" value={username} onChange={(e) => setUsername(e.target.value)} /></Field>
          <Field label="密码"><input className="inp" type="password" value={password} onChange={(e) => setPassword(e.target.value)} onKeyDown={(e) => e.key === "Enter" && submit()} /></Field>
          <div className="hint">登录成功后会自动注册客户端并绑定到该服务端账号；服务端即可对本客户端下发配置、在线控制与接收脱敏数据。</div>
          {error ? <div style={{ color: "var(--danger)", marginTop: 8 }}>{error}</div> : null}
          <div className="modal-actions">
            <button className="btn ghost" onClick={props.onClose}>取消</button>
            <button className="btn" disabled={busy || !url || !username || !password} onClick={submit}>{busy ? "登录中..." : "登录并绑定"}</button>
          </div>
        </>
      )}
    </Modal>
  );
}
