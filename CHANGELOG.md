# 更新日志

## v1.0.0（2026-11-28）

首个公开发布版本。

### 核心
- 自然语言 Agent：观察→计划→执行→验证循环，严格 JSON 决策校验，失败重试与恢复提示，卡死检测，token/预算/步数限制
- ADB 控制层：USB/TCP/无线配对连接、截图、UI 树解析（uiautomator）、约 30 个动作（含中文输入 ADB Keyboard 广播）
- 策略引擎：动作白名单、shell/URL 白名单、敏感词升级人工审批、高风险动作审批流
- 工作流引擎：YAML/JSON 步骤编排，ai_act/if/loop/http_request/notify/human_approval，变量模板，错误策略
- 调度器：cron/一次性/固定间隔，时区，misfire（skip/fire_once/fire_all），并发策略（skip/queue/replace/allow）
- Worker：数据库队列认领、每设备锁、批量任务（batch）与子运行聚合
- Web UI（React 18 + TS + Vite）：启动向导、仪表盘、设备（截图/手动接管）、任务、运行详情（步骤时间线+截图+SSE）、调度、审批、应用卡片、审计、设置
- API：REST + OpenAPI + SSE + Webhook（HMAC 签名）；Cookie/Bearer 双认证；API Key；RBAC；限流；幂等键
- 数据库：SQLite（默认）与 MySQL 8 双支持，启动自动建表与种子数据
- 安全：密钥 Fernet 加密存储、审计日志、提示注入防护、默认仅监听 127.0.0.1

### 测试
- 64 个 pytest 测试（mock 设备 + mock LLM）：动作/策略/调度/工作流/Agent golden 任务/API/RBAC/幂等/审批/多设备批量
- GitHub Actions：ruff、SQLite + MySQL 真实服务测试、前端 TS 构建、Docker 构建与容器健康检查
- Release 流水线：tag 触发，产出 sdist/wheel/前端产物并创建 GitHub Release
