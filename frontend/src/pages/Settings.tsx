// 设置：LLM / Agent / 策略 / 留存 / 用户 / API Key / Webhook / 提示词
import React, { useState } from "react";
import { api } from "../api";
import { Empty, Field, Modal, useData, useToast } from "../ui";
import type { Me } from "../App";

export default function Settings(props: { me: Me }) {
  const isAdmin = props.me.role === "admin";
  const tab = isAdmin ? "llm" : "profile";
  const [cur, setCur] = useState(tab);
  const { data: meData } = useData<any>(() => api.get("/api/v1/auth/me"), [], 0);

  const TABS: any[] = isAdmin
    ? [
        { k: "llm", t: "LLM 配置" }, { k: "agent", t: "Agent 参数" }, { k: "policy", t: "安全策略" },
        { k: "users", t: "用户" }, { k: "apikeys", t: "API Key" }, { k: "webhooks", t: "Webhook" },
        { k: "prompts", t: "提示词" },
      ]
    : [{ k: "profile", t: "个人" }];

  return (
    <div>
      <h2 className="page-title">设置</h2>
      <div className="row" style={{ marginBottom: 16 }}>
        {TABS.map((t) => (
          <button key={t.k} className={`btn small ${cur === t.k ? "" : "ghost"}`} onClick={() => setCur(t.k)}>{t.t}</button>
        ))}
      </div>
      {cur === "llm" && <LlmPanel />}
      {cur === "agent" && <AgentPanel />}
      {cur === "policy" && <PolicyPanel />}
      {cur === "users" && <UsersPanel me={props.me} />}
      {cur === "apikeys" && <ApiKeysPanel />}
      {cur === "webhooks" && <WebhooksPanel />}
      {cur === "prompts" && <PromptsPanel />}
      {cur === "profile" && (
        <div className="card">
          <strong>当前用户</strong>
          <div style={{ marginTop: 8 }}>用户名：{meData?.username}</div>
          <div>角色：{meData?.role}</div>
          <div className="hint" style={{ marginTop: 8 }}>登录时间：{meData?.last_login_at}</div>
        </div>
      )}
    </div>
  );
}

function LlmPanel() {
  const { data, reload } = useData<any>(() => api.get("/api/v1/settings"), [], 0);
  const [form, setForm] = useState<any>(null);
  const { toast, node } = useToast();
  if (data && !form) {
    const v = data.values;
    setForm({
      "llm.provider": v["llm.provider"] || "openai",
      "llm.base_url": v["llm.base_url"] || "",
      "llm.api_key_enc": "",
      "llm.model": v["llm.model"] || "",
      "llm.vision_model": v["llm.vision_model"] || "",
      "llm.max_tokens": v["llm.max_tokens"] ?? 1024,
      "llm.timeout_seconds": v["llm.timeout_seconds"] ?? 60,
      "llm.costs": JSON.stringify(v["llm.costs"] || {}, null, 0),
      "agent.use_vision": v["agent.use_vision"] !== false,
      "agent.budget_tokens": v["agent.budget_tokens"] ?? 200000,
    });
  }
  if (!form) return <Empty text="加载中..." />;
  const upd = (k: string, v: any) => setForm({ ...form, [k]: v });

  const save = async () => {
    try {
      const values: any = { ...form };
      values["llm.costs"] = JSON.parse(form["llm.costs"] || "{}");
      const resp = await api.put("/api/v1/settings", { values });
      if (resp.rejected && Object.keys(resp.rejected).length) {
        toast("部分键被拒绝: " + Object.values(resp.rejected)[0]);
      } else toast("已保存");
      reload();
    } catch (e: any) { toast(e.message); }
  };

  const test = async () => {
    try {
      const resp = await api.post("/api/v1/settings/llm/test");
      toast((resp.ok ? "✅ " : "❌ ") + resp.message);
    } catch (e: any) { toast(e.message); }
  };

  return (
    <div className="card" style={{ maxWidth: 640 }}>
      {node}
      <Field label="提供商" hint="openai = 任意 OpenAI 兼容端点（OpenAI/Ollama/DeepSeek/Qwen 等）；anthropic；mock 仅测试">
        <select className="inp" value={form["llm.provider"]} onChange={(e) => upd("llm.provider", e.target.value)}>
          <option value="openai">openai（兼容端点）</option>
          <option value="anthropic">anthropic</option>
          <option value="mock">mock（无 LLM 演示）</option>
        </select>
      </Field>
      <Field label="Base URL" hint="如 https://api.openai.com/v1 或 http://127.0.0.1:11434/v1">
        <input className="inp code" value={form["llm.base_url"]} onChange={(e) => upd("llm.base_url", e.target.value)} />
      </Field>
      <Field label="API Key" hint="留空表示不修改；保存后加密存储">
        <input className="inp" type="password" value={form["llm.api_key_enc"]} onChange={(e) => upd("llm.api_key_enc", e.target.value)} placeholder="sk-..." />
      </Field>
      <div className="grid cols-2">
        <Field label="文本模型"><input className="inp code" value={form["llm.model"]} onChange={(e) => upd("llm.model", e.target.value)} /></Field>
        <Field label="视觉模型（可选，看截图）"><input className="inp code" value={form["llm.vision_model"]} onChange={(e) => upd("llm.vision_model", e.target.value)} placeholder="留空同文本模型" /></Field>
        <Field label="最大输出 tokens"><input className="inp" type="number" value={form["llm.max_tokens"]} onChange={(e) => upd("llm.max_tokens", Number(e.target.value))} /></Field>
        <Field label="超时（秒）"><input className="inp" type="number" value={form["llm.timeout_seconds"]} onChange={(e) => upd("llm.timeout_seconds", Number(e.target.value))} /></Field>
        <Field label="单任务 token 预算"><input className="inp" type="number" value={form["agent.budget_tokens"]} onChange={(e) => upd("agent.budget_tokens", Number(e.target.value))} /></Field>
        <Field label="使用视觉（截图）"><select className="inp" value={form["agent.use_vision"] ? "1" : "0"} onChange={(e) => upd("agent.use_vision", e.target.value === "1")}>
          <option value="1">启用</option><option value="0">仅 UI 树</option>
        </select></Field>
      </div>
      <Field label="成本表 JSON（每千 token）" hint='例如 {"gpt-4o-mini": {"input": 0.00015, "output": 0.0006}}'>
        <textarea className="inp code" value={form["llm.costs"]} onChange={(e) => upd("llm.costs", e.target.value)} />
      </Field>
      <div className="row">
        <button className="btn" onClick={save}>保存</button>
        <button className="btn ghost" onClick={test}>测试连接</button>
      </div>
    </div>
  );
}

function AgentPanel() {
  const { data, reload } = useData<any>(() => api.get("/api/v1/settings"), [], 0);
  const [form, setForm] = useState<any>(null);
  const { toast, node } = useToast();
  if (data && !form) {
    const v = data.values;
    setForm({
      "agent.max_steps": v["agent.max_steps"] ?? 15,
      "agent.step_timeout": v["agent.step_timeout"] ?? 30,
      "agent.approval_timeout": v["agent.approval_timeout"] ?? 600,
      "retention.artifact_days": v["retention.artifact_days"] ?? 7,
      "retention.run_days": v["retention.run_days"] ?? 90,
    });
  }
  if (!form) return <Empty text="加载中..." />;
  const upd = (k: string, e: any) => setForm({ ...form, [k]: Number(e.target.value) });
  const save = async () => {
    try {
      await api.put("/api/v1/settings", { values: form });
      toast("已保存"); reload();
    } catch (e: any) { toast(e.message); }
  };
  return (
    <div className="card" style={{ maxWidth: 640 }}>
      {node}
      <div className="grid cols-2">
        <Field label="单任务最大步数" hint="默认 15，超限报 MAX_STEPS_EXCEEDED">
          <input className="inp" type="number" value={form["agent.max_steps"]} onChange={(e) => upd("agent.max_steps", e)} />
        </Field>
        <Field label="单步执行超时（秒）"><input className="inp" type="number" value={form["agent.step_timeout"]} onChange={(e) => upd("agent.step_timeout", e)} /></Field>
        <Field label="审批等待超时（秒）" hint="超时后任务自动暂停">
          <input className="inp" type="number" value={form["agent.approval_timeout"]} onChange={(e) => upd("agent.approval_timeout", e)} />
        </Field>
        <Field label="截图/工件保留天数"><input className="inp" type="number" value={form["retention.artifact_days"]} onChange={(e) => upd("retention.artifact_days", e)} /></Field>
      </div>
      <button className="btn" onClick={save}>保存</button>
    </div>
  );
}

function PolicyPanel() {
  const { data, reload } = useData<any>(() => api.get("/api/v1/settings"), [], 0);
  const [form, setForm] = useState<any>(null);
  const { toast, node } = useToast();
  if (data && !form) {
    const v = data.values;
    setForm({
      "policy.allowed_actions": (v["policy.allowed_actions"] || []).join(", "),
      "policy.shell_whitelist": (v["policy.shell_whitelist"] || []).join(", "),
      "policy.allow_any_shell": !!v["policy.allow_any_shell"],
      "policy.url_whitelist": (v["policy.url_whitelist"] || []).join(", "),
      "policy.sensitive_keywords": (v["policy.sensitive_keywords"] || []).join(", "),
    });
  }
  if (!form) return <Empty text="加载中..." />;
  const upd = (k: string, v: any) => setForm({ ...form, [k]: v });
  const save = async () => {
    try {
      const values: any = {
        "policy.allowed_actions": String(form["policy.allowed_actions"]).split(/[,，]+/).map((s: string) => s.trim()).filter(Boolean),
        "policy.shell_whitelist": String(form["policy.shell_whitelist"]).split(/[,，]+/).map((s: string) => s.trim()).filter(Boolean),
        "policy.url_whitelist": String(form["policy.url_whitelist"]).split(/[,，]+/).map((s: string) => s.trim()).filter(Boolean),
        "policy.sensitive_keywords": String(form["policy.sensitive_keywords"]).split(/[,，]+/).map((s: string) => s.trim()).filter(Boolean),
        "policy.allow_any_shell": !!form["policy.allow_any_shell"],
      };
      await api.put("/api/v1/settings", { values });
      toast("已保存"); reload();
    } catch (e: any) { toast(e.message); }
  };
  return (
    <div className="card" style={{ maxWidth: 720 }}>
      {node}
      <Field label="允许的动作白名单" hint="逗号分隔；未知动作一律拒绝">
        <textarea className="inp code" value={form["policy.allowed_actions"]} onChange={(e) => upd("policy.allowed_actions", e.target.value)} />
      </Field>
      <Field label="shell 命令白名单（前缀）" hint="如 dumpsys, getprop, wm , pm list">
        <input className="inp code" value={form["policy.shell_whitelist"]} onChange={(e) => upd("policy.shell_whitelist", e.target.value)} />
      </Field>
      <Field label="URL 域名白名单" hint="留空 = 不限制（仍会审批）"><input className="inp code" value={form["policy.url_whitelist"]} onChange={(e) => upd("policy.url_whitelist", e.target.value)} /></Field>
      <Field label="敏感关键词（触发人工审批）" hint="出现在输入内容中即视为高风险">
        <input className="inp" value={form["policy.sensitive_keywords"]} onChange={(e) => upd("policy.sensitive_keywords", e.target.value)} />
      </Field>
      <label className="row" style={{ marginBottom: 12 }}>
        <input type="checkbox" checked={form["policy.allow_any_shell"]} onChange={(e) => upd("policy.allow_any_shell", e.target.checked)} />
        允许任意 shell（仍需人工审批，不建议）
      </label>
      <button className="btn" onClick={save}>保存</button>
    </div>
  );
}

function UsersPanel(props: { me: Me }) {
  const { data, reload, loading } = useData<any>(() => api.get("/api/v1/users"), [], 0);
  const [addOpen, setAddOpen] = useState(false);
  const { toast, node } = useToast();

  const setRole = async (id: number, role: string) => {
    try { await api.patch(`/api/v1/users/${id}`, { role }); reload(); toast("已更新"); }
    catch (e: any) { toast(e.message); }
  };

  return (
    <div>
      {node}
      <div className="row" style={{ marginBottom: 12 }}>
        <span className="hint">角色：admin（全部）/ operator（运行任务）/ viewer（只读）</span>
        <span className="spacer" />
        <button className="btn" onClick={() => setAddOpen(true)}>新建用户</button>
      </div>
      {loading && !data ? <Empty text="加载中..." /> : null}
      <table className="tbl">
        <thead><tr><th>ID</th><th>用户名</th><th>角色</th><th>最近登录</th><th>操作</th></tr></thead>
        <tbody>
          {(data?.items || []).map((u: any) => (
            <tr key={u.id}>
              <td>#{u.id}</td>
              <td>{u.username}</td>
              <td>
                <select className="inp" style={{ width: 120 }} value={u.role} onChange={(e) => setRole(u.id, e.target.value)}>
                  <option value="admin">admin</option>
                  <option value="operator">operator</option>
                  <option value="viewer">viewer</option>
                </select>
              </td>
              <td className="hint">{(u.last_login_at || "-").replace("T", " ").slice(0, 19)}</td>
              <td>
                {u.id !== props.me.id ? (
                  <button className="btn small danger" onClick={async () => {
                    if (!window.confirm(`删除用户 ${u.username}？`)) return;
                    try { await api.del(`/api/v1/users/${u.id}`); reload(); } catch (e: any) { toast(e.message); }
                  }}>删除</button>
                ) : <span className="hint">当前用户</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {addOpen ? <AddUser onClose={() => setAddOpen(false)} onDone={() => { setAddOpen(false); reload(); }} toast={toast} /> : null}
    </div>
  );
}

function AddUser(props: { onClose: () => void; onDone: () => void; toast: (m: string) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("operator");
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    setBusy(true);
    try { await api.post("/api/v1/users", { username, password, role }); props.onDone(); }
    catch (e: any) { props.toast(e.message); } finally { setBusy(false); }
  };
  return (
    <Modal title="新建用户" onClose={props.onClose}>
      <Field label="用户名"><input className="inp" value={username} onChange={(e) => setUsername(e.target.value)} /></Field>
      <Field label="密码（至少 8 位）"><input className="inp" type="password" value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
      <Field label="角色">
        <select className="inp" value={role} onChange={(e) => setRole(e.target.value)}>
          <option value="operator">operator</option><option value="viewer">viewer</option><option value="admin">admin</option>
        </select>
      </Field>
      <div className="modal-actions">
        <button className="btn ghost" onClick={props.onClose}>取消</button>
        <button className="btn" disabled={busy || !username || !password} onClick={submit}>创建</button>
      </div>
    </Modal>
  );
}

function ApiKeysPanel() {
  const { data, reload, loading } = useData<any>(() => api.get("/api/v1/api-keys"), [], 0);
  const [created, setCreated] = useState("");
  const [name, setName] = useState("");
  const { toast, node } = useToast();

  const create = async () => {
    try {
      const resp = await api.post("/api/v1/api-keys", { name, scopes: "" });
      setCreated(resp.key);
      reload();
    } catch (e: any) { toast(e.message); }
  };

  return (
    <div>
      {node}
      <div className="card" style={{ maxWidth: 640, marginBottom: 14 }}>
        <strong>创建 API Key</strong>
        <div className="row" style={{ marginTop: 8 }}>
          <input className="inp" placeholder="名称，如 ci-bot" value={name} onChange={(e) => setName(e.target.value)} />
          <button className="btn" disabled={!name} onClick={create}>创建</button>
        </div>
        {created ? (
          <div style={{ marginTop: 10 }}>
            <div className="hint">请立即复制，只显示一次：</div>
            <pre className="code" style={{ background: "#0f172a", color: "#e2e8f0", padding: 10, borderRadius: 8 }}>{created}</pre>
          </div>
        ) : null}
      </div>
      {loading && !data ? <Empty text="加载中..." /> : null}
      <table className="tbl">
        <thead><tr><th>名称</th><th>前缀</th><th>状态</th><th>最近使用</th><th>操作</th></tr></thead>
        <tbody>
          {(data?.items || []).map((k: any) => (
            <tr key={k.id}>
              <td>{k.name}</td>
              <td><code className="pill">{k.key_prefix}...</code></td>
              <td>{k.revoked ? "已吊销" : "有效"}</td>
              <td className="hint">{(k.last_used_at || "-").replace("T", " ").slice(0, 19)}</td>
              <td>{!k.revoked ? (
                <button className="btn small danger" onClick={async () => {
                  try { await api.del(`/api/v1/api-keys/${k.id}`); reload(); } catch (e: any) { toast(e.message); }
                }}>吊销</button>
              ) : null}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function WebhooksPanel() {
  const { data, reload, loading } = useData<any>(() => api.get("/api/v1/webhooks"), [], 0);
  const [url, setUrl] = useState("");
  const [name, setName] = useState("");
  const [secret, setSecret] = useState("");
  const { toast, node } = useToast();

  const create = async () => {
    try { await api.post("/api/v1/webhooks", { url, name, secret, events: ["run.finished"] }); reload(); setUrl(""); setName(""); }
    catch (e: any) { toast(e.message); }
  };

  return (
    <div>
      {node}
      <div className="card" style={{ maxWidth: 640, marginBottom: 14 }}>
        <strong>新建 Webhook（run.finished 事件，HMAC-SHA256 签名头）</strong>
        <div className="row" style={{ marginTop: 8 }}>
          <input className="inp" placeholder="名称" value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        <div className="row" style={{ marginTop: 8 }}>
          <input className="inp code" placeholder="https://example.com/hook" value={url} onChange={(e) => setUrl(e.target.value)} />
        </div>
        <div className="row" style={{ marginTop: 8 }}>
          <input className="inp" placeholder="签名密钥（可选）" value={secret} onChange={(e) => setSecret(e.target.value)} />
          <button className="btn" disabled={!url} onClick={create}>创建</button>
        </div>
      </div>
      {loading && !data ? <Empty text="加载中..." /> : null}
      <table className="tbl">
        <thead><tr><th>名称</th><th>URL</th><th>状态</th><th>最近发送</th><th>操作</th></tr></thead>
        <tbody>
          {(data?.items || []).map((w: any) => (
            <tr key={w.id}>
              <td>{w.name}</td>
              <td style={{ maxWidth: 320, overflow: "hidden", textOverflow: "ellipsis" }}>{w.url}</td>
              <td>{w.enabled ? "启用" : "停用"} {w.last_status ? `· ${w.last_status}` : ""}</td>
              <td className="hint">{(w.last_sent_at || "-").replace("T", " ").slice(0, 19)}</td>
              <td className="row">
                <button className="btn small ghost" onClick={async () => {
                  try { const r = await api.post(`/api/v1/webhooks/${w.id}/test`); toast(r.ok ? "发送成功" : "发送失败: " + r.message); } catch (e: any) { toast(e.message); }
                }}>测试</button>
                <button className="btn small danger" onClick={async () => {
                  try { await api.del(`/api/v1/webhooks/${w.id}`); reload(); } catch (e: any) { toast(e.message); }
                }}>删除</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function PromptsPanel() {
  const { data, reload, loading } = useData<any>(() => api.get("/api/v1/prompts"), [], 0);
  const [edit, setEdit] = useState<any>(null);
  const [text, setText] = useState("");
  const { toast, node } = useToast();

  const save = async () => {
    try { await api.post("/api/v1/prompts", { name: edit.name, template: text }); toast("已保存新版本"); setEdit(null); reload(); }
    catch (e: any) { toast(e.message); }
  };

  return (
    <div>
      {node}
      {loading && !data ? <Empty text="加载中..." /> : null}
      <table className="tbl">
        <thead><tr><th>名称</th><th>版本</th><th>操作</th></tr></thead>
        <tbody>
          {(data?.items || []).map((p: any) => (
            <tr key={p.id}>
              <td><code className="pill">{p.name}</code></td>
              <td>v{p.version}</td>
              <td className="row">
                <button className="btn small ghost" onClick={() => { setEdit(p); setText(p.template); }}>查看 / 编辑</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {edit ? (
        <Modal title={`提示词：${edit.name}（保存会生成新版本）`} onClose={() => setEdit(null)} wide>
          <textarea className="inp code" style={{ minHeight: 380 }} value={text} onChange={(e) => setText(e.target.value)} />
          <div className="modal-actions">
            <button className="btn ghost" onClick={() => setEdit(null)}>取消</button>
            <button className="btn" onClick={save}>保存新版本</button>
          </div>
        </Modal>
      ) : null}
    </div>
  );
}
