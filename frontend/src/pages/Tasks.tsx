// 任务管理：nla（自然语言）/ workflow（YAML）/ batch
import React, { useState } from "react";
import { api } from "../api";
import { Badge, Empty, Field, Modal, useData, useToast } from "../ui";
import type { Me, Page } from "../App";

export default function Tasks(props: { me: Me; nav: (p: Page, params?: any) => void }) {
  const { data, reload, loading } = useData<any>(() => api.get("/api/v1/tasks"), [], 15000);
  const [createOpen, setCreateOpen] = useState(false);
  const [runTarget, setRunTarget] = useState<any>(null);
  const [detail, setDetail] = useState<any>(null);
  const { toast, node } = useToast();

  const del = async (id: number) => {
    if (!window.confirm("确定删除该任务？")) return;
    try { await api.del(`/api/v1/tasks/${id}`); reload(); toast("已删除"); }
    catch (e: any) { toast(e.message); }
  };

  return (
    <div>
      {node}
      <h2 className="page-title">任务
        <span className="spacer" />
        <button className="btn" onClick={() => setCreateOpen(true)}>新建任务</button>
      </h2>
      {loading && !data ? <Empty text="加载中..." /> : null}
      {data && data.items.length === 0 ? <Empty text="暂无任务，点击「新建任务」创建第一个自动化任务" /> : null}
      {data?.items?.length ? (
        <table className="tbl">
          <thead><tr><th>ID</th><th>名称</th><th>类型</th><th>说明</th><th>超时</th><th>操作</th></tr></thead>
          <tbody>
            {data.items.map((t: any) => (
              <tr key={t.id}>
                <td>#{t.id}</td>
                <td>{t.name}</td>
                <td><Badge text={t.type === "nla" ? "queued" : t.type === "workflow" ? "running" : "pending"} /><span style={{ marginLeft: 6 }}>{t.type}</span></td>
                <td style={{ maxWidth: 300 }}>{t.description || "-"}</td>
                <td>{t.default_timeout}s</td>
                <td className="row">
                  <button className="btn small" onClick={() => setRunTarget(t)}>运行</button>
                  <button className="btn small ghost" onClick={() => setDetail(t)}>详情</button>
                  <button className="btn small ghost" onClick={async () => { try { await api.post(`/api/v1/tasks/${t.id}/duplicate`); reload(); toast("已复制"); } catch (e: any) { toast(e.message); } }}>复制</button>
                  <button className="btn small danger" onClick={() => del(t.id)}>删除</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}

      {createOpen ? <CreateModal onClose={() => setCreateOpen(false)} onDone={() => { setCreateOpen(false); reload(); }} /> : null}
      {runTarget ? <RunModal task={runTarget} onClose={() => setRunTarget(null)} onLaunched={(runId) => { setRunTarget(null); props.nav("runDetail", { runId }); }} /> : null}
      {detail ? <DetailModal task={detail} onClose={() => setDetail(null)} /> : null}
    </div>
  );
}

function CreateModal(props: { onClose: () => void; onDone: () => void }) {
  const [name, setName] = useState("");
  const [type, setType] = useState("nla");
  const [description, setDescription] = useState("");
  const [prompt, setPrompt] = useState("");
  const [yamlText, setYamlText] = useState(
    "steps:\n  - id: launch\n    type: launch\n    args:\n      package: com.android.settings\n  - id: wait\n    type: wait\n    args:\n      seconds: 2\n  - id: shot\n    type: screenshot\n    args: {}\n"
  );
  const [deviceIds, setDeviceIds] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setBusy(true); setError("");
    try {
      let definition: any = null;
      if (type === "nla") definition = { prompt };
      else if (type === "workflow" || type === "macro") definition = { yaml: yamlText };
      else if (type === "batch") {
        definition = {
          device_ids: deviceIds.split(/[,，\s]+/).map((s) => Number(s.trim())).filter(Boolean),
          subtask: { prompt },
          subtask_type: "nla",
        };
      }
      await api.post("/api/v1/tasks", { name, type, description, definition });
      props.onDone();
    } catch (e: any) { setError(e.message); } finally { setBusy(false); }
  };

  return (
    <Modal title="新建任务" onClose={props.onClose}>
      <Field label="任务名称"><input className="inp" value={name} onChange={(e) => setName(e.target.value)} placeholder="如：每天 8 点截图打卡" /></Field>
      <Field label="任务类型">
        <select className="inp" value={type} onChange={(e) => setType(e.target.value)}>
          <option value="nla">自然语言（nla，AI 驱动）</option>
          <option value="workflow">工作流（workflow，YAML 确定性步骤）</option>
          <option value="macro">宏（macro，同工作流格式）</option>
          <option value="batch">批量（batch，多设备分发）</option>
        </select>
      </Field>
      <Field label="说明"><input className="inp" value={description} onChange={(e) => setDescription(e.target.value)} /></Field>
      {type === "nla" ? (
        <Field label="自然语言指令" hint="例如：打开设置，进入显示，开启深色模式">
          <textarea className="inp code" value={prompt} onChange={(e) => setPrompt(e.target.value)} />
        </Field>
      ) : null}
      {type === "workflow" || type === "macro" ? (
        <Field label="工作流定义（YAML）" hint="步骤类型：launch/tap/type/swipe/scroll/keyevent/wait/screenshot/assert/extract/set_var/log/ai_act/http_request/notify/human_approval/if/loop">
          <textarea className="inp code" style={{ minHeight: 200 }} value={yamlText} onChange={(e) => setYamlText(e.target.value)} />
        </Field>
      ) : null}
      {type === "batch" ? (
        <>
          <Field label="自然语言子任务指令"><textarea className="inp code" value={prompt} onChange={(e) => setPrompt(e.target.value)} /></Field>
          <Field label="设备 ID 列表（逗号分隔）" hint="在「设备」页查看 ID，如 1,2,3">
            <input className="inp" value={deviceIds} onChange={(e) => setDeviceIds(e.target.value)} placeholder="1,2" />
          </Field>
        </>
      ) : null}
      {error ? <div style={{ color: "var(--danger)", margin: "8px 0" }}>{error}</div> : null}
      <div className="modal-actions">
        <button className="btn ghost" onClick={props.onClose}>取消</button>
        <button className="btn" disabled={busy || !name} onClick={submit}>{busy ? "保存中..." : "创建"}</button>
      </div>
    </Modal>
  );
}

function RunModal(props: { task: any; onClose: () => void; onLaunched: (runId: number) => void }) {
  const { data } = useData<any>(() => api.get("/api/v1/devices"), [], 0);
  const [deviceId, setDeviceId] = useState<number | "">("");
  const [dryRun, setDryRun] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setBusy(true); setError("");
    try {
      const body: any = {};
      if (props.task.type !== "batch") {
        if (deviceId === "") { setError("请选择设备"); setBusy(false); return; }
        body.device_id = deviceId;
      }
      if (dryRun) body.dry_run = true;
      const resp = await api.post(`/api/v1/tasks/${props.task.id}/run`, body);
      props.onLaunched(resp.run_id);
    } catch (e: any) { setError(e.message); } finally { setBusy(false); }
  };

  const online = (data?.items || []).filter((d: any) => d.status === "online");
  return (
    <Modal title={`运行任务：${props.task.name}`} onClose={props.onClose}>
      {props.task.type !== "batch" ? (
        <Field label="选择设备" hint={online.length ? "" : "暂无在线设备，请先到「设备」页连接并刷新"}>
          <select className="inp" value={deviceId} onChange={(e) => setDeviceId(e.target.value ? Number(e.target.value) : "")}>
            <option value="">请选择...</option>
            {online.map((d: any) => <option key={d.id} value={d.id}>{d.name || d.serial} ({d.serial})</option>)}
          </select>
        </Field>
      ) : <div className="hint">批量任务将在 definition.device_ids 指定的多台设备上执行</div>}
      <label className="row" style={{ marginBottom: 8, fontSize: 13 }}>
        <input type="checkbox" checked={dryRun} onChange={(e) => setDryRun(e.target.checked)} /> 演练模式（只规划不执行）
      </label>
      {error ? <div style={{ color: "var(--danger)", margin: "8px 0" }}>{error}</div> : null}
      <div className="modal-actions">
        <button className="btn ghost" onClick={props.onClose}>取消</button>
        <button className="btn" disabled={busy} onClick={submit}>{busy ? "启动中..." : "立即运行"}</button>
      </div>
    </Modal>
  );
}

function DetailModal(props: { task: any; onClose: () => void }) {
  const t = props.task;
  return (
    <Modal title={`任务详情：${t.name}`} onClose={props.onClose} wide>
      <table className="tbl" style={{ marginBottom: 12 }}>
        <tbody>
          <tr><td style={{ width: 120 }}>类型</td><td>{t.type}</td></tr>
          <tr><td>说明</td><td>{t.description || "-"}</td></tr>
          <tr><td>默认超时</td><td>{t.default_timeout}s · 最大步数 {t.default_max_steps}</td></tr>
          <tr><td>创建时间</td><td>{t.created_at}</td></tr>
        </tbody>
      </table>
      <strong>定义</strong>
      <pre className="code" style={{ background: "#0f172a", color: "#e2e8f0", padding: 12, borderRadius: 8, overflow: "auto", maxHeight: 380 }}>
        {JSON.stringify(t.definition, null, 2)}
      </pre>
      <div className="modal-actions"><button className="btn ghost" onClick={props.onClose}>关闭</button></div>
    </Modal>
  );
}
