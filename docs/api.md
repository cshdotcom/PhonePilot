# API 一览

交互式文档：启动后打开 `/docs`（OpenAPI 3 自动生成）。认证方式：

- `Authorization: Bearer <token>`（登录获得，或 `ppk_` 开头的 API Key）
- 登录后也会设置会话 Cookie（SSE 用）

统一错误格式：`{"error": {"code": "错误码", "message": "描述", "details": {}}}`

## 认证与初始化

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/setup/status` | 是否需要初始化（无需认证） |
| POST | `/api/v1/setup` | 创建管理员（仅首次） |
| POST | `/api/v1/auth/login` | 登录，返回 token |
| GET | `/api/v1/auth/me` | 当前用户 |
| GET | `/api/v1/health` | 健康检查（无需认证） |

## 设备

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/devices` | 设备列表 |
| POST | `/api/v1/devices/refresh` | adb devices 发现并刷新 |
| POST | `/api/v1/devices/connect` | `{serial}` USB 序列号或 `host:port` |
| POST | `/api/v1/devices/pair` | `{host, port, code}` Android 11+ 无线配对 |
| GET | `/api/v1/devices/{id}` | 设备详情 |
| PATCH | `/api/v1/devices/{id}` | 改名/分组/标签/备注 |
| POST | `/api/v1/devices/{id}/screenshot` | 截图（base64） |
| GET | `/api/v1/devices/{id}/ui-tree` | UI 树元素 |
| POST | `/api/v1/devices/{id}/install` | 上传并安装 APK（multipart file） |
| POST | `/api/v1/devices/{id}/shell` | 受限 shell（管理员+白名单） |
| POST | `/api/v1/devices/{id}/tap` / `/type` | 人工接管手动操作 |
| GET/POST/DELETE | `/api/v1/device-groups` | 分组管理 |

## 任务与运行

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET/POST | `/api/v1/tasks` | 列表 / 创建（nla/workflow/macro/batch，支持 YAML 字符串） |
| GET/PATCH/DELETE | `/api/v1/tasks/{id}` | 详情 / 更新（自动生成新版本）/ 删除 |
| POST | `/api/v1/tasks/{id}/duplicate` | 复制 |
| POST | `/api/v1/tasks/{id}/run` | 运行（支持 `Idempotency-Key` 头、`dry_run`） |
| GET | `/api/v1/runs` | 运行列表（status/task_id/device_id/limit/cursor） |
| GET | `/api/v1/runs/{id}` / `/steps` | 详情 / 步骤时间线 |
| GET | `/api/v1/runs/{id}/steps/{index}/screenshot` | 步骤截图 |
| GET | `/api/v1/runs/{id}/events` | SSE 实时事件流 |
| POST | `/api/v1/runs/{id}/cancel` / `pause` / `resume` / `retry` | 控制 |
| GET | `/api/v1/runs/{id}/artifacts` | 工件列表 |

## 调度 / 审批 / 管理

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET/POST/PATCH/DELETE | `/api/v1/schedules` | 调度 CRUD（cron/run_at/interval、misfire、并发策略） |
| POST | `/api/v1/schedules/{id}/trigger` / `enable` / `disable` | 立即执行 / 启停 |
| GET | `/api/v1/approvals` | 审批列表（`?status=pending`） |
| POST | `/api/v1/approvals/{id}/approve` / `reject` | 审批决定 `{reason}` |
| GET/POST/PATCH/DELETE | `/api/v1/users` | 用户管理（admin） |
| GET/POST/DELETE | `/api/v1/api-keys` | API Key（创建返回一次明文） |
| GET/POST/DELETE | `/api/v1/webhooks` + `/test` | Webhook 管理 |
| GET | `/api/v1/audit-logs` | 审计日志（action 过滤、游标分页） |
| GET | `/api/v1/stats/summary` | 仪表盘统计 |
| GET/PUT | `/api/v1/settings` | 运行时设置（含来源标记；敏感值脱敏显示） |
| POST | `/api/v1/settings/llm/test` | LLM 连接测试 |
| GET/POST | `/api/v1/app-cards` / `/prompts` | 应用卡片 / 提示词版本 |

## 常用错误码

`UNAUTHORIZED` `FORBIDDEN` `RATE_LIMITED` `DEVICE_OFFLINE` `UNAUTHORIZED_DEVICE` `ADB_MISSING`
`ELEMENT_NOT_FOUND` `ACTION_FAILED` `TIMEOUT` `SCREEN_LOCKED` `POLICY_BLOCKED` `APPROVAL_REJECTED`
`BUDGET_EXCEEDED` `MAX_STEPS_EXCEEDED` `LLM_PARSE_ERROR` `LLM_ERROR` `NO_DEVICE` `NO_PROMPT`
`INVALID_WORKFLOW` `INVALID_CRON` `ASSERT_FAILED` `EXTRACT_FAILED` `FILE_NOT_FOUND`

## 客户端管理（v1.1.0 新增）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/v1/clients/register` | 客户端绑定注册（用户登录态；返回一次性 secret） |
| GET | `/api/v1/clients` / `/{id}` / `/stats` | 客户端列表 / 详情 / 统计（在线状态、模式、设备数） |
| PATCH | `/api/v1/clients/{id}` | 名称 / 允许远程控制 / 允许配置下发 / 标签 |
| DELETE | `/api/v1/clients/{id}` | 删除客户端（admin；先踢线） |
| GET/PUT | `/api/v1/clients/{id}/config` | 云端配置（AI + 数据策略）；api_key 留空保留原值；在线则实时推送 |
| POST | `/api/v1/clients/config/batch` | 批量对多个客户端下发同一份配置 |
| POST | `/api/v1/clients/{id}/commands` | 在线控制命令转发（tap/swipe/type/install/shell/observe/...） |
| POST | `/api/v1/clients/{id}/kick` / `rotate-secret` | 踢线 / 重置绑定密钥（admin） |
| GET | `/api/v1/clients/{id}/devices` | 客户端中继设备列表 |
| GET | `/api/v1/clients/{id}/sync-data` | 同步数据解密视图（入库前已脱敏；带审计） |
| POST | `/api/v1/clients/{id}/upload-apk` | 上传 APK（配合 commands.install 使用） |
| GET | `/api/v1/clients/files/{id}?token=` | 签名临时 APK 下载（HMAC + 有效期） |
| WS | `/api/v1/client-link?client_id=&secret=` | 客户端网关（hello/status/sync/cmd.result ↔ welcome/config.push/cmd/ping） |

新增错误码：`CLIENT_OFFLINE` `CLIENT_TIMEOUT` `CLIENT_NOT_FOUND` `CONFIG_PUSH_DISABLED` `REMOTE_CONTROL_DISABLED` `UNKNOWN_ACTION`
