// 仪表盘
import React from "react";
import { api } from "../api";
import { Badge, Empty, Stat, useData } from "../ui";
import type { Me, Page } from "../App";

interface Summary {
  devices: { total: number; online: number };
  runs: { active: number; today: number; success_rate_7d: number | null };
  cost: { today: number; tokens_today: number };
  approvals_pending: number;
  recent_failures: Array<{ id: number; task_id: number; error_code: string; error_message: string }>;
}

export default function Dashboard(props: { me: Me; nav: (p: Page, params?: any) => void }) {
  const { data, error, loading } = useData<Summary>(() => api.get("/api/v1/stats/summary"), [], 8000);
  const { data: recent } = useData<any>(() => api.get("/api/v1/runs?limit=8"), [], 5000);

  if (loading && !data) return <Empty text="加载中..." />;
  if (error) return <Empty text={`加载失败：${error}`} />;
  if (!data) return null;

  return (
    <div>
      <h2 className="page-title">仪表盘</h2>
      <div className="grid stats">
        <Stat label="在线设备" value={`${data.devices.online}/${data.devices.total}`}
          sub="在线 / 总数（去设备页刷新）" />
        <Stat label="进行中运行" value={data.runs.active} sub="含排队/等待审批" />
        <Stat label="今日运行" value={data.runs.today} />
        <Stat label="7 日成功率"
          value={data.runs.success_rate_7d == null ? "-" : `${Math.round(data.runs.success_rate_7d * 100)}%`} />
        <Stat label="今日消耗" value={data.cost.today.toFixed(4)} sub={`${data.cost.tokens_today} tokens`} />
        <Stat label="待审批" value={data.approvals_pending} sub="点击左侧「审批」处理" />
      </div>

      <h3 style={{ margin: "22px 0 10px" }}>最近运行</h3>
      {recent?.items?.length ? (
        <table className="tbl">
          <thead><tr><th>ID</th><th>任务</th><th>设备</th><th>状态</th><th>触发</th><th>摘要 / 错误</th></tr></thead>
          <tbody>
            {recent.items.map((r: any) => (
              <tr key={r.id} className="clickable" onClick={() => props.nav("runDetail", { runId: r.id })}>
                <td>#{r.id}</td>
                <td>{r.task_name}</td>
                <td><code className="pill">{r.device_serial || "-"}</code></td>
                <td><Badge text={r.status} /></td>
                <td>{r.trigger_type}</td>
                <td style={{ maxWidth: 320 }}>{r.error_message || r.summary || "-"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : <Empty text="暂无运行记录，去「任务」页创建并运行一个任务吧" />}

      {data.recent_failures.length ? (
        <>
          <h3 style={{ margin: "22px 0 10px" }}>最近失败</h3>
          <table className="tbl">
            <thead><tr><th>Run</th><th>错误码</th><th>信息</th></tr></thead>
            <tbody>
              {data.recent_failures.map((f) => (
                <tr key={f.id}>
                  <td>#{f.id}</td>
                  <td><code className="pill">{f.error_code || "-"}</code></td>
                  <td>{f.error_message}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      ) : null}
    </div>
  );
}
