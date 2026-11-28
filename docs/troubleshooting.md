# 故障排查

## 设备相关

**刷新后没有设备 / 提示「宿主机未安装 adb」**
- 宿主机安装 platform-tools（Debian/Ubuntu：`apt install adb`；macOS：`brew install android-platform-tools`）；
- `adb devices` 手动确认有设备且状态为 `device`；`unauthorized` 状态需要在手机上点「允许 USB 调试」；
- Docker 部署：USB 需要直通（见 quickstart），或改用无线 ADB。

**设备显示 offline / 频繁掉线**
- 换数据线/USB 口；关闭手机端 USB 节能；
- TCP 连接的设备休眠后掉线 → 保持屏幕常亮或改用无线调试（Android 11+）。

**中文输入失败：提示需要 ADB Keyboard**
- 安装 ADBKeyboard 并设为默认输入法：
  `adb install ADBKeyboard.apk && adb shell ime set com.android.adbkeyboard/.AdbIME`

**提示 SCREEN_LOCKED**
- 先解锁手机（或使用 keyevent 唤醒 + 手动解锁）；锁屏密码场景请使用人工接管。

**uiautomator dump 失败**
- 某些界面（相机/视频/部分游戏）拿不到 UI 树属正常现象；可配置视觉模型让 Agent 看截图操作。

## LLM 相关

**LLM_ERROR / 连接测试失败**
- 检查 Base URL（OpenAI 兼容端点以 `/v1` 结尾；Ollama 为 `http://127.0.0.1:11434/v1`）；
- API Key 是否有效；本地部署模型是否已 pull；
- 日志会脱敏输出响应前 300 字符。

**LLM_PARSE_ERROR（连续解析失败）**
- 模型能力不足导致 JSON 输出不稳定，换更强的模型；或降低 `agent.max_steps` 减少长上下文漂移。

**任务一直 MAX_STEPS_EXCEEDED**
- UI 树为空 + 无视觉模型 → Agent 瞎猜；配置视觉模型或先手动走一遍把界面理清（App Cards 记录技巧）。

## 数据库相关

**MySQL 连接失败**
- `mysql+pymysql://user:pass@host:3306/db?charset=utf8mb4`；容器内用服务名（`mysql`）而非 127.0.0.1；
- 检查 MySQL 8 认证插件（默认 caching_sha2_password，pymysql 1.1+ 支持）。

**切换数据库后表不存在**
- 启动时自动建表；手动执行 `python -m phonepilot init-db`。

## 运行相关

**运行卡在 queued**
- 设备上有活跃 run（每设备一把锁），到「运行」页查看；或设备不在线；
- standalone 模式确认 worker 已启动（日志有 `worker 已启动`）。

**审批后任务未继续**
- 审批在等待超时内会自动继续；若已暂停，在运行详情点「恢复」（v1 会从头重跑）。

**截图 404**
- 工件按保留天数清理（默认 7 天）；dry-run 模式不产生截图。

## 恢复出厂般的重置

```bash
# 停止服务后删除数据目录（SQLite）或重建 MySQL 库
rm -rf data/phonepilot.db data/artifacts/
python -m phonepilot init-db
```
