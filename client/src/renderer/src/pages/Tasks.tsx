// 任务：宏任务编辑（步骤序列）+ 自然语言任务运行（本地或云端下发的 AI 配置）
import React, { useEffect, useState } from "react";
import { Empty, Field, Modal, call, useEvent, useToast } from "../bridge";
import type { AppInfo } from "../App";

interface MacroTask {
  id: string;
  name: string;
  description: string;
  serial: string;
  steps: Array<{ action: string; args: Record<string, any> }>;
  created_at?: string;
  updated_at?: string;
}

const ACTIONS = ["launch", "stop_app", "tap", "longpress", "swipe", "type", "keyevent", "back", "home", "wait", "screenshot", "launch_url"];

export default function Tasks(props: { info: AppInfo | null }) {
  const [tasks, setTasks] = useState<MacroTask[]>([]);
  const [hidden, setHidden] = useState(false);
  const [editOpen, setEditOpen] = useState(false);
  const [editing, setEditing] = useState<MacroTask | null>(null);
  const [nlOpen, setNlOpen] = useState(false);
  const [devices, setDevices] = useState<any[]>([]);
  const { toast, node } = useToast();

  const reload = React.useCallback(async () => {
    try {
      const r = await call<any>("tasks:list");
      setHidden(Boolean(r.hidden));
      setTasks(r.items || []);
    } catch (e: any) {
      toast(e.message);
    }
    try {
      const d = await call<any>("devices:list");
      setDevices(d.items || []);
    } catch {
      setDevices([]);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  useEvent("config", () => void reload());

  const reveal = async () => {
    const r = await call<any>("ui:revealLocalData");
    if (r.revealed) {
      toast("已临时显示本地数据（此操作已记录事件）");
      void reload();
    } else {
      toast("已恢复隐藏");
      void reload();
    }
  };

  const runTask = async (t: MacroTask) => {
    try {
      await call("tasks:runMacro", t);
      toast(`任务「${t.name}」已开始运行`);
    } catch (e: any) {
      toast(e.message);
    }
  };

  const del = async (t: MacroTask) => {
    if (!confirm(`删除任务「${t.name}」？`)) return;
    await call("tasks:delete", t.id);
    void reload();
  };

  if (hidden) {
    return (
      <div>
        {node}
        <h2 className="page-title">任务</h2>
        <div className="card" style={{ borderLeft: "3px solid var(--warning, #f59e0b)" }}>
          <strong>云端托管模式：本地数据默认不可显示</strong>
          <p className="hint" style={{ marginTop: 8 }}>
            当前使用服务端下发的配置，本地任务与运行数据已隐藏。如需临时查看本地数据，请点击下方按钮；
            该操作会记录一条事件并同步到服务端（脱敏后加密存储）。
          </p>
          <button className="btn" style={{ marginTop: 8 }} onClick={reveal}>临时显示本地数据</button>
        </div>
      </div>
    );
  }

  return (
    <div>
      {node}
      <h2 className="page-title">
        任务
        <span className="spacer" />
        <button className="btn ghost" onClick={() => setNlOpen(true)}>自然语言任务</button>
        <button className="btn" onClick={() => { setEditing(null); setEditOpen(true); }}>新建宏任务</button>
      </h2>

      {tasks.length === 0 ? <Empty text="暂无任务。可新建宏任务（步骤序列），或用自然语言描述目标由 AI 驱动执行。" /> : null}

      {tasks.length ? (
        <table className="tbl">
          <thead>
            <tr><th>名称</th><th>说明</th><th>设备</th><th>步骤数</th><th>更新时间</th><th>操作</th></tr>
          </thead>
          <tbody>
            {tasks.map((t) => (
              <tr key={t.id}>
                <td><strong>{t.name}</strong></td>
                <td className="hint">{t.description || "-"}</td>
                <td><code className="pill">{t.serial || "运行时选择"}</code></td>
                <td>{t.steps?.length || 0}</td>
                <td className="hint">{t.updated_at ? new Date(t.updated_at).toLocaleString() : "-"}</td>
                <td>
                  <button className="btn small" onClick={() => runTask(t)}>运行</button>
                  <button className="btn small ghost" style={{ marginLeft: 6 }} onClick={() => { setEditing(t); setEditOpen(true); }}>编辑</button>
                  <button className="btn small ghost" style={{ marginLeft: 6 }} onClick={() => del(t)}>删除</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}

      {editOpen ? (
        <EditTaskModal
          task={editing}
          devices={devices}
          onClose={() => setEditOpen(false)}
          onDone={() => { setEditOpen(false); void reload(); }}
        />
      ) : null}
      {nlOpen ? <NLTaskModal devices={devices} onClose={() => setNlOpen(false)} /> : null}
    </div>
  );
}

function EditTaskModal(props: { task: MacroTask | null; devices: any[]; onClose: () => void; onDone: () => void }) {
  const [name, setName] = useState(props.task?.name || "");
  const [desc, setDesc] = useState(props.task?.description || "");
  const [serial, setSerial] = useState(props.task?.serial || "");
  const [steps, setSteps] = useState<Array<{ action: string; args: Record<string, any> }>>(
    props.task?.steps?.length ? [...props.task.steps] : [{ action: "launch", args: { package: "com.android.settings" } }]
  );
  const [busy, setBusy] = useState(false);
  const { toast } = useToast();

  const setStep = (i: number, patch: Partial<{ action: string; args: Record<string, any> }>) => {
    setSteps((prev) => prev.map((s, idx) => (idx === i ? { ...s, ...patch } : s)));
  };

  const save = async () => {
    if (!name.trim()) {
      toast("请填写任务名称");
      return;
    }
    setBusy(true);
    try {
      await call("tasks:save", {
        id: props.task?.id || "",
        name: name.trim(),
        description: desc,
        serial,
        steps,
        created_at: props.task?.created_at,
      });
      props.onDone();
    } catch (e: any) {
      toast(e.message);
    }
    setBusy(false);
  };

  return (
    <Modal title={props.task ? "编辑宏任务" : "新建宏任务"} onClose={props.onClose} wide>
      <div className="grid cols-2">
        <div>
          <Field label="任务名称"><input className="inp" value={name} onChange={(e) => setName(e.target.value)} placeholder="如：每日打卡" /></Field>
          <Field label="说明"><input className="inp" value={desc} onChange={(e) => setDesc(e.target.value)} /></Field>
          <Field label="默认设备" hint="运行时可覆盖">
            <select className="inp" value={serial} onChange={(e) => setSerial(e.target.value)}>
              <option value="">（运行时选择）</option>
              {props.devices.map((d: any) => <option key={d.serial} value={d.serial}>{d.model || d.serial} · {d.serial}</option>)}
            </select>
          </Field>
        </div>
        <div className="card">
          <strong>步骤</strong>
          {steps.map((s, i) => (
            <div key={i} className="row" style={{ marginTop: 8 }}>
              <span className="pill">{i + 1}</span>
              <select className="inp" style={{ maxWidth: 130 }} value={s.action} onChange={(e) => setStep(i, { action: e.target.value })}>
                {ACTIONS.map((a) => <option key={a} value={a}>{a}</option>)}
              </select>
              <input
                className="inp"
                value={JSON.stringify(s.args || {})}
                onChange={(e) => {
                  try {
                    setStep(i, { args: JSON.parse(e.target.value) });
                  } catch {
                    /* 容忍编辑中间态 */
                  }
                }}
              />
              <button className="btn small ghost" onClick={() => setSteps((prev) => prev.filter((_, idx) => idx !== i))}>删除</button>
            </div>
          ))}
          <button className="btn small" style={{ marginTop: 10 }} onClick={() => setSteps((prev) => [...prev, { action: "tap", args: { x: 540, y: 960 } }])}>
            添加步骤
          </button>
        </div>
      </div>
      <div className="modal-actions">
        <button className="btn ghost" onClick={props.onClose}>取消</button>
        <button className="btn" disabled={busy} onClick={save}>{busy ? "保存中..." : "保存任务"}</button>
      </div>
    </Modal>
  );
}

function NLTaskModal(props: { devices: any[]; onClose: () => void }) {
  const [prompt, setPrompt] = useState("打开系统设置，确认进入设置页面");
  const [serial, setSerial] = useState(props.devices[0]?.serial || "");
  const [maxSteps, setMaxSteps] = useState(10);
  const [record, setRecord] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const { toast } = useToast();

  useEvent("run-progress", (rec) => {
    if (rec && rec.kind === "nl") setRecord(rec);
  });

  const start = async () => {
    if (!serial) {
      toast("请先选择设备");
      return;
    }
    if (!prompt.trim()) {
      toast("请描述任务目标");
      return;
    }
    setBusy(true);
    setRecord(null);
    try {
      await call("tasks:runNL", { name: prompt.slice(0, 30), prompt, serial, maxSteps });
      toast("自然语言任务已启动");
    } catch (e: any) {
      toast(e.message);
    }
    setBusy(false);
  };

  return (
    <Modal title="自然语言任务（AI 驱动）" onClose={props.onClose} wide>
      <div className="hint" style={{ marginBottom: 10 }}>
        使用当前生效的 AI 配置（云端托管模式 = 服务端下发；其他模式 = 本地配置）。
        模型每步输出一个动作（观察 → 决策 → 执行 → 验证），敏感操作请人工接管。
      </div>
      <div className="grid cols-2">
        <div>
          <Field label="任务目标（自然语言）">
            <textarea className="inp" rows={4} value={prompt} onChange={(e) => setPrompt(e.target.value)} />
          </Field>
          <Field label="设备">
            <select className="inp" value={serial} onChange={(e) => setSerial(e.target.value)}>
              {props.devices.length === 0 ? <option value="">（无可用设备）</option> :
                props.devices.map((d: any) => <option key={d.serial} value={d.serial}>{d.model || d.serial} · {d.serial}</option>)}
            </select>
          </Field>
          <Field label="最大步数"><input className="inp" type="number" value={maxSteps} onChange={(e) => setMaxSteps(Number(e.target.value))} /></Field>
        </div>
        <div className="card">
          <strong>执行过程</strong>
          {!record ? <Empty text="点击「开始运行」后，这里实时显示每一步的思考与动作" /> : (
            <div style={{ marginTop: 8 }}>
              <div>状态：<span className={`badge ${record.status === "succeeded" ? "succeeded" : record.status === "failed" ? "failed" : "running"}`}>{record.status}</span></div>
              {record.steps?.map((s: any, i: number) => (
                <div key={i} className="hint" style={{ marginTop: 6 }}>
                  [{i + 1}] <strong>{s.action}</strong> {s.thought ? `— ${s.thought}` : ""}
                  {s.error ? <span style={{ color: "var(--danger)" }}>（{s.error}）</span> : null}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
      <div className="modal-actions">
        <button className="btn ghost" onClick={props.onClose}>关闭</button>
        <button className="btn" disabled={busy || !serial} onClick={start}>{busy ? "运行中..." : "开始运行"}</button>
      </div>
    </Modal>
  );
}
