# 架构设计

## 组件与进程模型

```text
[React Web UI] ──HTTP/SSE── [FastAPI API]
                                  │
                     [Task Service] ── [Scheduler]
                                  │
                          [DB 队列 (SQLite/MySQL)]
                                  │
                     [Worker / Agent Runtime]
                       │          │           │
               [LLM Gateway] [Device Manager] [Policy Engine]
                                  │
                            [ADB Backend]
                                  │
                           Android 手机
```

- **standalone 模式（默认）**：单进程 `python -m phonepilot standalone` 内同时启动 uvicorn API、worker 协程循环、scheduler 协程循环，开箱即用；
- **拆分部署**：`api` / `worker` / `scheduler` 可独立进程，通过数据库队列协同（跨进程用轮询 + SSE 兜底，无需 Redis）。

## 关键数据流

1. 用户/调度器创建 `runs(status=queued)`；
2. worker 每次认领一个 queued run（`UPDATE ... WHERE status='queued'` 原子认领），检查设备占用；
3. 按 `task.type` 分发：
   - `nla`：`AgentEngine` 循环执行；
   - `workflow/macro`：`WorkflowEngine` 按步骤执行；
   - `batch`：创建子任务与子 runs，父 run 进入 `waiting_children`，由 worker 聚合状态；
4. 高风险动作 → `approvals` 表插入待审批记录，run 进入 `waiting_approval`，引擎内轮询审批结果（跨进程安全）；超时 → `paused`；
5. 每步记录 `run_steps`（thought/action/args/result/截图/耗时），截图写入 `artifacts` 目录并登记；
6. 完成后回写 run 状态、tokens、成本，触发 `run.finished` Webhook（HMAC-SHA256 签名）。

## Agent 循环

```
观察(screenshot + uiautomator XML + 前台应用)
  → 构建上下文(任务 + 屏幕摘要 + 历史 + app card + 安全规则)
  → LLM 输出严格 JSON 决策 {thought, action, args, expected_effect, risk, done}
  → 解析(容忍 markdown 围栏/噪声, 失败一次纠错重试)
  → 策略校验(白名单/风险分级/审批)
  → 执行(每步超时, 失败重试一次)
  → 验证(屏幕 hash 变化检测, 连续无变化注入恢复提示)
  → 记录 run_steps + 工件
```

- 视觉：`agent.use_vision` 且配置了视觉模型时，截图以 base64 一起发送；否则仅 UI 树文本；
- 提示注入防护：屏幕内容用 `<screen>` 包裹并声明为不可信数据；系统提示词优先级最高；
- 人工接管：`human_takeover` 动作或审批超时会暂停 run，管理员在「设备」页手动 tap/type 后点「恢复」（v1 恢复会从头重跑，见已知限制）。

## 设备层抽象

`DeviceBackend` 定义了发现/观察/输入/应用管理接口，P0 提供：

- `AdbBackend`：通过 adb CLI 子进程（asyncio），支持 USB/TCP/配对；
- `MockBackend`：确定性脚本化虚拟设备（测试与无设备演示）。

后续可按同一接口扩展 Shizuku / 远程 ADB 池 / iOS / HarmonyOS。

## 调度器

- cron 用 croniter 在**调度时区**（默认 Asia/Shanghai）计算下一次触发，转换成 UTC 无时区时间存储；
- misfire：距 `next_run_at` 超过 600 秒视为错过，按 `skip / fire_once / fire_all(封顶3)` 处理；
- 并发策略：`skip`（上轮未结束直接跳过）/ `queue` / `replace`（取消旧 run）/ `allow`；
- 附加职责：过期工件清理（按保留天数）、one_time 补算。

## schema 演进

P0 使用 `Base.metadata.create_all()`（新库一键建表）。schema 变更路线：Alembic 迁移（P1），在此之前新增列需手动 ALTER 或重建库（开发阶段）。

## 已知限制（v1.0.0）

- 暂停后「恢复」会从任务头重跑（不保留 Agent 上下文续跑）；
- Agent 的 app_card 通过包名人工关联，尚无自动匹配；
- SSE 事件仅单进程内广播（standalone 模式）；拆分部署时前端轮询兜底；
- 录屏、OCR 兜底、MCP Server、可视化编排在 P1/P2 路线图。
