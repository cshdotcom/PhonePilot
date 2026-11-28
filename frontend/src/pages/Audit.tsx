// 审计日志
import React, { useState } from "react";
import { api } from "../api";
import { Empty, useData } from "../ui";
import type { Me } from "../App";

export default function Audit(props: { me: Me }) {
  const [action, setAction] = useState("");
  const { data, loading } = useData<any>(
    () => api.get(`/api/v1/audit-logs?limit=100${action ? `&action=${action}` : ""}`),
    [action], 8000,
  );

  return (
    <div>
      <h2 className="page-title">审计
        <span className="spacer" />
        <select className="inp" style={{ width: 200 }} value={action} onChange={(e) => setAction(e.target.value)}>
          <option value="">全部动作</option>
          <option value="task.create">任务创建</option>
          <option value="task.run">任务运行</option>
          <option value="devices.shell">设备 shell</option>
          <option value="devices.install">APK 安装</option>
          <option value="devices.manual_tap">手动点击</option>
          <option value="devices.manual_type">手动输入</option>
          <option value="approval.approve">审批通过</option>
          <option value="approval.reject">审批拒绝</option>
          <option value="auth.login">登录</option>
        </select>
      </h2>
      {loading && !data ? <Empty text="加载中..." /> : null}
      {data && data.items.length === 0 ? <Empty text="暂无审计记录" /> : null}
      {data?.items?.length ? (
        <table className="tbl">
          <thead><tr><th>ID</th><th>时间</th><th>用户</th><th>动作</th><th>对象</th><th>详情</th></tr></thead>
          <tbody>
            {data.items.map((a: any) => (
              <tr key={a.id}>
                <td>#{a.id}</td>
                <td className="hint">{(a.created_at || "").replace("T", " ").slice(0, 19)}</td>
                <td>{a.username || "-"}</td>
                <td><code className="pill">{a.action}</code></td>
                <td>{a.target_type}{a.target_id ? ` #${a.target_id}` : ""}</td>
                <td style={{ maxWidth: 360 }}>
                  <details><summary className="hint">展开</summary>
                    <pre className="code" style={{ whiteSpace: "pre-wrap" }}>{a.detail}</pre>
                  </details>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
    </div>
  );
}
