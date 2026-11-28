// 应用卡片（app cards）：每个 App 的操作技巧，供 Agent 上下文使用
import React, { useState } from "react";
import { api } from "../api";
import { Empty, Field, Modal, useData, useToast } from "../ui";
import type { Me } from "../App";

export default function AppCards(props: { me: Me }) {
  const { data, reload, loading } = useData<any>(() => api.get("/api/v1/app-cards"), [], 15000);
  const [edit, setEdit] = useState<any | null>(null);
  const { toast, node } = useToast();

  return (
    <div>
      {node}
      <h2 className="page-title">应用卡片
        <span className="spacer" />
        <button className="btn" onClick={() => setEdit({ package_name: "", app_name: "", notes: "", tips: "", selectors: {} })}>新建卡片</button>
      </h2>
      <div className="hint" style={{ marginBottom: 12 }}>
        应用卡片按包名保存入口/弹窗/操作技巧，自然语言任务执行时会注入 Agent 上下文，提高成功率。
      </div>
      {loading && !data ? <Empty text="加载中..." /> : null}
      {data && data.items.length === 0 ? <Empty text="暂无应用卡片" /> : null}
      {data?.items?.length ? (
        <table className="tbl">
          <thead><tr><th>包名</th><th>应用</th><th>技巧</th><th>备注</th><th>操作</th></tr></thead>
          <tbody>
            {data.items.map((c: any) => (
              <tr key={c.id}>
                <td><code className="pill">{c.package_name}</code></td>
                <td>{c.app_name}</td>
                <td style={{ maxWidth: 300, whiteSpace: "pre-wrap" }}>{c.tips || "-"}</td>
                <td className="hint" style={{ maxWidth: 240 }}>{c.notes || "-"}</td>
                <td>
                  <button className="btn small ghost" onClick={() => setEdit(c)}>编辑</button>
                  <button className="btn small danger" style={{ marginLeft: 6 }} onClick={async () => {
                    if (!window.confirm("删除该卡片？")) return;
                    try { await api.del(`/api/v1/app-cards/${c.id}`); reload(); } catch (e: any) { toast(e.message); }
                  }}>删除</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}

      {edit ? (
        <EditCard card={edit} onClose={() => setEdit(null)} onDone={() => { setEdit(null); reload(); }} toast={toast} />
      ) : null}
    </div>
  );
}

function EditCard(props: { card: any; onClose: () => void; onDone: () => void; toast: (m: string) => void }) {
  const [c, setC] = useState<any>({ ...props.card });
  const [busy, setBusy] = useState(false);
  const upd = (k: string) => (e: any) => setC({ ...c, [k]: e.target.value });

  const submit = async () => {
    setBusy(true);
    try {
      await api.post("/api/v1/app-cards", {
        package_name: c.package_name, app_name: c.app_name,
        notes: c.notes, tips: c.tips, selectors: c.selectors || {},
      });
      props.onDone();
    } catch (e: any) { props.toast(e.message); } finally { setBusy(false); }
  };

  return (
    <Modal title={props.card.id ? "编辑应用卡片" : "新建应用卡片"} onClose={props.onClose}>
      <Field label="包名" hint="如 com.tencent.mm"><input className="inp code" value={c.package_name} onChange={upd("package_name")} /></Field>
      <Field label="应用名称"><input className="inp" value={c.app_name} onChange={upd("app_name")} /></Field>
      <Field label="操作技巧（注入 Agent 上下文）">
        <textarea className="inp code" style={{ minHeight: 120 }} value={c.tips} onChange={upd("tips")}
          placeholder={"例如：\n- 首页右上角「+」发起聊天\n- 弹窗「我知道了」id=com.x:id/btn_ok"} />
      </Field>
      <Field label="备注"><textarea className="inp" value={c.notes} onChange={upd("notes")} /></Field>
      <div className="modal-actions">
        <button className="btn ghost" onClick={props.onClose}>取消</button>
        <button className="btn" disabled={busy || !c.package_name} onClick={submit}>{busy ? "保存中..." : "保存"}</button>
      </div>
    </Modal>
  );
}
