# 快速开始

## 方式一：Docker Compose（推荐）

前置：Docker 20+；若要控制真机，宿主机需 Linux（USB 直通）。

```bash
git clone https://github.com/cshdotcom/PhonePilot.git
cd PhonePilot
docker compose up -d
```

- 默认 SQLite（数据在 `phonepilot-data` 卷），单容器同时运行 API + Worker + 调度器；
- 打开 http://127.0.0.1:8000 完成首次启动向导。

### MySQL 模式

```bash
docker compose -f docker-compose.mysql.yml up -d
```

自带 MySQL 8 服务，数据库连接串已配置好（`mysql+pymysql://phonepilot:phonepilot@mysql:3306/phonepilot`）。

### 连接真机（USB）

Docker 内已有 adb。USB 设备需要直通（Linux 宿主机）：

```yaml
# docker-compose.yml 中取消注释：
privileged: true
devices:
  - /dev/bus/usb:/dev/bus/usb
```

或在容器内使用宿主机 adb server（`ADB_SERVER_SOCKET` 方式），或干脆在宿主机跑裸机模式。

### 无线 ADB（推荐 NAS/VPS 场景）

手机与服务器同一内网（或 Tailscale）：

1. Android 11+：开发者选项 → 无线调试 → 用配对码配对：Web UI「设备 → 连接设备 → 无线配对」填入 IP/端口/配对码；
2. 低版本 Android：先 USB 执行 `adb tcpip 5555`，然后 Web UI 连接 `手机IP:5555`；
3. 不要将 5555 端口暴露公网，建议 Tailscale/WireGuard。

## 方式二：裸机 / venv

前置：Python 3.10+、Node 20+（构建前端）、adb（platform-tools）。

```bash
git clone https://github.com/cshdotcom/PhonePilot.git
cd PhonePilot
pip install -e ".[dev]"
cp .env.example .env       # 编辑 SECRET_KEY、LLM 配置
make build-web             # 构建前端 dist
python -m phonepilot standalone
```

进程模式拆分部署（可选）：

```bash
python -m phonepilot api        # 仅 API
python -m phonepilot worker    # 仅 Worker
python -m phonepilot scheduler # 仅调度器
python -m phonepilot init-db   # 只建表
python -m phonepilot createsuperuser --username admin --password 'your-password'
```

## 第一个任务

1. 登录 → 「设置 → LLM 配置」：
   - OpenAI 兼容：Base URL `https://api.openai.com/v1` + Key + 模型 `gpt-4o-mini`；
   - 本地 Ollama：Base URL `http://127.0.0.1:11434/v1`，模型如 `qwen2.5:7b`，Key 留空；
   - 视觉模型建议填一个支持图片的模型（如 `gpt-4o-mini`），Agent 会同时看截图与 UI 树。
   - 点「测试连接」确认可用。
2. 「设备 → 刷新设备」，确认手机 `online`。
3. 「任务 → 新建任务 → 自然语言」，输入：`打开设置，进入显示，开启深色模式`。
4. 「运行」选择设备 → 在「运行详情」查看每步思考、动作、截图与耗时。

## 定时任务

「调度 → 新建调度」：选择任务、cron（如 `0 8 * * *` 每天 8 点）、时区（默认 Asia/Shanghai）、错过/并发策略。也可用 API：

```bash
curl -X POST http://127.0.0.1:8000/api/v1/schedules \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"task_id": 1, "cron": "0 8 * * *", "timezone": "Asia/Shanghai"}'
```

## 中文输入

系统默认输入法无法通过 `input text` 输入中文，需要安装 [ADB Keyboard](https://github.com/senzhk/ADBKeyBoard)：

```bash
adb install ADBKeyboard.apk
adb shell ime set com.android.adbkeyboard/.AdbIME
```

之后 `type` 动作会自动通过广播输入中文。

## 备份与恢复

- SQLite：备份 `data/phonepilot.db` 与 `data/artifacts/`；
- MySQL：`mysqldump phonepilot > backup.sql`；
- 配置都在数据库中（`.env` 只放环境级配置），恢复库即恢复全部任务/调度/设置。
