// 客户端主进程入口：窗口 / 生命周期 / 服务端链路
import { app, BrowserWindow } from "electron";
import path from "node:path";

import * as adb from "./adb";
import { initIpc } from "./ipc";
import { Store } from "./store";
import { ServerLink } from "./serverlink";

// 单实例锁
if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  let mainWindow: BrowserWindow | null = null;

  function send(type: string, data?: unknown): void {
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send("pp:event", { type, data, ts: new Date().toISOString() });
    }
  }

  function createWindow(): void {
    mainWindow = new BrowserWindow({
      width: 1400,
      height: 900,
      minWidth: 1000,
      minHeight: 680,
      show: false,
      title: "PhonePilot Client",
      webPreferences: {
        preload: path.join(__dirname, "../preload/index.js"),
        contextIsolation: true,
        nodeIntegration: false,
        sandbox: true,
      },
    });
    mainWindow.once("ready-to-show", () => mainWindow?.show());
    mainWindow.on("closed", () => {
      mainWindow = null;
    });
    mainWindow.setMenuBarVisibility(false);

    const devUrl = process.env.VITE_DEV_SERVER_URL;
    if (devUrl) {
      void mainWindow.loadURL(devUrl);
    } else {
      void mainWindow.loadFile(path.join(__dirname, "../renderer/index.html"));
    }
  }

  app.whenReady().then(() => {
    // 本地配置与服务端链路
    const store = new Store();
    adb.setAdbPath(store.data.local.adbPath);

    const link = new ServerLink(store, {
      onStateChange: (s) => send("link-state", s),
      onConfigPush: (c) => send("config-push", { revision: c.revision, model: c.ai?.model, data: c.data }),
      onLog: (level, msg) => send("log", { level, message: msg }),
    });

    createWindow();
    if (mainWindow) {
      initIpc(store, link, mainWindow.webContents);
    }

    app.on("second-instance", () => {
      if (mainWindow) {
        if (mainWindow.isMinimized()) mainWindow.restore();
        mainWindow.focus();
      }
    });

    app.on("activate", () => {
      if (BrowserWindow.getAllWindows().length === 0) createWindow();
    });

    // 根据模式自动连接（本地配置模式不连）
    link.autoStart();
  });

  app.on("window-all-closed", () => {
    if (process.platform !== "darwin") app.quit();
  });

  app.on("before-quit", () => {
    // 由 ipc / link 管理；这里无需额外处理（ServerLink 断开由进程退出承担）
  });
}
