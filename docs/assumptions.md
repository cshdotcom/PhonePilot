# 默认假设

按项目要求，以下为信息不足时采用的默认假设（均可通过环境变量或 Web UI 设置覆盖）：

1. 部署目标为 Linux x86_64 / ARM64；Windows 走 Docker Desktop/WSL2，macOS 走 Docker；
2. 单管理员起步，RBAC（admin/operator/viewer）默认存在，初始用户为 admin；
3. UI 默认中文（v1 暂未提供英文切换，i18n 在路线图）；
4. 目标设备 Android 7+，开启 USB 调试或无线调试；
5. LLM 走 OpenAI 兼容接口（也支持 Anthropic / Mock），模型名不硬编码，全部可配置；
6. 默认 SQLite（`./data/phonepilot.db`），MySQL 8 通过 `PHONEPILOT_DATABASE_URL` 或 compose 启用；
7. 时区默认 Asia/Shanghai；cron 调度支持任意 IANA 时区；
8. 默认监听 `127.0.0.1:8000`（Docker 内 0.0.0.0，端口映射仅绑定回环地址）；
9. 不依赖 LangChain/LlamaIndex，Agent 循环自研，避免锁定；
10. 队列使用数据库表（无 Redis 依赖）；拆分进程部署通过轮询协同；
11. 调度实现为自研 croniter + asyncio 循环（满足 next_run_at 持久化 / misfire / 并发策略需求），未引入 APScheduler；
12. schema 演进 v1 使用 create_all，Alembic 迁移在 P1；
13. 中文输入依赖 ADB Keyboard（第三方开源输入法）；
14. CI 中设备控制使用 MockBackend（GitHub 托管 runner 无 KVM/USB），真机验证请参考 docs/quickstart.md 在本地执行；
15. 录屏/OCR/MCP Server/SDK/可视化编排属于 P1/P2 范围，未包含在 v1.0.0；
16. 风险分级内置规则可完全通过 `policy.risk_overrides` 覆盖；
17. 工件（截图/UI 树）默认保留 7 天，可配置；
18. 审计日志满足 append-only 语义（无 UPDATE 路径），完整性哈希链在 P1。
