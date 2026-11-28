# 数据模型

16+ 张表，SQLite 与 MySQL 8 双兼容（String 均显式长度、时间统一无时区 UTC、JSON 列表/对象存储）。

## 表清单

| 表 | 说明 | 关键字段 |
| --- | --- | --- |
| users | 用户 | username / password_hash / role(admin·operator·viewer) / is_active |
| api_keys | API 密钥 | user_id / key_hash / key_prefix / scopes / expires_at / revoked |
| devices | 设备 | serial(唯一) / model / android_version / connection_type(usb·tcp·pairing) / status / group_id / tags / capabilities |
| device_groups | 设备分组 | name / description |
| tasks | 任务 | name / type(nla·workflow·macro·batch) / definition(JSON) / default_timeout / default_max_steps / priority / enabled |
| task_versions | 任务版本 | task_id / version / definition |
| runs | 运行 | task_id / device_id / status / trigger_type(manual·api·schedule·child) / input / error_code / summary / tokens / cost / parent_run_id / idempotency_key |
| run_steps | 运行步骤 | run_id / index / observation / thought / action / action_args / action_result / status / screenshot_path / latency_ms / model / tokens |
| artifacts | 工件 | run_id / type(screenshot·ui_tree·file) / path / size / expires_at |
| schedules | 调度 | task_id / cron / run_at / kind(cron·interval·one_time) / timezone / next_run_at / last_run_at / misfire_policy / concurrency_policy |
| approvals | 审批 | run_id / risk_type / payload / status(pending·approved·rejected) / decided_by / decided_at |
| app_cards | 应用卡片 | package_name(唯一) / app_name / notes / selectors / tips |
| prompts | 提示词 | name + version(唯一) / template / model_hint |
| webhooks | 出站 Webhook | url / secret / events / enabled / last_status |
| audit_logs | 审计日志 | user_id / username / action / target_type / target_id / detail / ip |
| settings | 运行时设置 KV | key(主键) / value({"v": …})，敏感值加密 |
| idempotency_keys | 幂等键 | key(主键) / run_id |
| plugins | 插件预留 | name / version / enabled / config |

## 关系

```text
device_groups 1──N devices
users 1──N tasks / runs / api_keys / approvals / schedules
tasks 1──N runs 1──N run_steps
runs 1──N artifacts / approvals
runs 自关联：parent_run_id（batch 父子）
schedules N──1 tasks
```

## 运行状态机

```text
queued → running → waiting_approval → (approved) → running → succeeded
                       │ (rejected) → failed
                       │ (超时) → paused → (恢复→queued)
running → paused（人工接管）→ queued（恢复重跑）
running → failed / timeout / cancelled
batch: queued → running → waiting_children → succeeded / failed
```

## 设置键（settings 表）

- `llm.*`：provider / base_url / api_key_enc（Fernet 加密） / model / vision_model / max_tokens / timeout_seconds / costs
- `agent.*`：max_steps / step_timeout / budget_tokens / use_vision / approval_timeout
- `policy.*`：allowed_actions / shell_whitelist / allow_any_shell / url_whitelist / sensitive_keywords / risk_overrides
- `retention.*`：artifact_days / run_days
- `secret.*`：工作流可用 `{{secrets.X}}` 引用的敏感值
