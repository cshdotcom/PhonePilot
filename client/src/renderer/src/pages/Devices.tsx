// 设备管理：本机 adb 设备的发现 / 截图 / 手动控制 / 安装 APK / shell（白名单）
import React, { useEffect, useState } from "react";
import { Badge, Empty, Modal, call, useToast } from "../bridge";

export default function Devices() {
  const [devices, setDevices] = useState<any[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [detail, setDetail] = useState<any>(null);
  const { toast, node } = useToast();

  const refresh = React.useCallback(async () => {
    setLoading(true);
    try {
      const r = await call<any>("devices:list");
      setDevices(r.items || []);
      setError("");
    } catch (e: any) {
      setError(e.message || String(e));
      setDevices([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return (
    <div>
      {node}
      <h2 className="page-title">
        设备
        <span className="spacer" />
        <button className="btn ghost" onClick={() => refresh()}>刷新设备</button>
      </h2>

      {error ? (
        <div className="card" style={{ borderLeft: "3px solid var(--danger)" }}>
          <strong>无法访问 adb</strong>
          <p className="hint">{error}</p>
          <p className="hint">
            请安装 Android platform-tools，并在「设置 → 本地配置」中填写 adb 路径（如 C:\platform-tools\adb.exe 或 /usr/local/bin/adb），
            且确保手机已开启 USB 调试。
          </p>
        </div>
      ) : null}

      {!error && loading ? <Empty text="加载中..." /> : null}
      {!error && !loading && devices.length === 0 ? (
        <Empty text="未发现设备。用 USB 连接手机（开启 USB 调试）或在电脑上运行 adb connect ip:port 后刷新。" />
      ) : null}

      {devices.length ? (
        <table className="tbl">
          <thead>
            <tr><th>序列号</th><th>型号</th><th>系统</th><th>分辨率</th><th>状态</th><th>操作</th></tr>
          </thead>
          <tbody>
            {devices.map((d) => (
              <tr key={d.serial}>
                <td><code className="pill">{d.serial}</code></td>
                <td>{d.model || "-"}</td>
                <td>{d.android_version || "-"}</td>
                <td>{d.screen_size || "-"}</td>
                <td><Badge text={d.status} /></td>
                <td><button className="btn small" onClick={() => setDetail(d)}>详情 / 接管</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}

      {detail ? <DeviceModal device={detail} onClose={() => setDetail(null)} toast={toast} /> : null}
    </div>
  );
}

function DeviceModal(props: { device: any; onClose: () => void; toast: (m: string) => void }) {
  const d = props.device;
  const serial = d.serial;
  const [shot, setShot] = useState("");
  const [busy, setBusy] = useState(false);
  const [x, setX] = useState("540");
  const [y, setY] = useState("960");
  const [text, setText] = useState("");
  const [pkg, setPkg] = useState("com.android.settings");
  const [cmd, setCmd] = useState("getprop ro.build.version.release");
  const [out, setOut] = useState("");

  const run = async (action: string, args: Record<string, any> = {}) => {
    setBusy(true);
    try {
      const r = await call<any>("device:action", { action, args: { serial, ...args } });
      return r;
    } catch (e: any) {
      props.toast(e.message || String(e));
      return null;
    } finally {
      setBusy(false);
    }
  };

  const takeShot = async () => {
    const b64 = await call<string>("device:screenshot", serial).catch((e: any) => {
      props.toast(e.message);
      return "";
    });
    if (b64) setShot(`data:image/png;base64,${b64}`);
  };

  const install = async () => {
    setBusy(true);
    try {
      const r = await call<any>("device:installApk", serial);
      if (r.ok) props.toast("安装成功：" + (r.output || "").slice(0, 80));
    } catch (e: any) {
      props.toast(e.message || String(e));
    }
    setBusy(false);
  };

  return (
    <Modal title={`设备 ${d.model || serial}`} onClose={props.onClose} wide>
      <div className="row" style={{ marginBottom: 12 }}>
        <Badge text={d.status} />
        <span className="hint"><code className="pill">{serial}</code> · Android {d.android_version || "?"}</span>
        <span className="spacer" />
        <button className="btn small ghost" onClick={takeShot}>截图</button>
      </div>

      <div className="grid cols-2">
        <div className="card">
          <strong>实时画面</strong>
          {shot ? <img src={shot} style={{ width: "100%", marginTop: 8, borderRadius: 8, border: "1px solid var(--border)" }} alt="screenshot" /> :
            <Empty text="点击「截图」查看当前屏幕（人工接管时可边看边操作）" />}
        </div>
        <div className="card">
          <strong>手动操作</strong>
          <div className="row" style={{ marginTop: 10 }}>
            <input className="inp" style={{ width: 80 }} value={x} onChange={(e) => setX(e.target.value)} />
            <input className="inp" style={{ width: 80 }} value={y} onChange={(e) => setY(e.target.value)} />
            <button className="btn small" disabled={busy} onClick={() => run("tap", { x: Number(x), y: Number(y) })}>点击坐标</button>
          </div>
          <div className="row" style={{ marginTop: 10 }}>
            <input className="inp" value={text} onChange={(e) => setText(e.target.value)} placeholder="输入文本（中文需 ADB Keyboard）" />
            <button className="btn small" disabled={busy} onClick={() => run("type", { text })}>输入</button>
          </div>
          <div className="row" style={{ marginTop: 10 }}>
            <button className="btn small ghost" disabled={busy} onClick={() => run("keyevent", { code: "BACK" })}>返回</button>
            <button className="btn small ghost" disabled={busy} onClick={() => run("keyevent", { code: "HOME" })}>主屏</button>
            <button className="btn small ghost" disabled={busy} onClick={() => run("swipe", { x1: 540, y1: 1600, x2: 540, y2: 400 })}>上滑</button>
          </div>
          <div className="row" style={{ marginTop: 10 }}>
            <input className="inp" value={pkg} onChange={(e) => setPkg(e.target.value)} placeholder="应用包名" />
            <button className="btn small" disabled={busy} onClick={() => run("launch", { package: pkg })}>打开应用</button>
            <button className="btn small ghost" disabled={busy} onClick={() => run("stop_app", { package: pkg })}>停止</button>
          </div>
        </div>
      </div>

      <div className="card" style={{ marginTop: 12 }}>
        <strong>Shell（白名单内命令）</strong>
        <div className="row" style={{ marginTop: 8 }}>
          <input className="inp" value={cmd} onChange={(e) => setCmd(e.target.value)} />
          <button className="btn small" disabled={busy} onClick={async () => {
            const r = await run("shell", { command: cmd });
            if (r) setOut(`exit=${r.exit_code}\n${r.output || "(无输出)"}`);
          }}>执行</button>
        </div>
        {out ? <pre className="code" style={{ background: "#0f172a", color: "#e2e8f0", padding: 8, borderRadius: 8, marginTop: 8, maxHeight: 160, overflow: "auto" }}>{out}</pre> : null}
      </div>

      <div className="card" style={{ marginTop: 12 }}>
        <strong>安装 APK</strong>
        <div className="row" style={{ marginTop: 8 }}>
          <button className="btn small" disabled={busy} onClick={install}>选择 APK 并安装到设备…</button>
          <span className="hint">安装动作会记录审计事件；远程安装也可由服务端 Web UI 下发</span>
        </div>
      </div>

      <div className="modal-actions">
        <button className="btn ghost" onClick={props.onClose}>关闭</button>
      </div>
    </Modal>
  );
}
