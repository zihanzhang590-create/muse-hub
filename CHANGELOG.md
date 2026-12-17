# Changelog

本项目的所有重要变更都会记录在此文件。

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)。

## [1.0.0] - 2026-12-17

首个公开版本。

### Added

- **多账号控制中心**：别名 ↔ DSH 桥接会话 ↔ Muse 账号 ↔ 独立浏览器资料的一一映射。
- **消息路由与派单**：`send`、`dispatch`、`poll`、`auto` 选号与多账号广播，每个账号维护独立已读游标。
- **本地 Web 控制台**：账号状态、队列、最近回复、周额度、派单记录、共享库状态，仅监听 `127.0.0.1`。
- **Muse 周额度**：通过 Windows DPAPI 读取本机 Muse 登录态并展示周额度、重置时间与套餐信息。
- **共享记忆与技能库**：支持配置 GitHub 知识库，在启动会话、派单和发消息时统一注入 `BOOT.md` → `memory/MEMORY.md` → `skills/` 阅读入口。
- **视频工作台**：接入可选的自托管 `muse2api` 上游，支持提示词、时长、画幅、参考图、Cookie 导入和成片缓存回放。
- **双入口**：完整能力同时提供 CLI 与本地 HTTP API，并提供架构、API、安全与排障文档。
- **隐私检查脚本**：`scripts/check_privacy.py` 在提交前扫描敏感文件、令牌和个人 Windows 路径。
- **持续集成**：GitHub Actions 自动执行语法检查、CLI 冒烟测试和隐私检查。

### Security

- 运行时凭据、Cookie、账号状态、视频缓存与浏览器资料全部通过 `.gitignore` 排除。
- 仓库不保存 Muse 密码、DSH launch token 或任何个人访问令牌。
- 本地服务默认只绑定回环地址，不暴露到局域网或公网。

### Documentation

- 新增中文主文档与英文概览。
- 新增控制台界面预览（演示数据）。
- 新增 [API 参考](docs/API.md)、[架构说明](docs/ARCHITECTURE.md)、[安全设计](docs/SECURITY.md) 和 [排障指南](docs/TROUBLESHOOTING.md)。

[1.0.0]: https://github.com/zihanzhang590-create/muse-hub/releases/tag/v1.0.0
