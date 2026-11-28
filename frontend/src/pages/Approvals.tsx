// 审批中心
import React, { useState } from "react";
import { api } from "../api";
import { Badge, Empty, useData, useToast } from "../ui";
import type { Me } from "../App";

export default function Approvals(props: { me: Me }) {
  const [status, setStatus] = useState("pending");
  const { data, reload, loading } = useData<any>(
    () => api.get(`/api/v1/approvals?status=${status}&limit=100`), [status], 4000,
  );
  const { toast, node } = useToast();

  const decide = async (id: number, ok: boolean) => {
    const reason = ok ? "" : window.prompt("拒绝原因（可选）") ?? "";
    try {
      await api.post(`/api/v1/approvals/${id}/${ok ? "approve" : "reject"}`, { reason });
      reload();
      toast(ok ? "已批准" : "已拒绝");
    } catch (e: any) { toast(e.message); }
  };

  return (
    <div>
      {node}
      <h2 className="page-title">审批
        <span className="spacer" />
        <select className="inp" style={{ width: 150 }} value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="pending">待处理</option>
          <option value="approved">已批准</option>
          <option value="rejected">已拒绝</option>
          <option value="all">全部</option>
        </select>
      </h2>
      <div className="hint" style={{ marginBottom: 12 }}>
        高风险动作（安装/卸载/清除数据/受限 shell/含敏感词输入等）在执行前需要人工批准；任务会处于「等待审批」状态。
      </div>
      {loading && !data ? <Empty text="加载中..." /> : null}
      {data && data.items.length === 0 ? <Empty text={status === "pending" ? "没有待处理的审批 🎉" : "暂无记录"} /> : null}
      {data?.items?.length ? (
        <table className="tbl">
          <thead><tr><th>ID</th><th>运行</th><th>风险类型</th><th>内容</th><th>状态</th><th>时间</th><th>操作</th></tr></thead>
          <tbody>
            {data.items.map((a: any) => (
              <tr key={a.id}>
                <td>#{a.id}</td>
                <td><code className="pill">run #{a.run_id}</code></td>
                <td><code className="pill">{a.risk_type}</code></td>
                <td style={{ maxWidth: 380 }}>
                  <details>
                    <summary className="hint">查看动作</summary>
                    <pre className="code">{JSON.stringify(a.payload, null, 2)}</pre>
                  </details>
                </td>
                <td><Badge text={a.status} /></td>
                <td className="hint">{(a.created_at || "").replace("T", " ").slice(0, 19)}</td>
                <td className="row">
                  {a.status === "pending" ? (
                    <>
                      <button className="btn small" onClick={() => decide(a.id, true)}>批准</button>
                      <button className="btn small danger" onClick={() => decide(a.id, false)}>拒绝</button>
                    </>
                  ) : <span className="hint">{a.decided_reason || "-"}</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
    </div>
  );
}
