# PhonePilot

> 自部署 Android 自动化平台：自然语言驱动 ADB，支持定时任务、工作流、多设备、Web UI 与 REST API。

**一句话**：把一台常开的电脑、NAS 或 VPS 变成 Android 自动化服务器；你用自然语言描述任务，AI 通过 ADB 在真实手机上执行；支持 cron 定时、YAML 工作流、多设备并行、人工审批与接管。

- License：MIT，无付费墙、无强制遥测、无云锁定
- 部署：`docker compose up -d` 一键启动（默认 SQLite，可选 MySQL）
- 默认只监听 `127.0.0.1`，公网访问请走内网/HTTPS 反代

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

## 功能总览

| 模块 | 能力 |
| --- | --- |
| 设备管理 | USB / TCP(`adb connect`) / Android 11+ 无线配对；列表/状态/截图/UI 树；每设备一把锁；APK 安装；受限 shell |
| 自然语言 Agent | 观察→计划→执行→验证循环；严格 JSON 决策校验；最大步数/超时/预算；卡死检测与恢复提示；人工接管 |
| 动作集 | launch / tap / longpress / swipe / scroll / type / keyevent / open_url / wait / screenshot / assert / extract / install / clear_data / grant_permission / shell(白名单) 等近 30 个 |
| 任务 | nla（自然语言）/ workflow（YAML）/ macro / batch（多设备分发）；版本化；复制；幂等键 |
| 工作流 | YAML/JSON 步骤：基础动作 + ai_act + if/loop + http_request + notify + human_approval；变量 `{{device.*}} {{steps.*}} {{env.*}} {{secrets.*}}`；错误策略 retry/continue/abort |
| 调度 | cron / 一次性 / 固定间隔；时区（默认 Asia/Shanghai）；misfire（skip/fire_once/fire_all）；并发策略（skip/queue/replace/allow）；手动触发 |
| 审批 | 高风险动作（安装/卸载/清数据/shell/敏感词输入）必须人工批准/拒绝；超时自动暂停 |
| Web UI | 首次启动向导、仪表盘、设备（实时截图+手动接管）、任务、运行详情（步骤时间线+截图）、调度、审批、应用卡片、审计、设置 |
| API | REST + OpenAPI(`/docs`) + SSE 事件 + Webhook 出站（HMAC 签名）；Bearer/Cookie 双认证；API Key；幂等键；限流 |
| LLM | OpenAI 兼容（OpenAI/Ollama/DeepSeek/Qwen 等）/ Anthropic / Mock；视觉模型路由；token 与成本统计；预算上限 |
| 安全 | 动作白名单、shell/URL 白名单、敏感词升级审批、提示注入防护、密钥加密存储、审计日志、RBAC（admin/operator/viewer） |
| 可观测 | 结构化运行记录、步骤截图、运行事件流、指标统计接口、成本统计 |

## 快速开始

### Docker（推荐）

```bash
git clone https://github.com/cshdotcom/PhonePilot.git
cd PhonePilot
docker compose up -d          # SQLite 模式
# 或 MySQL 模式：
# docker compose -f docker-compose.mysql.yml up -d
```

打开 http://127.0.0.1:8000 → 首次启动向导创建管理员 → 设置页配置 LLM → 连接设备。

### 裸机 / venv

```bash
make install              # pip install -e ".[dev]"
make build-web            # 构建前端（可选，不构建也有 API 和 /docs）
cp .env.example .env      # 修改 SECRET_KEY 与 LLM 配置
python -m phonepilot standalone   # 单进程 = API + Worker + 调度器
```

### 连接手机

1. 手机开启「开发者选项 → USB 调试」，插线后在「设备」页点「刷新设备」；
2. 无线：Android 11+ 用「无线配对」；老版本 `adb tcpip 5555` 后用 IP:端口连接；
3. 中文输入需装 [ADB Keyboard](https://github.com/senzhk/ADBKeyBoard) 并设为默认输入法；
4. NAS/VPS 上建议用 Tailscale 组网，不要把 5555 端口暴露公网。

### 第一个任务

1. 「设置 → LLM 配置」填入 OpenAI 兼容端点与 Key（或 Ollama 本地模型），点「测试连接」；
2. 「任务 → 新建任务」选「自然语言」，输入如：`打开设置，进入显示，开启深色模式`；
3. 点「运行」选设备 → 跳转运行详情，看 AI 每一步的思考、动作与截图。

## 使用示例（curl）

```bash
# 登录取 token
curl -s -X POST http://127.0.0.1:8000/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"your-password"}'

# 创建自然语言任务
curl -s -X POST http://127.0.0.1:8000/api/v1/tasks \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"name":"截图","type":"nla","definition":{"prompt":"对当前屏幕截图并保存"}}'

# 运行（幂等键防重复触发）
curl -s -X POST http://127.0.0.1:8000/api/v1/tasks/1/run \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: demo-1' -d '{"device_id":1}'

# 查询结果与步骤
curl -s http://127.0.0.1:8000/api/v1/runs/1 -H "Authorization: Bearer $TOKEN"
curl -s http://127.0.0.1:8000/api/v1/runs/1/steps -H "Authorization: Bearer $TOKEN"
```

完整接口文档见运行后的 `/docs`（OpenAPI 交互式）或 [docs/api.md](docs/api.md)。

## 目录结构

```text
phonepilot/
  config.py            # 环境变量配置（env > DB 设置 > 默认）
  db.py                # 引擎/建表/种子（SQLite & MySQL）
  models.py            # 16+ 张表（users/devices/tasks/runs/run_steps/schedules/...）
  core.py              # 错误码/事件总线/审计/工具
  security.py          # 密码哈希/会话令牌/API Key/Fernet 加密
  settings_service.py  # 运行时设置合并
  device/              # DeviceBackend 抽象 + ADB 实现 + Mock + 设备管理器
  llm/                 # LLM 网关（openai 兼容/anthropic/mock）+ 严格 JSON 解析
  agent/               # 动作集 / 策略引擎 / Agent 主循环
  workflow/            # 工作流引擎 + 变量
  runner/              # DB 队列 worker（认领/锁/批量）
  scheduler/           # cron/一次性/间隔 + misfire/并发策略
  api/                 # REST 路由（auth/devices/tasks/runs/schedules/...）
frontend/              # React 18 + TS + Vite 前端
tests/                 # pytest 测试（64 个，mock 设备/LLM）
docs/                  # 文档
examples/              # 任务/工作流/调度示例
```

## 测试与 CI

```bash
make test     # 64 个测试：动作校验/策略/调度/工作流/Agent golden/API/RBAC/幂等/审批
make lint     # ruff
```

GitHub Actions（`.github/workflows/ci.yml`）在每次推送时执行：ruff、SQLite 测试、**MySQL 8 服务真实测试**、前端 TypeScript 构建、Docker 镜像构建与容器健康检查；打 tag（`v*`）触发 `release.yml` 构建并发布 sdist/wheel/前端产物到 GitHub Release。

## 安全须知

- ADB 是高权限接口，请只在内网使用；默认只绑定 `127.0.0.1`；
- `shell`/`open_url` 均有白名单，默认拒绝任意命令；高风险动作强制人工审批；
- 登录、验证码、支付类操作请使用「人工接管」；
- 屏幕文字对模型永远是不可信数据（`<screen>` 包裹），系统提示词优先级最高；
- 请遵守目标 App 的服务条款与当地法律，本项目不提供绕过风控/批量养号等能力。

## 文档

- [快速开始 quickstart](docs/quickstart.md)
- [架构设计 architecture](docs/architecture.md)
- [数据模型 data-model](docs/data-model.md)
- [API 一览 api](docs/api.md)
- [安全 security](docs/security.md)
- [故障排查 troubleshooting](docs/troubleshooting.md)
- [默认假设 assumptions](docs/assumptions.md)

## 路线图

- P1：Webhook 触发、任务依赖链、n8n/飞书通知集成、MCP Server、导出回放
- P2：可视化工作流编辑器、OCR 兜底、自动生成应用卡片、K8s/Helm、iOS/HarmonyOS 适配（`DeviceBackend` 已预留）

## License

MIT © 2026 cshdotcom
