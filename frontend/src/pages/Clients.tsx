// 客户端管理：列表 / 云端配置下发（单个+批量）/ 在线控制 / 同步数据查看
import React, { useEffect, useState } from "react";
import { api } from "../api";
import { Badge, Empty, Field, Modal, useData, useToast } from "../ui";
import type { Me } from "../App";

const MODE_LABEL: Record<string, string> = {
  cloud: "云端托管",
  local: "本地配置",
  sync: "服务端同步",
};

const PLATFORM_LABEL: Record<string, string> = {
  windows: "Windows",
  macos: "macOS",
  linux: "Linux",
};

export function realSerial(serial: string): string {
  return serial.split("@c")[0];
}

export default function Clients(props: { me: Me }) {
  const { data, reload, loading } = useData<any>(() => api.get("/api/v1/clients"), [], 10000);
  const [detail, setDetail] = useState<any>(null);
  const [batchOpen, setBatchOpen] = useState(false);
  const [registerInfo, setRegisterInfo] = useState<any>(null);
  const { toast, node } = useToast();

  return (
    <div>
      {node}
      <h2 className="page-title">
        客户端
        <span className="spacer" />
        <span className="hint" style={{ alignSelf: "center" }}>Windows / macOS / Linux 桌面客户端</span>
        <button className="btn ghost" onClick={() => setBatchOpen(true)}>批量下发配置</button>
      </h2>

      {loading && !data ? <Empty text="加载中..." /> : null}
      {data && data.items.length === 0 ? (
        <Empty text="暂无已绑定客户端。在客户端「设置 → 服务端」中填写本服务端地址并登录，即可自动绑定。" />
      ) : null}

      {data?.items?.length ? (
        <table className="tbl">
          <thead>
            <tr>
              <th>名称</th><th>平台</th><th>版本</th><th>模式</th><th>状态</th>
              <th>设备</th><th>配置</th><th>最近在线</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((c: any) => (
              <tr key={c.id}>
                <td>
                  <strong>{c.name || "-"}</strong>
                  <div className="hint"><code className="pill">{c.uid.slice(0, 16)}</code></div>
                </td>
                <td>{PLATFORM_LABEL[c.platform] || c.platform || "-"}</td>
                <td>{c.app_version || "-"}</td>
                <td><span className={`badge ${c.mode}`}>{MODE_LABEL[c.mode] || c.mode}</span></td>
                <td><Badge text={c.status} /></td>
                <td>{c.device_count}</td>
                <td>{c.has_config ? <span className="hint">已下发 {c.config_revision ? c.config_revision.slice(0, 10) : ""}</span> : <span className="hint">未配置</span>}</td>
                <td className="hint">{c.last_seen_at ? new Date(c.last_seen_at).toLocaleString() : "-"}</td>
                <td>
                  <button className="btn small" onClick={() => setDetail(c)}>详情 / 控制</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}

      {detail ? (
        <ClientDetailModal
          clientId={detail.id}
          me={props.me}
          onClose={() => setDetail(null)}
          onChanged={() => { reload(); }}
          onSecret={setRegisterInfo}
        />
      ) : null}

      {batchOpen ? (
        <BatchConfigModal
          clients={data?.items || []}
          onClose={() => setBatchOpen(false)}
          onDone={() => { setBatchOpen(false); reload(); toast("批量配置已下发"); }}
        />
      ) : null}

      {registerInfo ? <SecretModal info={registerInfo} onClose={() => setRegisterInfo(null)} /> : null}
    </div>
  );
}

function SecretModal(props: { info: any; onClose: () => void }) {
  return (
    <Modal title="客户端绑定密钥" onClose={props.onClose}>
      <div className="hint" style={{ marginBottom: 8 }}>请立即复制保存，此密钥仅显示一次：</div>
      <pre className="code" style={{ background: "#0f172a", color: "#e2e8f0", padding: 10, borderRadius: 8 }}>{props.info.secret}</pre>
      <div className="hint" style={{ marginTop: 8 }}>客户端 ID：{props.info.id}（uid：{props.info.uid}）</div>
      <div className="modal-actions">
        <button className="btn ghost" onClick={props.onClose}>关闭</button>
        <button className="btn" onClick={() => { navigator.clipboard?.writeText(props.info.secret); }}>复制密钥</button>
      </div>
    </Modal>
  );
}

// ---------------- 详情：概要 / 配置 / 在线控制 / 同步数据 ----------------
function ClientDetailModal(props: { clientId: number; me: Me; onClose: () => void; onChanged: () => void; onSecret: (info: any) => void }) {
  const [tab, setTab] = useState<"info" | "config" | "control" | "sync">("info");
  const { data, reload } = useData<any>(() => api.get(`/api/v1/clients/${props.clientId}`), [props.clientId], 15000);

  return (
    <Modal title={`客户端 · ${data?.name || props.clientId}`} onClose={props.onClose} wide>
      <div className="row" style={{ marginBottom: 12, gap: 6 }}>
        {data ? <Badge text={data.status} /> : null}
        {data ? <span className={`badge ${data.mode}`}>{MODE_LABEL[data.mode] || data.mode}</span> : null}
        <span className="hint">{PLATFORM_LABEL[data?.platform] || data?.platform} · v{data?.app_version || "?"} · {data?.hostname || ""}</span>
        <span className="spacer" />
        {(["info", "config", "control", "sync"] as const).map((t) => (
          <button key={t} className={`btn small ${tab === t ? "" : "ghost"}`} onClick={() => setTab(t)}>
            {t === "info" ? "概要" : t === "config" ? "云端配置" : t === "control" ? "在线控制" : "同步数据"}
          </button>
        ))}
      </div>

      {tab === "info" && data ? <ClientInfoTab client={data} me={props.me} onChanged={reload} onClose={props.onClose} onSecret={props.onSecret} /> : null}
      {tab === "config" && data ? <ClientConfigTab clientId={props.clientId} onChanged={props.onChanged} /> : null}
      {tab === "control" && data ? <ClientControlTab clientId={props.clientId} client={data} /> : null}
      {tab === "sync" ? <ClientSyncTab clientId={props.clientId} /> : null}
    </Modal>
  );
}

function ClientInfoTab(props: { client: any; me: Me; onChanged: () => void; onClose: () => void; onSecret: (info: any) => void }) {
  const c = props.client;
  const { toast, node } = useToast();

  const patch = async (values: any) => {
    try {
      await api.patch(`/api/v1/clients/${c.id}`, values);
      props.onChanged();
      toast("已保存");
    } catch (e: any) { toast(e.message); }
  };

  const kick = async () => {
    try {
      await api.post(`/api/v1/clients/${c.id}/kick`);
      toast("已断开客户端连接");
      props.onChanged();
    } catch (e: any) { toast(e.message); }
  };

  const rotate = async () => {
    if (!confirm("重置绑定密钥？旧密钥将立即失效。")) return;
    try {
      const r = await api.post(`/api/v1/clients/${c.id}/rotate-secret`);
      props.onSecret({ id: c.id, uid: c.uid, secret: r.secret });
    } catch (e: any) { toast(e.message); }
  };

  const remove = async () => {
    if (!confirm(`删除客户端「${c.name}」？其同步数据将一并删除。`)) return;
    try {
      await api.del(`/api/v1/clients/${c.id}`);
      props.onClose();
      props.onChanged();
    } catch (e: any) { toast(e.message); }
  };

  return (
    <div>
      {node}
      <table className="tbl">
        <tbody>
          <tr><td style={{ width: 140 }}>客户端 UID</td><td><code className="pill">{c.uid}</code></td></tr>
          <tr><td>绑定账号</td><td>#{c.owner_user_id ?? "-"}</td></tr>
          <tr><td>配置版本</td><td>{c.config_revision ? <code className="pill">{c.config_revision}</code> : "未下发"}</td></tr>
          <tr><td>配置更新时间</td><td>{c.config_updated_at ? new Date(c.config_updated_at).toLocaleString() : "-"}</td></tr>
          <tr><td>最近在线</td><td>{c.last_seen_at ? new Date(c.last_seen_at).toLocaleString() : "-"}</td></tr>
          <tr><td>创建时间</td><td>{c.created_at ? new Date(c.created_at).toLocaleString() : "-"}</td></tr>
        </tbody>
      </table>
      <div className="row" style={{ marginTop: 14, gap: 8 }}>
        <label className="hint"><input type="checkbox" checked={!!c.allow_remote_control} onChange={(e) => patch({ allow_remote_control: e.target.checked })} /> 允许远程控制</label>
        <label className="hint"><input type="checkbox" checked={!!c.allow_config_push} onChange={(e) => patch({ allow_config_push: e.target.checked })} /> 允许配置下发</label>
      </div>
      <div className="modal-actions">
        {props.me.role === "admin" ? <button className="btn ghost danger" onClick={rotate}>重置密钥</button> : null}
        {props.me.role === "admin" ? <button className="btn ghost danger" onClick={kick}>断开连接</button> : null}
        {props.me.role === "admin" ? <button className="btn ghost danger" onClick={remove}>删除客户端</button> : null}
        <button className="btn ghost" onClick={props.onClose}>关闭</button>
      </div>
    </div>
  );
}

// ---------------- 云端配置（AI + 数据策略） ----------------
const EMPTY_CONFIG = { ai: { provider: "openai", base_url: "https://api.openai.com/v1", api_key: "", model: "gpt-4o-mini", max_tokens: 1024, timeout_seconds: 60 }, data: { sync_tasks: true, sync_runs: true, sync_devices: true, retention_days: 30, allow_remote_screenshot: true, allow_remote_control: true } };

function ConfigForm(props: { config: any; onChange: (c: any) => void }) {
  const c = props.config;
  const set = (part: "ai" | "data", key: string, value: any) =>
    props.onChange({ ...c, [part]: { ...c[part], [key]: value } });

  return (
    <div className="grid cols-2">
      <div className="card">
        <strong>AI 配置（下发给客户端使用）</strong>
        <Field label="Provider"><input className="inp" value={c.ai.provider} onChange={(e) => set("ai", "provider", e.target.value)} /></Field>
        <Field label="Base URL"><input className="inp" value={c.ai.base_url} onChange={(e) => set("ai", "base_url", e.target.value)} /></Field>
        <Field label="API Key" hint="留空表示保留原值；显示的 sk-*** 为遮蔽值">
          <input className="inp" value={c.ai.api_key} onChange={(e) => set("ai", "api_key", e.target.value)} placeholder="留空保留原值" />
        </Field>
        <Field label="模型"><input className="inp" value={c.ai.model} onChange={(e) => set("ai", "model", e.target.value)} /></Field>
        <Field label="Max Tokens"><input className="inp" type="number" value={c.ai.max_tokens} onChange={(e) => set("ai", "max_tokens", Number(e.target.value))} /></Field>
      </div>
      <div className="card">
        <strong>数据策略（脱敏与同步）</strong>
        <div className="row" style={{ marginTop: 10, gap: 8 }}>
          <label className="hint"><input type="checkbox" checked={!!c.data.sync_tasks} onChange={(e) => set("data", "sync_tasks", e.target.checked)} /> 同步任务</label>
          <label className="hint"><input type="checkbox" checked={!!c.data.sync_runs} onChange={(e) => set("data", "sync_runs", e.target.checked)} /> 同步运行记录</label>
          <label className="hint"><input type="checkbox" checked={!!c.data.sync_devices} onChange={(e) => set("data", "sync_devices", e.target.checked)} /> 同步设备</label>
        </div>
        <div className="row" style={{ marginTop: 8, gap: 8 }}>
          <label className="hint"><input type="checkbox" checked={!!c.data.allow_remote_screenshot} onChange={(e) => set("data", "allow_remote_screenshot", e.target.checked)} /> 允许远程截图</label>
          <label className="hint"><input type="checkbox" checked={!!c.data.allow_remote_control} onChange={(e) => set("data", "allow_remote_control", e.target.checked)} /> 允许远程控制</label>
        </div>
        <Field label="同步数据保留天数"><input className="inp" type="number" value={c.data.retention_days} onChange={(e) => set("data", "retention_days", Number(e.target.value))} /></Field>
        <div className="hint">说明：同步到服务端的数据会先在客户端脱敏，服务端入库前再脱敏一次，并以 AES-256-GCM 加密存储。</div>
      </div>
    </div>
  );
}

function ClientConfigTab(props: { clientId: number; onChanged: () => void }) {
  const [config, setConfig] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const { toast, node } = useToast();

  useEffect(() => {
    (async () => {
      try {
        const r = await api.get(`/api/v1/clients/${props.clientId}/config`);
        setConfig(r.config?.ai ? r.config : JSON.parse(JSON.stringify(EMPTY_CONFIG)));
      } catch (e: any) {
        if (e.status === 404) setConfig(JSON.parse(JSON.stringify(EMPTY_CONFIG)));
        else toast(e.message);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.clientId]);

  const save = async () => {
    setBusy(true);
    try {
      const body = { ai: config.ai, data: config.data };
      const r = await api.put(`/api/v1/clients/${props.clientId}/config`, body);
      toast(r.pushed ? "已保存并实时下发给客户端" : "已保存（客户端离线，上线后自动生效）");
      props.onChanged();
    } catch (e: any) { toast(e.message); }
    setBusy(false);
  };

  if (!config) return <Empty text="加载配置..." />;
  return (
    <div>
      {node}
      <ConfigForm config={config} onChange={setConfig} />
      <div className="modal-actions">
        <span className="hint">下发的配置包含 AI API Key，在服务端加密存储，传输走登录态 HTTPS/内网。</span>
        <span className="spacer" />
        <button className="btn" disabled={busy} onClick={save}>{busy ? "下发中..." : "保存并下发"}</button>
      </div>
    </div>
  );
}

function BatchConfigModal(props: { clients: any[]; onClose: () => void; onDone: () => void }) {
  const [selected, setSelected] = useState<number[]>([]);
  const [config, setConfig] = useState<any>(JSON.parse(JSON.stringify(EMPTY_CONFIG)));
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<any[] | null>(null);

  const toggle = (id: number) => {
    setSelected((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const push = async () => {
    if (selected.length === 0) return;
    setBusy(true);
    try {
      const r = await api.post("/api/v1/clients/config/batch", {
        client_ids: selected,
        config: { ai: config.ai, data: config.data },
      });
      setResult(r.items);
    } catch (e: any) { alert(e.message); }
    setBusy(false);
  };

  return (
    <Modal title="批量下发配置" onClose={props.onClose} wide>
      <div className="card" style={{ marginBottom: 12 }}>
        <strong>选择客户端（{selected.length}/{props.clients.length}）</strong>
        <div className="row" style={{ marginTop: 8, flexWrap: "wrap", gap: 6 }}>
          {props.clients.map((c) => (
            <label key={c.id} className="pill" style={{ cursor: "pointer" }}>
              <input type="checkbox" checked={selected.includes(c.id)} onChange={() => toggle(c.id)} /> {c.name || c.uid.slice(0, 10)}
            </label>
          ))}
          {props.clients.length === 0 ? <span className="hint">暂无客户端</span> : null}
        </div>
      </div>
      <ConfigForm config={config} onChange={setConfig} />
      {result ? (
        <div className="card" style={{ marginTop: 12 }}>
          <strong>下发结果</strong>
          <div style={{ marginTop: 6 }}>
            {result.map((r: any) => (
              <div key={r.client_id} className="hint">
                #{r.client_id}：{r.ok ? `已下发（${r.pushed ? "在线实时推送" : "离线待生效"}）` : `失败 ${r.error}`}
              </div>
            ))}
          </div>
        </div>
      ) : null}
      <div className="modal-actions">
        <button className="btn ghost" onClick={props.onClose}>关闭</button>
        {result ? <button className="btn" onClick={props.onDone}>完成</button> :
          <button className="btn" disabled={busy || selected.length === 0} onClick={push}>{busy ? "下发中..." : `下发到 ${selected.length} 个客户端`}</button>}
      </div>
    </Modal>
  );
}

// ---------------- 在线控制 ----------------
function ClientControlTab(props: { clientId: number; client: any }) {
  const { data: devices, reload: reloadDevices } = useData<any>(
    () => api.get(`/api/v1/clients/${props.clientId}/devices`), [props.clientId], 15000
  );
  const [serial, setSerial] = useState("");
  const [shot, setShot] = useState("");
  const [busy, setBusy] = useState(false);
  const [cmd, setCmd] = useState("getprop ro.build.version.release");
  const [out, setOut] = useState("");
  const [tapX, setTapX] = useState("540");
  const [tapY, setTapY] = useState("960");
  const [typeText, setTypeText] = useState("");
  const [package_, setPackage] = useState("com.android.settings");
  const { toast, node } = useToast();

  const online = props.client?.status === "online";
  const list = devices?.items || [];

  useEffect(() => {
    if (!serial && list.length) setSerial(realSerial(list[0].serial));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [devices]);

  const run = async (action: string, args: any = {}) => {
    if (!online) { toast("客户端不在线"); return null; }
    setBusy(true);
    try {
      const r = await api.post(`/api/v1/clients/${props.clientId}/commands`, { action, args, timeout_seconds: 60 });
      if (!r.ok) toast(r.error?.message || "命令失败");
      return r;
    } catch (e: any) { toast(e.message); return null; }
    finally { setBusy(false); }
  };

  const takeShot = async () => {
    const r = await run("screenshot", { serial });
    if (r?.ok) setShot(`data:image/png;base64,${r.data.png_base64}`);
  };

  const shell = async () => {
    const r = await run("shell", { serial, command: cmd });
    if (r?.ok) setOut(`exit=${r.data.exit_code}\n${r.data.output || "(无输出)"}`);
  };

  return (
    <div>
      {node}
      {!online ? <div className="empty">客户端当前不在线，无法远程控制。客户端启动并连接服务端后即可控制。</div> : null}
      <div className="row" style={{ marginBottom: 12 }}>
        <select className="inp" style={{ maxWidth: 280 }} value={serial} onChange={(e) => setSerial(e.target.value)}>
          {list.length === 0 ? <option value="">（客户端无在线设备）</option> :
            list.map((d: any) => (
              <option key={d.id} value={realSerial(d.serial)}>
                {d.model || d.name} ({realSerial(d.serial)}) · {d.status === "online" ? "在线" : "离线"}
              </option>
            ))}
        </select>
        <button className="btn small ghost" onClick={reloadDevices}>刷新设备</button>
        <span className="spacer" />
        <button className="btn small" disabled={busy || !serial} onClick={takeShot}>截图</button>
      </div>

      <div className="grid cols-2">
        <div className="card">
          <strong>远程画面</strong>
          {shot ? <img src={shot} style={{ width: "100%", marginTop: 8, borderRadius: 8, border: "1px solid var(--border)" }} alt="screenshot" /> :
            <Empty text="点击「截图」查看客户端设备当前屏幕" />}
        </div>
        <div className="card">
          <strong>远程操作（经客户端转发 adb）</strong>
          <div className="row" style={{ marginTop: 10 }}>
            <input className="inp" style={{ width: 80 }} value={tapX} onChange={(e) => setTapX(e.target.value)} />
            <input className="inp" style={{ width: 80 }} value={tapY} onChange={(e) => setTapY(e.target.value)} />
            <button className="btn small" disabled={busy} onClick={() => run("tap", { serial, x: Number(tapX), y: Number(tapY) })}>点击坐标</button>
            <button className="btn small" disabled={busy} onClick={() => run("swipe", { serial, x1: 540, y1: 1600, x2: 540, y2: 400, duration_ms: 300 })}>上滑</button>
          </div>
          <div className="row" style={{ marginTop: 10 }}>
            <input className="inp" value={typeText} onChange={(e) => setTypeText(e.target.value)} placeholder="输入文本" />
            <button className="btn small" disabled={busy} onClick={() => run("type", { serial, text: typeText })}>输入</button>
            <button className="btn small" disabled={busy} onClick={() => run("keyevent", { serial, code: "BACK" })}>返回</button>
            <button className="btn small" disabled={busy} onClick={() => run("keyevent", { serial, code: "HOME" })}>主屏</button>
          </div>
          <div className="row" style={{ marginTop: 10 }}>
            <input className="inp" value={package_} onChange={(e) => setPackage(e.target.value)} placeholder="包名" />
            <button className="btn small" disabled={busy} onClick={() => run("launch", { serial, package: package_ })}>打开应用</button>
          </div>
          {props.client?.allow_remote_control ? null : <div className="hint" style={{ color: "var(--danger)" }}>该客户端已禁止远程控制。</div>}
        </div>
      </div>

      <div className="card" style={{ marginTop: 12 }}>
        <strong>Shell（客户端白名单内命令）</strong>
        <div className="row" style={{ marginTop: 8 }}>
          <input className="inp" value={cmd} onChange={(e) => setCmd(e.target.value)} />
          <button className="btn small" disabled={busy} onClick={shell}>执行</button>
        </div>
        {out ? <pre className="code" style={{ background: "#0f172a", color: "#e2e8f0", padding: 8, borderRadius: 8, marginTop: 8, maxHeight: 160, overflow: "auto" }}>{out}</pre> : null}
      </div>
    </div>
  );
}

// ---------------- 同步数据 ----------------
const KINDS = [
  { key: "", label: "全部" },
  { key: "run", label: "运行记录" },
  { key: "task", label: "任务" },
  { key: "device", label: "设备" },
  { key: "event", label: "事件" },
];

function ClientSyncTab(props: { clientId: number }) {
  const [kind, setKind] = useState("");
  const { data, loading } = useData<any>(
    () => api.get(`/api/v1/clients/${props.clientId}/sync-data?kind=${kind}&limit=50`),
    [props.clientId, kind], 15000
  );

  return (
    <div>
      <div className="row" style={{ marginBottom: 10, gap: 6 }}>
        {KINDS.map((k) => (
          <button key={k.key} className={`btn small ${kind === k.key ? "" : "ghost"}`} onClick={() => setKind(k.key)}>{k.label}</button>
        ))}
        <span className="spacer" />
        <span className="hint">数据已脱敏并加密存储，此处为解密视图</span>
      </div>
      {loading && !data ? <Empty text="加载中..." /> : null}
      {data && data.items.length === 0 ? <Empty text="暂无同步数据。客户端在云端托管/同步模式下会自动同步任务与运行记录。" /> : null}
      {data?.items?.length ? (
        <div style={{ maxHeight: 420, overflow: "auto", border: "1px solid var(--border)", borderRadius: 8 }}>
          <table className="tbl">
            <thead><tr><th style={{ width: 90 }}>类型</th><th style={{ width: 160 }}>时间</th><th>内容（已脱敏）</th></tr></thead>
            <tbody>
              {data.items.map((item: any) => (
                <tr key={item.id}>
                  <td><span className="badge">{item.kind}</span></td>
                  <td className="hint">{item.created_at ? new Date(item.created_at).toLocaleString() : "-"}</td>
                  <td><pre className="code" style={{ whiteSpace: "pre-wrap", margin: 0 }}>{JSON.stringify(item.payload, null, 2)}</pre></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </div>
  );
}
