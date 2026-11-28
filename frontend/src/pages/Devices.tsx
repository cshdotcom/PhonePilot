// 设备管理：列表 / 刷新 / 连接 / 截图 / UI树 / 手动操作 / 安装 / shell
import React, { useState } from "react";
import { api } from "../api";
import { Badge, Empty, Field, Modal, useData, useToast } from "../ui";
import type { Me } from "../App";

export default function Devices(props: { me: Me }) {
  const { data, reload, loading } = useData<any>(() => api.get("/api/v1/devices"), [], 10000);
  const [connectOpen, setConnectOpen] = useState(false);
  const [detail, setDetail] = useState<any>(null);
  const { toast, node } = useToast();

  const refresh = async () => {
    try {
      await api.post("/api/v1/devices/refresh");
      reload();
      toast("已刷新设备列表");
    } catch (e: any) { toast(e.message); }
  };

  return (
    <div>
      {node}
      <h2 className="page-title">设备
        <span className="spacer" />
        <button className="btn ghost" onClick={refresh}>刷新设备</button>
        <button className="btn" onClick={() => setConnectOpen(true)}>连接设备</button>
      </h2>

      {loading && !data ? <Empty text="加载中..." /> : null}
      {data && data.items.length === 0 ? (
        <Empty text="暂无设备。USB 连接：手机开启 USB 调试后点击「刷新设备」；无线连接：点击「连接设备」输入 ip:port" />
      ) : null}

      {data?.items?.length ? (
        <table className="tbl">
          <thead>
            <tr><th>序列号</th><th>名称</th><th>型号</th><th>系统</th><th>连接</th><th>状态</th><th>操作</th></tr>
          </thead>
          <tbody>
            {data.items.map((d: any) => (
              <tr key={d.id}>
                <td><code className="pill">{d.serial}</code></td>
                <td>{d.name}</td>
                <td>{d.model || "-"}</td>
                <td>{d.android_version || "-"}</td>
                <td>{d.connection_type}</td>
                <td><Badge text={d.status} /></td>
                <td>
                  <button className="btn small" onClick={() => setDetail(d)}>详情 / 接管</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}

      {connectOpen ? <ConnectModal onClose={() => setConnectOpen(false)} onDone={() => { setConnectOpen(false); reload(); }} /> : null}
      {detail ? <DeviceModal device={detail} me={props.me} onClose={() => setDetail(null)} onChanged={() => reload()} /> : null}
    </div>
  );
}

function ConnectModal(props: { onClose: () => void; onDone: () => void }) {
  const [serial, setSerial] = useState("");
  const [pairMode, setPairMode] = useState(false);
  const [host, setHost] = useState("");
  const [port, setPort] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setBusy(true); setError("");
    try {
      if (pairMode) {
        await api.post("/api/v1/devices/pair", { host, port: Number(port), code });
        await api.post("/api/v1/devices/connect", { serial: `${host}:${port}` });
      } else {
        await api.post("/api/v1/devices/connect", { serial });
      }
      props.onDone();
    } catch (e: any) { setError(e.message); } finally { setBusy(false); }
  };

  return (
    <Modal title="连接设备" onClose={props.onClose}>
      <div className="row" style={{ marginBottom: 12 }}>
        <button className={`btn small ${!pairMode ? "" : "ghost"}`} onClick={() => setPairMode(false)}>adb connect (IP:端口)</button>
        <button className={`btn small ${pairMode ? "" : "ghost"}`} onClick={() => setPairMode(true)}>无线配对 (Android 11+)</button>
      </div>
      {pairMode ? (
        <>
          <Field label="配对主机 IP（手机「无线调试」页显示）"><input className="inp" value={host} onChange={(e) => setHost(e.target.value)} placeholder="192.168.1.10" /></Field>
          <Field label="配对端口"><input className="inp" value={port} onChange={(e) => setPort(e.target.value)} placeholder="如 37123" /></Field>
          <Field label="配对码"><input className="inp" value={code} onChange={(e) => setCode(e.target.value)} placeholder="6 位数字" /></Field>
          <div className="hint">配对成功后会自动用「主机IP:端口」连接；注意配对端口与连接端口不同，请再用「adb connect 主机:连接端口」。</div>
        </>
      ) : (
        <Field label="设备地址" hint="USB 设备直接填序列号；TCP 设备填 host:port，如 192.168.1.10:5555">
          <input className="inp" value={serial} onChange={(e) => setSerial(e.target.value)} placeholder="192.168.1.10:5555 或 USB 序列号" />
        </Field>
      )}
      {error ? <div style={{ color: "var(--danger)", marginTop: 8 }}>{error}</div> : null}
      <div className="modal-actions">
        <button className="btn ghost" onClick={props.onClose}>取消</button>
        <button className="btn" disabled={busy} onClick={submit}>{busy ? "连接中..." : "连接"}</button>
      </div>
    </Modal>
  );
}

function DeviceModal(props: { device: any; me: Me; onClose: () => void; onChanged: () => void }) {
  const d = props.device;
  const [shot, setShot] = useState<string>("");
  const [tree, setTree] = useState<any[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [shellCmd, setShellCmd] = useState("getprop ro.build.version.release");
  const [shellOut, setShellOut] = useState("");
  const [tapX, setTapX] = useState("540");
  const [tapY, setTapY] = useState("960");
  const [typeText, setTypeText] = useState("");
  const [apkFile, setApkFile] = useState<File | null>(null);

  const takeShot = async () => {
    setBusy(true);
    try {
      const resp = await api.post(`/api/v1/devices/${d.id}/screenshot`);
      setShot(`data:image/png;base64,${resp.png_base64}`);
    } catch (e: any) { alert(e.message); }
    setBusy(false);
  };

  const loadTree = async () => {
    try {
      const resp = await api.get(`/api/v1/devices/${d.id}/ui-tree`);
      setTree(resp.elements);
    } catch (e: any) { alert(e.message); }
  };

  const manualTap = async () => {
    try {
      await api.post(`/api/v1/devices/${d.id}/tap`, { x: Number(tapX), y: Number(tapY) });
      setTimeout(takeShot, 400);
    } catch (e: any) { alert(e.message); }
  };

  const manualType = async () => {
    if (!typeText) return;
    try {
      await api.post(`/api/v1/devices/${d.id}/type`, { text: typeText });
      setTypeText("");
    } catch (e: any) { alert(e.message); }
  };

  const runShell = async () => {
    try {
      const resp = await api.post(`/api/v1/devices/${d.id}/shell`, { command: shellCmd });
      setShellOut(resp.output || "(无输出)");
    } catch (e: any) { setShellOut("错误: " + e.message); }
  };

  const install = async () => {
    if (!apkFile) return;
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append("file", apkFile);
      await api.post(`/api/v1/devices/${d.id}/install`, fd);
      alert("安装成功");
    } catch (e: any) { alert(e.message); }
    setBusy(false);
  };

  return (
    <Modal title={`设备 ${d.name || d.serial}`} onClose={props.onClose} wide>
      <div className="row" style={{ marginBottom: 12 }}>
        <Badge text={d.status} />
        <span className="hint">序列号 <code className="pill">{d.serial}</code> · {d.model || "未知型号"} · Android {d.android_version || "?"}</span>
        <span className="spacer" />
        <button className="btn small ghost" onClick={takeShot} disabled={busy}>截图</button>
        <button className="btn small ghost" onClick={loadTree}>UI 树</button>
      </div>

      <div className="grid cols-2">
        <div className="card">
          <strong>实时画面</strong>
          {shot ? <img src={shot} style={{ width: "100%", marginTop: 8, borderRadius: 8, border: "1px solid var(--border)" }} alt="screenshot" /> :
            <Empty text="点击「截图」查看当前屏幕（人工接管时可边看边操作）" />}
        </div>
        <div className="card">
          <strong>手动操作（人工接管）</strong>
          <div className="row" style={{ marginTop: 10 }}>
            <input className="inp" style={{ width: 90 }} value={tapX} onChange={(e) => setTapX(e.target.value)} />
            <input className="inp" style={{ width: 90 }} value={tapY} onChange={(e) => setTapY(e.target.value)} />
            <button className="btn small" onClick={manualTap}>点击坐标</button>
          </div>
          <div className="row" style={{ marginTop: 10 }}>
            <input className="inp" value={typeText} onChange={(e) => setTypeText(e.target.value)} placeholder="输入文本（中文需 ADB Keyboard）" />
            <button className="btn small" onClick={manualType}>输入</button>
          </div>
          <div style={{ marginTop: 16 }}>
            <strong>安装 APK</strong>
            <div className="row" style={{ marginTop: 6 }}>
              <input className="inp" type="file" accept=".apk" onChange={(e) => setApkFile(e.target.files?.[0] || null)} />
              <button className="btn small" onClick={install} disabled={!apkFile || busy}>安装</button>
            </div>
          </div>
          {props.me.role === "admin" ? (
            <div style={{ marginTop: 16 }}>
              <strong>Shell（管理员，白名单）</strong>
              <div className="row" style={{ marginTop: 6 }}>
                <input className="inp" value={shellCmd} onChange={(e) => setShellCmd(e.target.value)} />
                <button className="btn small" onClick={runShell}>执行</button>
              </div>
              {shellOut ? <pre className="code" style={{ background: "#0f172a", color: "#e2e8f0", padding: 8, borderRadius: 8, maxHeight: 160, overflow: "auto" }}>{shellOut}</pre> : null}
            </div>
          ) : null}
        </div>
      </div>

      {tree ? (
        <div style={{ marginTop: 14 }}>
          <strong>UI 树（uiautomator）</strong>
          <div style={{ maxHeight: 260, overflow: "auto", border: "1px solid var(--border)", borderRadius: 8, marginTop: 6 }}>
            <table className="tbl">
              <thead><tr><th>#</th><th>文本</th><th>描述</th><th>resource-id</th><th>坐标</th><th>可点击</th></tr></thead>
              <tbody>
                {tree.map((el: any) => (
                  <tr key={el.index}>
                    <td>{el.index}</td><td>{el.text}</td><td>{el.desc}</td>
                    <td style={{ maxWidth: 200, overflow: "hidden", textOverflow: "ellipsis" }}>{el.rid}</td>
                    <td>{Math.round((el.bounds[0] + el.bounds[2]) / 2)},{Math.round((el.bounds[1] + el.bounds[3]) / 2)}</td>
                    <td>{el.clickable ? "是" : ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      <div className="modal-actions">
        <button className="btn ghost" onClick={props.onClose}>关闭</button>
      </div>
    </Modal>
  );
}
