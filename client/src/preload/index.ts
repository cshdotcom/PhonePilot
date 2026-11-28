// 预加载脚本：暴露安全 IPC 桥（contextIsolation）
import { contextBridge, ipcRenderer } from "electron";

contextBridge.exposeInMainWorld("pp", {
  invoke: (channel: string, data?: unknown): Promise<unknown> => ipcRenderer.invoke(channel, data),
  on: (channel: string, cb: (payload: unknown) => void): (() => void) => {
    const listener = (_e: Electron.IpcRendererEvent, payload: unknown) => cb(payload);
    ipcRenderer.on(channel, listener);
    return () => ipcRenderer.removeListener(channel, listener);
  },
});
