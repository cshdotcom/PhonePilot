// 运行记录：本地宏/自然语言任务的执行历史（云端托管模式下默认隐藏）
import React, { useEffect, useState } from "react";
import { Badge, Empty, call, useEvent, useToast } from "../bridge";
import type { AppInfo } from "../App";

export default function Runs(props: { info: AppInfo | null }) {
  const [runs, setRuns] = useState<any[]>([]);
  const [hidden, setHidden] = useState(false);
  const { toast, node } = useToast();

  const reload = React.useCallback(async () => {
    try {
      const r = await call<any>("runs:list");
      setHidden(Boolean(r.hidden));
      setRuns(r.items || []);
    } catch (e: any) {
      toast(e.message);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  useEvent("runs-changed", () => void reload());
  useEvent("config", () => void reload());

  const reveal = async () => {
    const r = await call<any>("ui:revealLocalData");
    toast(r.revealed ? "已临时显示本地数据（已记录事件）" : "已恢复隐藏");
    void reload();
  };

  if (hidden) {
    return (
      <div>
        {node}
        <h2 className="page-title">运行</h2>
        <div className="card" style={{ borderLeft: "3px solid var(--warning, #f59e0b)" }}>
          <strong>云端托管模式：本地数据默认不可显示</strong>
          <p className="hint" style={{ marginTop: 8 }}>运行记录属于本地数据，已在云端托管模式下隐藏。如需查看请临时显示（会记录事件）。</p>
          <button className="btn" style={{ marginTop: 8 }} onClick={reveal}>临时显示本地数据</button>
        </div>
      </div>
    );
  }

  return (
    <div>
      {node}
      <h2 className="page-title">运行</h2>
      {runs.length === 0 ? <Empty text="暂无运行记录。到「任务」页运行一个任务试试。" /> : null}
      {runs.length ? (
        <table className="tbl">
          <thead>
            <tr><th>任务</th><th>类型</th><th>设备</th><th>状态</th><th>步骤</th><th>开始时间</th><th>耗时</th></tr>
          </thead>
          <tbody>
            {runs.map((r) => {
              const started = r.started_at ? new Date(r.started_at).getTime() : 0;
              const finished = r.finished_at ? new Date(r.finished_at).getTime() : 0;
              const dur = started && finished ? ((finished - started) / 1000).toFixed(1) + "s" : "-";
              return (
                <tr key={r.id}>
                  <td><strong>{r.taskName}</strong></td>
                  <td>{r.kind === "nl" ? "自然语言" : "宏任务"}</td>
                  <td><code className="pill">{r.serial}</code></td>
                  <td><Badge text={r.status === "succeeded" ? "succeeded" : r.status === "failed" ? "failed" : "running"} /></td>
                  <td>{r.steps?.length || 0}</td>
                  <td className="hint">{r.started_at ? new Date(r.started_at).toLocaleString() : "-"}</td>
                  <td>{dur}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      ) : null}
    </div>
  );
}
