// 本地任务引擎：宏任务（步骤序列）与自然语言任务（Agent 循环），全部在客户端本地执行
import crypto from "node:crypto";

import * as adb from "./adb";
import { chat, extractJson, NL_SYSTEM_PROMPT } from "./localai";
import type { AIOptions } from "./localai";
import { elementsSummary } from "../shared/uidump";
import type { RunRecord, StepResult } from "../shared/types";

export interface MacroTask {
  id: string;
  name: string;
  description: string;
  serial: string;
  steps: Array<{ action: string; args: Record<string, any> }>;
  created_at: string;
  updated_at: string;
}

export type ProgressCb = (record: RunRecord) => void;
export type DoneCb = (record: RunRecord) => void;

const MACRO_ACTIONS = new Set([
  "launch", "stop_app", "tap", "longpress", "swipe", "type", "keyevent",
  "back", "home", "wait", "screenshot", "launch_url",
]);

async function execAction(serial: string, action: string, args: Record<string, any>): Promise<unknown> {
  switch (action) {
    case "launch":
      return adb.launchApp(serial, String(args.package || ""));
    case "stop_app":
      return adb.stopApp(serial, String(args.package || ""));
    case "tap":
      return adb.tap(serial, Number(args.x), Number(args.y));
    case "longpress":
      return adb.longpress(serial, Number(args.x), Number(args.y), Number(args.duration_ms || 800));
    case "swipe":
      return adb.swipe(serial, Number(args.x1), Number(args.y1), Number(args.x2), Number(args.y2), Number(args.duration_ms || 300));
    case "type":
      return adb.typeText(serial, String(args.text ?? ""), Boolean(args.enter));
    case "keyevent":
      return adb.keyevent(serial, String(args.code || "BACK"));
    case "back":
      return adb.keyevent(serial, "BACK");
    case "home":
      return adb.keyevent(serial, "HOME");
    case "wait":
      await new Promise((r) => setTimeout(r, Math.min(60, Math.max(0.1, Number(args.seconds || 1))) * 1000));
      return `waited ${args.seconds || 1}s`;
    case "screenshot":
      return `screenshot ${(await adb.screenshot(serial)).length}B`;
    case "launch_url":
      return adb.launchUrl(serial, String(args.url || ""));
    default:
      throw new Error(`未知动作: ${action}`);
  }
}

/**执行宏任务（步骤序列）。*/
export async function runMacro(task: MacroTask, onProgress: ProgressCb, onDone: DoneCb): Promise<RunRecord> {
  const record: RunRecord = {
    id: crypto.randomUUID(),
    taskId: task.id,
    taskName: task.name,
    kind: "macro",
    serial: task.serial,
    status: "running",
    steps: [],
    started_at: new Date().toISOString(),
  };
  onProgress(record);
  for (const step of task.steps) {
    const s: StepResult = { action: step.action, args: step.args, status: "ok", ts: new Date().toISOString() };
    if (!MACRO_ACTIONS.has(step.action)) {
      s.status = "skipped";
      s.error = `未知动作 ${step.action}`;
    } else {
      try {
        await execAction(task.serial, step.action, step.args || {});
      } catch (e: any) {
        s.status = "failed";
        s.error = String(e.message || e);
      }
    }
    record.steps.push(s);
    onProgress(record);
    if (s.status === "failed") {
      record.status = "failed";
      record.error = s.error;
      break;
    }
  }
  if (record.status === "running") record.status = "succeeded";
  record.finished_at = new Date().toISOString();
  onDone(record);
  return record;
}

/**执行自然语言任务：观察 → LLM 决策 → 执行 → 验证循环。*/
export async function runNaturalLanguage(
  taskName: string,
  prompt: string,
  serial: string,
  ai: AIOptions,
  maxSteps: number,
  onProgress: ProgressCb,
  onDone: DoneCb
): Promise<RunRecord> {
  const record: RunRecord = {
    id: crypto.randomUUID(),
    taskId: "nl-" + crypto.randomUUID().slice(0, 8),
    taskName,
    kind: "nl",
    serial,
    status: "running",
    steps: [],
    started_at: new Date().toISOString(),
  };
  onProgress(record);
  try {
    for (let i = 0; i < maxSteps; i++) {
      // 观察当前屏幕
      const elements = await adb.uiDump(serial).catch(() => []);
      const fg = await adb.foreground(serial).catch(() => "");
      const observation = elementsSummary(elements) || "(无可用元素)";
      // LLM 决策
      const reply = await chat(ai, NL_SYSTEM_PROMPT, `目标：${prompt}\n\n前台应用：${fg}\n屏幕元素：\n${observation}`);
      const decision = extractJson(reply);
      if (!decision) throw new Error("模型输出无法解析为 JSON，已中止");
      const s: StepResult = {
        action: String(decision.action || ""),
        args: decision.args || {},
        thought: String(decision.thought || ""),
        status: "ok",
        ts: new Date().toISOString(),
      };
      record.steps.push(s);
      onProgress(record);
      if (decision.action === "done" || decision.done) {
        record.status = "succeeded";
        record.error = undefined;
        break;
      }
      const args = s.args;
      const action = s.action === "back" || s.action === "home" ? "keyevent" : s.action;
      const mappedArgs = s.action === "back" || s.action === "home" ? { code: s.action.toUpperCase() } : args;
      try {
        await execAction(serial, action, mappedArgs);
      } catch (e: any) {
        s.status = "failed";
        s.error = String(e.message || e);
        onProgress(record);
      }
      await new Promise((r) => setTimeout(r, 800));
    }
    if (record.status === "running") {
      record.status = "failed";
      record.error = `已达到最大步数 ${maxSteps}`;
    }
  } catch (e: any) {
    record.status = "failed";
    record.error = String(e.message || e);
  }
  record.finished_at = new Date().toISOString();
  onDone(record);
  return record;
}
