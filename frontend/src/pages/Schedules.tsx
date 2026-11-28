// 调度管理
import React, { useState } from "react";
import { api } from "../api";
import { Badge, Empty, Field, Modal, useData, useToast } from "../ui";
import type { Me } from "../App";

export default function Schedules(props: { me: Me }) {
  const { data, reload, loading } = useData<any>(() => api.get("/api/v1/schedules"), [], 10000);
  const [createOpen, setCreateOpen] = useState(false);
  const { toast, node } = useToast();

  const act = async (id: number, action: string) => {
    try {
      await api.post(`/api/v1/schedules/${id}/${action}`);
      reload();
      toast("操作成功");
    } catch (e: any) { toast(e.message); }
  };

  const del = async (id: number) => {
    if (!window.confirm("确定删除该调度？")) return;
    try { await api.del(`/api/v1/schedules/${id}`); reload(); toast("已删除"); }
    catch (e: any) { toast(e.message); }
  };

  return (
    <div>
      {node}
      <h2 className="page-title">调度
        <span className="spacer" />
        <button className="btn" onClick={() => setCreateOpen(true)}>新建调度</button>
      </h2>
      {loading && !data ? <Empty text="加载中..." /> : null}
      {data && data.items.length === 0 ? <Empty text="暂无调度，点击「新建调度」创建定时任务" /> : null}
      {data?.items?.length ? (
        <table className="tbl">
          <thead><tr><th>ID</th><th>名称</th><th>任务</th><th>计划</th><th>下次运行</th><th>状态</th><th>说明</th><th>操作</th></tr></thead>
          <tbody>
            {data.items.map((s: any) => (
              <tr key={s.id}>
                <td>#{s.id}</td>
                <td>{s.name || "-"}</td>
                <td>{s.task_name}</td>
                <td><code className="pill">{s.kind === "one_time" ? (s.run_at || "").replace("T", " ").slice(0, 19) : s.kind === "interval" ? `每 ${s.interval_seconds}s` : s.cron}</code></td>
                <td className="hint">{(s.next_run_at || "-").replace("T", " ").slice(0, 19)}</td>
                <td><Badge text={s.enabled ? "succeeded" : "offline"} /> {s.enabled ? "启用" : "停用"}</td>
                <td className="hint" style={{ maxWidth: 200 }}>{s.last_error || `错过:${s.misfire_policy} 并发:${s.concurrency_policy}`}</td>
                <td className="row">
                  <button className="btn small" onClick={() => act(s.id, "trigger")}>立即执行</button>
                  <button className="btn small ghost" onClick={() => act(s.id, s.enabled ? "disable" : "enable")}>{s.enabled ? "停用" : "启用"}</button>
                  <button className="btn small danger" onClick={() => del(s.id)}>删除</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
      {createOpen ? <CreateModal onClose={() => setCreateOpen(false)} onDone={() => { setCreateOpen(false); reload(); }} /> : null}
    </div>
  );
}

function CreateModal(props: { onClose: () => void; onDone: () => void }) {
  const { data: tasks } = useData<any>(() => api.get("/api/v1/tasks"), [], 0);
  const [taskId, setTaskId] = useState<number | "">("");
  const [name, setName] = useState("");
  const [cron, setCron] = useState("0 8 * * *");
  const [timezone, setTimezone] = useState("Asia/Shanghai");
  const [misfire, setMisfire] = useState("skip");
  const [concurrency, setConcurrency] = useState("skip");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setBusy(true); setError("");
    try {
      await api.post("/api/v1/schedules", {
        task_id: taskId, name, cron, timezone,
        misfire_policy: misfire, concurrency_policy: concurrency,
      });
      props.onDone();
    } catch (e: any) { setError(e.message); } finally { setBusy(false); }
  };

  return (
    <Modal title="新建调度" onClose={props.onClose}>
      <Field label="任务">
        <select className="inp" value={taskId} onChange={(e) => setTaskId(e.target.value ? Number(e.target.value) : "")}>
          <option value="">请选择任务...</option>
          {(tasks?.items || []).map((t: any) => <option key={t.id} value={t.id}>#{t.id} {t.name}</option>)}
        </select>
      </Field>
      <Field label="调度名称（可选）"><input className="inp" value={name} onChange={(e) => setName(e.target.value)} /></Field>
      <Field label="cron 表达式" hint="5 位：分 时 日 月 周。例如 0 8 * * * = 每天 8:00">
        <input className="inp code" value={cron} onChange={(e) => setCron(e.target.value)} />
      </Field>
      <Field label="时区"><input className="inp" value={timezone} onChange={(e) => setTimezone(e.target.value)} /></Field>
      <div className="grid cols-2">
        <Field label="错过策略（misfire）">
          <select className="inp" value={misfire} onChange={(e) => setMisfire(e.target.value)}>
            <option value="skip">跳过（默认）</option>
            <option value="fire_once">补跑一次</option>
            <option value="fire_all">补跑全部（封顶3次）</option>
          </select>
        </Field>
        <Field label="并发策略">
          <select className="inp" value={concurrency} onChange={(e) => setConcurrency(e.target.value)}>
            <option value="skip">跳过本轮（默认）</option>
            <option value="queue">排队执行</option>
            <option value="replace">替换旧任务</option>
            <option value="allow">允许并行</option>
          </select>
        </Field>
      </div>
      {error ? <div style={{ color: "var(--danger)", margin: "8px 0" }}>{error}</div> : null}
      <div className="modal-actions">
        <button className="btn ghost" onClick={props.onClose}>取消</button>
        <button className="btn" disabled={busy || taskId === ""} onClick={submit}>{busy ? "创建中..." : "创建"}</button>
      </div>
    </Modal>
  );
}
