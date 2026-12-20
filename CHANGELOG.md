# Changelog

本项目的所有重要变更都会记录在此文件。

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)。

## [Unreleased]

### Changed

- **致谢与许可补充**：`patches/` 增加上游 MIT 许可副本 `LICENSE.muse2api`，README 说明补丁引用上游上下文片段及「与上游项目、muse.ai 无隶属关系」。

## [1.1.0] - 2026-12-19

### Added

- **群聊式控制台**：群主（你）定方向、管理员（DSH）维护成员与转达消息，每位 Muse 账号是一张成员卡（会话、状态、周额度、视频通道、最近回复）。
- **邀请 Muse 入群**：一次完成备注名、别名（留空自动分配）、入群方式（本机客户端 / Cookie-Editor JSON / 专属浏览器）、角色与「同时开通 DSH 对话」。
- **成员维护**：设为默认、暂停/启用、移出群聊（清理上游视频账号，保留 DSH 聊天记录）、给纯视频成员开通 DSH 对话、更新登录。
- **重复成员检测与合并**：按额度特征（套餐、重置日、已用百分比、额外额度）标记「疑似重复」，并提供「合并重复（保留 X）」。
- **新接口**：`/api/group/invite`、`/api/group/remove`、`/api/group/merge`、`/api/group/enable_chat`、`/api/video/delete`、`/api/video/quota`。
- **视频任务卡片**：提示词折叠/展开、复制提示词、填入提示词框（带回时长、画幅与账号）、下载、删除任务（同步清理上游任务记录、上游媒体与本地缓存）；超长错误信息可展开。
- **视频成员直接查额度**：上游浏览器打开 muse.ai 设置面板读取周额度，不依赖本机 Muse 客户端登录态；兼容中文界面的「免费版」「周限额重置时间」「额外额度」「从不过期」。
- **生成诊断**：任务记录 `requested_account`、`upstream_account`、`account_mismatch`，所选别名会随请求传给上游并锁定账号。

### Changed

- 面板把原来的「接入 Muse 账号」「新建桥接会话」合并为「邀请 Muse 入群」；视频工作台精简为表单 + 任务列表；发消息区支持 `auto`、`all` 或指定成员。
- 视频上游标签统一为「别名 · 备注名」；导入的 Cookie 完整对象（含 `domain`、`path`、`secure`、`httpOnly`、`sameSite` 及所有域）以 `cookies_full` 一并传给上游。
- 文档与 API 参考同步更新。

### Fixed

- 视频任务按所选成员锁定上游账号，不再由账号池自行挑选；记录实际账号并标记不一致。
- 成员列表中同一个 Muse 账号重复显示的问题。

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
