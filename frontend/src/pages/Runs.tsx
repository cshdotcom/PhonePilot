// 运行列表 + 运行详情（步骤时间线/截图/SSE）
import React, { useEffect, useState } from "react";
import { api, openEvents } from "../api";
import { Badge, Empty, useData, useToast } from "../ui";
import type { Me, Page } from "../App";

export default function Runs(props: { me: Me; nav: (p: Page, params?: any) => void }) {
  const [status, setStatus] = useState("");
  const { data, loading } = useData<any>(
    () => api.get(`/api/v1/runs?limit=30${status ? `&status=${status}` : ""}`),
    [status], 5000,
  );

  return (
    <div>
      <h2 className="page-title">运行
        <span className="spacer" />
        <select className="inp" style={{ width: 160 }} value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">全部状态</option>
          <option value="queued">排队中</option>
          <option value="running">运行中</option>
          <option value="waiting_approval">等待审批</option>
          <option value="paused">已暂停</option>
          <option value="succeeded">成功</option>
          <option value="failed">失败</option>
          <option value="cancelled">已取消</option>
        </select>
      </h2>
      {loading && !data ? <Empty text="加载中..." /> : null}
      {data && data.items.length === 0 ? <Empty text="暂无运行记录" /> : null}
      {data?.items?.length ? (
        <table className="tbl">
          <thead><tr><th>ID</th><th>任务</th><th>设备</th><th>状态</th><th>触发</th><th>耗时</th><th>Tokens</th><th>时间</th></tr></thead>
          <tbody>
            {data.items.map((r: any) => (
              <tr key={r.id} className="clickable" onClick={() => props.nav("runDetail", { runId: r.id })}>
                <td>#{r.id}</td>
                <td>{r.task_name}</td>
                <td><code className="pill">{r.device_serial || "-"}</code></td>
                <td><Badge text={r.status} /></td>
                <td>{r.trigger_type}</td>
                <td>{duration(r)}</td>
                <td>{r.tokens || 0}</td>
                <td className="hint">{(r.created_at || "").replace("T", " ").slice(0, 19)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
    </div>
  );
}

function duration(r: any): string {
  if (!r.started_at) return "-";
  const end = r.finished_at ? new Date(r.finished_at).getTime() : Date.now();
  const ms = end - new Date(r.started_at).getTime();
  return ms > 60000 ? `${Math.round(ms / 60000)}m` : `${Math.round(ms / 1000)}s`;
}

export function RunDetail(props: { runId: number; me: Me; nav: (p: Page, params?: any) => void }) {
  const running = (s: string) => ["queued", "running", "waiting_approval", "paused", "waiting_children"].includes(s);
  const { data: run, reload } = useData<any>(() => api.get(`/api/v1/runs/${props.runId}`), [props.runId], 3000);
  const { data: stepsData, reload: reloadSteps } = useData<any>(() => api.get(`/api/v1/runs/${props.runId}/steps`), [props.runId], 3000);
  const [zoom, setZoom] = useState<string>("");
  const { toast, node } = useToast();

  useEffect(() => {
    if (!run || !running(run.status)) return;
    const close = openEvents(props.runId, (ev: any) => {
      if (ev.type === "status") { reload(); toast(`状态变更：${ev.status}`); }
      if (ev.type === "step") reloadSteps();
    });
    return close;
  }, [run?.status]); // eslint-disable-line

  if (!run) return <Empty text="加载中..." />;
  const steps = stepsData?.items || [];

  const control = async (action: string) => {
    try {
      await api.post(`/api/v1/runs/${props.runId}/${action}`);
      reload();
      toast(`已${action === "cancel" ? "取消" : action === "pause" ? "暂停" : "恢复"}`);
    } catch (e: any) { toast(e.message); }
  };

  return (
    <div>
      {node}
      <h2 className="page-title">
        <button className="btn ghost small" onClick={() => props.nav("runs")}>← 返回</button>
        运行 #{run.id} · {run.task_name}
        <span className="spacer" />
        {running(run.status) ? (
          <>
            {run.status === "running" ? <button className="btn ghost" onClick={() => control("pause")}>暂停</button> : null}
            {["paused", "waiting_approval"].includes(run.status) ? <button className="btn" onClick={() => control("resume")}>恢复</button> : null}
            <button className="btn danger" onClick={() => control("cancel")}>取消</button>
          </>
        ) : <button className="btn ghost" onClick={() => api.post(`/api/v1/runs/${props.runId}/retry`).then((r: any) => props.nav("runDetail", { runId: r.run_id }))}>重跑</button>}
      </h2>

      <div className="grid stats" style={{ marginBottom: 16 }}>
        <div className="card stat"><div className="label">状态</div><div className="value"><Badge text={run.status} /></div></div>
        <div className="card stat"><div className="label">设备</div><div className="value" style={{ fontSize: 16 }}>{run.device_serial || "-"}</div></div>
        <div className="card stat"><div className="label">步骤数</div><div className="value">{steps.length}</div></div>
        <div className="card stat"><div className="label">Tokens / 成本</div><div className="value" style={{ fontSize: 18 }}>{run.tokens || 0} / {run.cost ?? 0}</div></div>
        <div className="card stat"><div className="label">开始时间</div><div className="value" style={{ fontSize: 14 }}>{(run.started_at || "-").replace("T", " ").slice(0, 19)}</div></div>
      </div>

      {run.error_code ? <div className="card" style={{ marginBottom: 14, borderColor: "var(--danger)" }}>
        <strong style={{ color: "var(--danger)" }}>{run.error_code}</strong>
        <div style={{ marginTop: 4 }}>{run.error_message}</div>
      </div> : null}
      {run.summary ? <div className="card" style={{ marginBottom: 14 }}><strong>结果摘要</strong><div style={{ marginTop: 4 }}>{run.summary}</div></div> : null}

      <h3>步骤时间线</h3>
      {steps.length === 0 ? <Empty text="尚无步骤记录" /> : null}
      {steps.map((s: any) => <StepCard key={s.id} step={s} onZoom={setZoom} />)}

      {zoom ? (
        <div className="modal-mask" onClick={() => setZoom("")}>
          <img src={zoom} style={{ maxHeight: "92vh", maxWidth: "94vw", borderRadius: 10 }} alt="screenshot" />
        </div>
      ) : null}
    </div>
  );
}

function StepCard(props: { step: any; onZoom: (url: string) => void }) {
  const s = props.step;
  const [shot, setShot] = useState<string>("");
  const load = async () => {
    if (!s.screenshot_path || shot) return;
    try { setShot(await api.blob(`/api/v1/runs/${s.run_id}/steps/${s.index}/screenshot`)); } catch { /* ignore */ }
  };
  useEffect(() => { load(); }); // eslint-disable-line
  return (
    <div className="step">
      <div className="head">
        <span className="idx">#{s.index}</span>
        <code className="pill">{s.action}</code>
        <Badge text={s.status} />
        <span className="spacer" />
        <span className="hint">{s.model ? `${s.model} · ` : ""}{s.latency_ms}ms</span>
      </div>
      {s.thought ? <div className="thought">{s.thought}</div> : null}
      {s.action_args ? <pre className="code">{JSON.stringify(s.action_args, null, 2)}</pre> : null}
      {s.action_result ? (
        <div style={{ fontSize: 13, marginTop: 4 }}>
          {s.action_result.ok ? "✅ " : "❌ "}{s.action_result.message}
          {s.action_result.data && Object.keys(s.action_result.data).length ? (
            <details style={{ marginTop: 4 }}><summary className="hint">数据</summary>
              <pre className="code">{JSON.stringify(s.action_result.data, null, 2)}</pre>
            </details>
          ) : null}
        </div>
      ) : null}
      {shot ? <img className="screenshot-thumb" src={shot} onClick={() => props.onZoom(shot)} alt="step screenshot" /> : null}
    </div>
  );
}
