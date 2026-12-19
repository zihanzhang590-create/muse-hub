# 架构说明

## 1. 总览

Muse Hub 是一个单进程 Python 应用，同时提供命令行和本地 HTTP 控制台。核心文件是 `muse_hub.py`，界面文件是 `dashboard.html`。

```text
CLI / 浏览器 / DSH
        │
        ▼
muse_hub.py
 ├─ 账号注册表 (accounts.json)
 ├─ 游标与状态 (state.json)
 ├─ 派单记录 (jobs.json)
 ├─ DSHClient ──► 本机 DeepSeek Harness API
 ├─ Muse 额度 ──► DPAPI 解出本机令牌 ──► hatch-api.meta.ai
 ├─ 共享库 ──► Git 本地状态 + 派单/启动注入
 └─ 视频工作台 ──► 本机 muse2api (127.0.0.1:18610) ──► 浏览器 CDP ──► muse.ai
```

所有网络监听均限定在 `127.0.0.1`。

## 2. 账号模型

每个别名对应 `accounts.json` 的一条记录：

```json
{
  "version": 1,
  "default": "video-a",
  "accounts": {
    "video-a": {
      "label": "视频号",
      "session_id": "session-xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
      "roles": ["video"],
      "status": "active",
      "cwd": "C:\path\to\workspace",
      "muse_uid": "1234567890"
    }
  }
}
```

- `alias` 只允许字母/数字/`_`/`-`，最长 32 字符。
- `roles` 是能力标签，自动选号时按角色过滤；`general` 可接任意角色。
- `status` 为 `active` / `paused`；暂停账号不参与 `auto` 与 `all` 路由。
- `state.json` 为每个别名保存独立游标 `cursor`、`last_checked`、`last_reply`。
- `jobs.json` 以 `alias:job` 为键记录派单状态，避免重复派单。
- 仅接入视频通道、尚未建立 DSH 会话的成员保存在 `video_accounts.json`，仍会合并进面板成员列表（`video_only: true`，显示为「未开通 DSH 对话」）。
- 面板采用群聊模型：群主（用户）发话/派单，管理员（DSH）维护成员与转达消息，成员（Muse）对应别名。邀请、移出、合并、开通对话分别由 `/api/group/invite`、`/api/group/remove`、`/api/group/merge`、`/api/group/enable_chat` 完成；合并时会删除多余的上游视频账号。

## 3. DSH 桥接

`DSHClient` 的调用流程：

1. 从 `DSH_LAUNCH_TOKEN`、`DSH_WEB_URL_FILE` 或 `~/.dsh/web-url.txt` 读取带 `token` 的 URL。
2. `GET {DSH_API_BASE}/?token=...` 换取会话 Cookie。
3. `POST {DSH_API_BASE}/api/<method>` 发送 DSH RPC（如 `session/create`、`session/state`、`events`、`session/rename`、`prompt`）。

关键点：

- `session/create` 只传 `cwd`，不覆盖既有会话。
- 新建会话后调用 `session/rename` 更名（失败不影响主流程）。
- 轮询事件时使用已保存的游标作为 `through`，避免重复读取旧消息并把游标错误地置为 `-1`。
- 账号卡片状态从 DSH 实时拉取（`idle` / `running` / 队列长度）。

### 派单与共享库注入

若共享库启用且 `inject_on_dispatch=true`，Hub 在派单正文前附加统一启动块：

```text
【共享库必读 · 所有 Muse 先读】
GitHub：<repo>（分支 <branch>）
顺序：BOOT.md → memory/MEMORY.md → 本次任务相关 skills/*/SKILL.md
...
```

`shared.json` 保存：
`enabled`、`repo`、`branch`、`boot_path`、`memory_path`、`local_path`、`inject_on_dispatch`、`inject_on_send`、`boot_on_new`。

本地路径用于读取 commit 短哈希与入口文件存在性，不向外部上传任何内容。

## 4. 周额度

- `muse_auth.ps1`：以 Windows DPAPI `LOCAL=user` 解密 `%LOCALAPPDATA%\Packages\Facebook.Muse_8xx8rvfyw5nnt\LocalState\auth\muse.auth.tokens\...` 中当前登录凭据。
- Hub 解析后按 Muse UID 缓存在 `credentials.json`，并调用额度接口。
- 面板只展示：周额度百分比、剩余比例、重置时间、套餐名、词元余额等脱敏字段。
- 同一客户端切换登录后再执行 `sync <alias>`；若 UID 已绑定到其他别名则拒绝覆盖，避免额度串号。

## 5. 视频工作台

```text
dashboard.html / CLI
   │ POST /api/video/generate 或 video-gen
   ▼
muse_hub.video_generate()
   │ 以 MUSE2API_KEY 调用 /v1/videos
   ▼
muse2api (FastAPI, 127.0.0.1:18610)
   │ 分配账号池中的浏览器会话
   ▼
无头 Edge/Chrome + CDP ──► muse.ai 网页端
   │ 生成结果 / 公开链接 / 自动批准分享弹窗
   ▼
Hub 轮询任务 → 下载并缓存 video_media/<name> → /video_media/<name>
```

### Cookie 导入

- `video_import` 支持：
  1. 自动读取本机 Muse 客户端（`muse_cookie.ps1` → 解密 Cookie → 组装 Cookie 头）
  2. Cookie-Editor JSON 数组
  3. JSON 对象或 `{cookies:[...]}`
  4. `name=value; name2=value2` Cookie 头
- 别名第一次出现时自动向视频上游创建账号映射；再次导入复用同一条目并更新 Cookie。
- 独立浏览器资料目录：`browser-profiles/<alias>`，避免同一浏览器切号造成旧 Cookie 被注销。

### 上游补丁

`patches/muse2api-auto-approve-share.patch` 做两件事：

1. 在生成附件轮询中检测并自动点击“允许上传文件并创建公开链接”授权卡片（中英文匹配）。
2. `extract_bytes()` 对公开 HTTP(S) 链接直接从 Python 侧下载，避免经 CDP 以 base64 回传大视频时卡住。

## 6. 文件与状态恢复

- 修改前备份 `accounts.json`、`state.json`、`jobs.json` 即可恢复路由与游标。
- `credentials.json` 含本机令牌，需要单独妥善保管，不要提交或分享。
- 删除账号只移除 Hub 登记，不删除 DSH 会话、Muse 对话或上游账号。
