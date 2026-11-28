# 更新日志

## v1.1.0（2026-11-28）

全平台桌面客户端 + 服务端客户端管理子系统。

### 桌面客户端（Windows / macOS / Linux，Electron + TypeScript）
- 完整本地功能：adb 设备发现 / 截图 / 手动接管（点击、滑动、输入、按键、启动/停止应用）/ 安装 APK / 白名单 shell；本地宏任务引擎 + 自然语言任务（观察→决策→执行→验证循环）；本地运行历史
- 服务端绑定：设置中填写服务端地址 → 弹出登录界面 → 账号登录后自动获得客户端 ID 并绑定；服务端即可对客户端在线控制与下发配置
- 三种配置模式：
  - `本地配置`：使用本地配置，不与服务端同步任何数据（服务端显示离线）
  - `服务端同步`：本地配置 + 任务/运行/设备数据脱敏后同步（服务端 AES-256-GCM 加密存储），允许在线控制
  - `云端托管`：AI API 与数据策略由服务端统一下发；本地数据默认不可显示（可临时显示并记录事件）
- 隐私：同步数据一律先在客户端脱敏（手机号 / 邮箱 / IMEI / IP / MAC / 序列号 / 密钥）；本地敏感值（服务端 secret、AI Key）用系统钥匙串（safeStorage）加密存储
- 客户端自主权：可随时关闭「允许远程控制」「允许配置下发」
- 编译产物（Release 流水线自动构建）：Windows nsis 安装包 + portable、macOS dmg/zip（x64 + arm64）、Linux AppImage/deb（x64）

### 服务端（客户端管理子系统）
- 数据模型：新增 `clients`、`client_sync_data` 表；`devices` 增加 `source`/`client_uid`（存量库启动时自动 ALTER 升级）
- 客户端网关（WebSocket `/api/v1/client-link`）：client_id + secret（sha256 存储）认证、心跳、在线状态、配置实时下发、命令转发
- 云端配置下发：单个 / 批量为每个客户端配置 AI API（加密存储，API Key 遮蔽展示）与数据策略（同步开关、保留期、远程截图/控制开关）
- 在线控制：RemoteBackend + RoutingBackend —— 设备动作与任务引擎对「客户端中继设备」透明转发，服务端获得完整控制能力
- 同步数据入库：服务端二次脱敏（纵深防御）→ AES-256-GCM 加密 → 指纹去重 → 保留期清理；Web UI 可查看解密视图（含审计）
- 远程 APK 安装：服务端签名 URL（HMAC + 有效期）下发，客户端下载后本地 adb install
- 安全：客户端密钥仅注册时返回一次，可由管理员重置；审计日志覆盖注册/下发/控制/查看
- Web UI 新增「客户端」页：列表 / 详情 / 云端配置编辑 / 批量下发 / 在线控制（截图、点击、输入、打开应用、shell）/ 同步数据查看

### 修复与工程
- 修复 CI 的 MySQL 任务此前实际仍跑 SQLite 的问题：测试夹具现按 `PHONEPILOT_DATABASE_URL` 直连真实 MySQL 8
- 新增 11 个后端测试（注册/配置/批量/WS 网关/远程控制/脱敏/加密/MySQL DDL 编译检查），共 75 个 pytest 全绿
- 新增客户端单测（脱敏规则与 UI 树解析，与服务端规则对齐）
- E2E 冒烟（真实 uvicorn + Node WS 客户端）：注册→上线→配置下发→远程控制→透明设备转发→脱敏加密入库→离线 全链路通过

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
