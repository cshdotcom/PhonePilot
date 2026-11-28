# 客户端指南（Windows / macOS / Linux）

PhonePilot 桌面客户端把「完整的本地自动化能力」装进你的电脑：即使不连接任何服务端，
也能发现 adb 设备、截图、手动接管、运行宏任务与自然语言任务；
连接自部署服务端后，服务端可对客户端**下发配置**并**在线控制**其设备，
客户端的数据则以**脱敏 + 加密**的形式同步到服务端。

## 安装

从 [GitHub Releases](https://github.com/cshdotcom/PhonePilot/releases) 下载对应平台安装包：

| 平台 | 文件 | 说明 |
| --- | --- | --- |
| Windows x64 | `PhonePilot-Client-Setup-<版本>-x64.exe` | NSIS 安装器 |
| Windows x64 | `PhonePilot-Client-Portable-<版本>-x64.exe` | 免安装便携版 |
| macOS x64 / arm64 | `PhonePilot-Client-<版本>-mac-<arch>.dmg` | Intel / Apple Silicon |
| macOS（备用） | `PhonePilot-Client-<版本>-mac-<arch>.zip` | 未签名 dmg 被网关拦截时使用 |
| Linux x64 | `PhonePilot-Client-<版本>-linux-x64.AppImage` | 直接运行 |
| Linux x64 | `PhonePilot-Client-<版本>-linux-x64.deb` | Debian / Ubuntu |

> 未签名提示：macOS 首次打开请右键 → 打开；Windows SmartScreen 选择「仍要运行」。

### 前置条件

- 安装 [Android platform-tools](https://developer.android.com/tools/releases/platform-tools)（`adb`），
  并在「设置 → 本地设备与安全」填写 adb 路径（如 `C:\platform-tools\adb.exe`）
- 手机开启 USB 调试（无线调试：`adb connect ip:port`）
- 自然语言任务需要 OpenAI 兼容的 AI API（本地配置或云端下发均可）

## 快速开始

1. **设备**：连接手机 → 「设备」页刷新 → 截图 / 手动接管
2. **任务**：新建宏任务（步骤序列）或直接用自然语言任务（AI 驱动）
3. **服务端（可选）**：「设置 → 服务端」填写自部署服务端地址 → 点击「配置服务端地址并登录」→
   在弹出的登录界面输入账号密码 → 登录成功后**自动获得客户端 ID** 并绑定服务端

## 三种配置模式

| 模式 | 配置来源 | 数据同步 | 远程控制 | 本地数据可见性 |
| --- | --- | --- | --- | --- |
| **本地配置** `local` | 本机 | 不同步（服务端显示离线） | 关闭 | 可见 |
| **服务端同步** `sync` | 本机 | 任务/运行/设备脱敏后同步（服务端加密存储） | 允许 | 可见 |
| **云端托管** `cloud` | 服务端下发 | 同步（脱敏 + 加密） | 允许 | **默认不可显示**（可临时显示并记录事件） |

- 服务端在 Web UI「客户端」页可对**单个或批量**客户端下发配置（AI API + 数据策略）
- 云端托管的 AI API Key 在服务端加密存储，界面上只显示遮蔽值；客户端本地也加密保存
- 客户端可在「设置 → 本地设备与安全」关闭「允许远程控制」「允许配置下发」（客户端自主权）

## 数据脱敏与加密

同步到服务端的任何数据都先在客户端脱敏（与服务端 `phonepilot/privacy.py` 同一套规则）：

- 手机号 `138****5678`、邮箱 `s***@example.com`、IMEI `123456*******45`
- IPv4 `192.168.1.***`、MAC `aa:bb:**:**:**:**`、序列号/Android ID/密钥类字段整体遮蔽

服务端入库前会**再脱敏一次**（纵深防御），并以 **AES-256-GCM** 加密存储
（主密钥在 `{data_dir}/keys/master.key`，可用 `PHONEPILOT_MASTER_KEY` 指定）。
设备序列号属于控制面标识（用于命令路由），保留在 `devices` 表中用于路由；
同步数据面中的序列号同样会被遮蔽。

## 协议（服务端 ↔ 客户端）

WebSocket 端点：`GET /api/v1/client-link?client_id=<id>&secret=<ppc_...>`

| 方向 | 消息 | 说明 |
| --- | --- | --- |
| C → S | `hello` | 连接后第一条：模式、设备列表、已应用配置版本 |
| C → S | `status` | 状态/设备变化上报（周期 20s） |
| C → S | `cmd.result` | 命令结果 `{id, ok, data, error}` |
| C → S | `sync` | 同步数据 `{kind: run/task/device/event, payload}`（已脱敏） |
| C → S | `pong` | 心跳应答 |
| S → C | `welcome` | 连接确认（client_id、服务端版本） |
| S → C | `config.push` | 云端配置下发 `{revision, config}` |
| S → C | `cmd` | 控制命令 `{id, action, args}`（tap/swipe/type/install/shell/...） |
| S → C | `ping` | 心跳 |
| S → C | `kick` | 服务端断开 |

REST：`POST /api/v1/clients/register`（用户登录态）返回一次性 `secret`（仅显示一次，管理员可重置）。

## 从源码构建

```bash
cd client
npm ci
npm run build        # typecheck + main(esbuild) + preload + renderer(vite)
npm test             # 脱敏规则 / UI 树解析单测
npx electron-builder --win nsis portable --x64          # Windows
npx electron-builder --mac dmg zip --x64 --arm64        # macOS
npx electron-builder --linux AppImage deb --x64         # Linux
```

Release 流水线（`.github/workflows/release.yml`）在打 tag 时自动在三大平台矩阵编译并发布。

## 已知限制

- 图形化远程安装 APK 走服务端「在线控制」或客户端 shell 白名单（`pm install` 前缀）
- macOS 未做代码签名（开源项目无 Apple 开发者账号），首次打开需手动放行
- 远程截图属于控制面能力，默认允许；云端策略或客户端开关均可一键关闭
