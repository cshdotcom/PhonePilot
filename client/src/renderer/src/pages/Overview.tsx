// 概览：模式说明 / 服务端状态 / 快捷操作
import React from "react";
import { Badge, Empty, LINK_LABEL, MODE_LABEL, call, useToast } from "../bridge";
import type { AppInfo } from "../App";

const MODE_CARDS: Record<string, { title: string; desc: string; points: string[] }> = {
  local: {
    title: "本地配置（独立运行）",
    desc: "客户端使用自己的本地配置（AI、adb、白名单），不与服务端同步任何数据，服务端也无法在线控制本机。",
    points: ["AI 与数据全部保存在本机（密钥加密存储）", "不向服务端发送任何数据", "仍可在「设置」中手动连接"],
  },
  sync: {
    title: "服务端同步（本地配置 + 数据同步）",
    desc: "客户端使用本地配置，同时把任务与运行记录同步到服务端（自动脱敏 + 服务端加密存储），并允许服务端在线控制。",
    points: ["配置仍以本地为准", "同步数据先脱敏再发送", "服务端 AES-256-GCM 加密存储", "支持服务端远程控制设备"],
  },
  cloud: {
    title: "云端托管（配置由服务端下发）",
    desc: "服务端为客户端下发 AI 与数据策略；本地历史数据默认不可显示（可临时显示并记录事件），数据同样脱敏后加密同步。",
    points: ["AI API 由服务端统一下发", "本地数据默认隐藏，保护隐私", "数据面与控制面均由服务端管理", "可随时切回本地配置"],
  },
};

export default function Overview(props: { info: AppInfo | null; nav: (p: any) => void; reload: () => void }) {
  const info = props.info;
  const { toast, node } = useToast();

  if (!info) return <Empty text="加载中..." />;
  const card = MODE_CARDS[info.mode] || MODE_CARDS.local;

  const switchMode = async (mode: string) => {
    try {
      await call("config:setMode", mode);
      toast(`已切换到「${MODE_LABEL[mode]}」`);
      props.reload();
    } catch (e: any) {
      toast(e.message || String(e));
    }
  };

  return (
    <div>
      {node}
      <h2 className="page-title">概览</h2>
      <div className="grid cols-2">
        <div className="card stat">
          <div className="label">服务端</div>
          <div className="value" style={{ fontSize: 18 }}>
            {info.bound ? (
              <span>
                <Badge text={info.linkState === "connected" ? "online" : "offline"} />
                <span style={{ marginLeft: 8 }}>{info.server.url}</span>
              </span>
            ) : (
              "未绑定"
            )}
          </div>
          <div className="sub">
            {info.bound
              ? `客户端 ID #${info.server.clientId} · 账号 ${info.server.username} · 链路 ${LINK_LABEL[info.linkState]}`
              : "前往「设置 → 服务端」填写地址并登录绑定"}
          </div>
        </div>
        <div className="card stat">
          <div className="label">当前模式</div>
          <div className="value" style={{ fontSize: 18 }}>{MODE_LABEL[info.mode]}</div>
          <div className="sub">
            {info.mode === "cloud" ? `云端配置版本 ${info.cloudRevision?.slice(0, 19) || "-"}` : "配置保存在本机（密钥加密）"}
          </div>
        </div>
      </div>

      <div className="card" style={{ marginTop: 14 }}>
        <strong>{card.title}</strong>
        <p className="hint" style={{ marginTop: 8 }}>{card.desc}</p>
        <ul style={{ marginTop: 8, paddingLeft: 20 }}>
          {card.points.map((p) => <li key={p} className="hint" style={{ marginBottom: 4 }}>{p}</li>)}
        </ul>
        <div className="row" style={{ marginTop: 12 }}>
          {info.mode !== "local" ? <button className="btn ghost" onClick={() => switchMode("local")}>切换到本地配置</button> : null}
          {info.mode !== "sync" ? <button className="btn ghost" onClick={() => switchMode("sync")}>切换到服务端同步</button> : null}
          {info.mode !== "cloud" ? <button className="btn ghost" onClick={() => switchMode("cloud")}>切换到云端托管</button> : null}
        </div>
        {info.mode === "cloud" && !info.bound ? (
          <div className="hint" style={{ marginTop: 8, color: "var(--danger)" }}>云端托管模式需要先绑定服务端（设置 → 服务端）。</div>
        ) : null}
      </div>

      <div className="grid cols-2" style={{ marginTop: 14 }}>
        <div className="card">
          <strong>快速开始</strong>
          <div style={{ marginTop: 10 }}>
            <button className="btn small" onClick={() => props.nav("devices")}>1. 连接与控制设备</button>
          </div>
          <div style={{ marginTop: 8 }}>
            <button className="btn small" onClick={() => props.nav("tasks")}>2. 创建并运行任务</button>
          </div>
          <div style={{ marginTop: 8 }}>
            <button className="btn small" onClick={() => props.nav("settings")}>3. 配置服务端 / AI</button>
          </div>
        </div>
        <div className="card">
          <strong>隐私与安全</strong>
          <ul style={{ marginTop: 8, paddingLeft: 20 }}>
            <li className="hint">同步到服务端的数据一律先脱敏（手机号 / 邮箱 / IMEI / IP / 序列号等）</li>
            <li className="hint">服务端以 AES-256-GCM 加密存储同步数据</li>
            <li className="hint">本地密钥（服务端 secret / AI Key）用系统钥匙串加密</li>
            <li className="hint">本地配置模式下不同步任何数据</li>
          </ul>
        </div>
      </div>
    </div>
  );
}
