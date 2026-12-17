# 本地 HTTP API 参考

服务地址：`http://127.0.0.1:8790`（`serve --port` 可改）。  
所有接口无登录鉴权，只监听本机回环地址。请勿暴露给局域网或公网。

请求与响应均为 JSON（除根页面与视频文件流）。

## 通用响应字段

大多数 POST 接口失败时返回：

```json
{ "ok": false, "error": "错误描述" }
```

成功时返回 `{ "ok": true, ... }`。

---

## GET 接口

### `GET /`

返回控制台 HTML。

### `GET /api/overview`

返回账号总览：

```json
{
  "ok": true,
  "default": "primary",
  "accounts": [
    {
      "alias": "primary",
      "label": "主账号",
      "session_id": "session-...",
      "roles": ["general", "video"],
      "status": "active",
      "live": { "running": false, "queue": [] },
      "quota": {
        "percent_used": 32,
        "remaining_percent": 68,
        "used_label": "已用 32%",
        "reset_text": "5 天后重置",
        "tier_name": "Free"
      }
    }
  ],
  "jobs": [],
  "shared": { "config": {}, "local": {} }
}
```

### `GET /api/shared`

返回共享库配置和本地 Git 状态：

```json
{
  "ok": true,
  "config": {
    "enabled": true,
    "repo": "https://github.com/your-org/your-muse-memory",
    "branch": "main",
    "local_path": "./shared-library"
  },
  "local": {
    "exists": true,
    "is_git": true,
    "commit": "abc1234",
    "branch": "main",
    "boot_exists": true,
    "memory_exists": true
  }
}
```

### `GET /api/video/overview`

返回视频账号与任务列表（会向上游刷新任务状态）。

```json
{
  "ok": true,
  "upstream": { "ok": true, "base": "http://127.0.0.1:18610", "version": "..." },
  "accounts": [
    {
      "alias": "primary",
      "label": "主账号",
      "upstream_id": "a1b2c3d4e5f6",
      "enabled": true,
      "note": "会话有效",
      "muse_uid": "1234567890"
    }
  ],
  "jobs": [
    {
      "id": "task_xxxxxxxxxxxx",
      "alias": "primary",
      "prompt": "...",
      "status": "completed",
      "progress": 100,
      "local_url": "/video_media/xxxxxxxx.mp4"
    }
  ]
}
```

### `GET /video_media/<filename>`

播放已缓存的视频文件，支持 `Range` 请求。文件名经过路径校验，禁止目录穿越。

---

## POST 接口

### `POST /api/poll`

请求：

```json
{ "aliases": ["primary"] }
```

省略 `aliases` 时轮询所有启用账号。响应包含 `results` 与最新 `overview`。

### `POST /api/send`

请求：

```json
{
  "account": "primary",
  "text": "帮我检查一下最新进展",
  "job": "optional-job",
  "role": "video",
  "boot": false
}
```

- `account` 可为别名、`auto` 或 `all`。
- `role` 仅在 `auto` 时生效。
- `boot` 省略时按 `shared.json` 的注入规则决定是否附加共享库启动块。

### `POST /api/new`

```json
{ "alias": "video-b", "label": "视频备号", "roles": ["video"], "cwd": "C:\path\to\workspace" }
```

返回新会话 `session_id`、标题与是否已发送启动确认。

### `POST /api/use`

```json
{ "alias": "video-b" }
```

### `POST /api/toggle`

```json
{ "alias": "video-b" }
```

在 `active` 与 `paused` 之间切换。

### `POST /api/quota`

```json
{ "alias": "primary" }
```

用缓存令牌刷新该别名额度；响应携带最新 `overview`。

### `POST /api/muse_sync`

```json
{ "alias": "primary" }
```

读取本机 Muse 客户端当前登录态并绑定到该别名（或空别名使用默认规则）。  
如果当前登录 UID 已绑定到其他别名，返回 400 并提示先切换客户端账号。

### `POST /api/muse_login`

无请求体。返回：

```json
{ "ok": true, "login_url": "https://muse.ai/", "app_launched": true, "browser_opened": false }
```

### `POST /api/video/import`

```json
{
  "alias": "video-a",
  "cookie": "[{\"name\":\"hatch_sess\",\"value\":\"...\"}]",
  "label": "视频号"
}
```

- 省略 `cookie`：自动读取本机 Muse 客户端 Cookie。
- `cookie` 可为 Cookie-Editor JSON、JSON 对象、`{cookies:[...]}` 或 Cookie 头字符串。
- 新别名会直接创建视频上游账号，不要求先有 DSH 会话。

### `POST /api/video/browser`

```json
{ "alias": "video-a" }
```

用 `browser-profiles/<alias>` 打开 Edge/Chrome 独立资料并访问 `https://muse.ai/`。别名必须已导入。

### `POST /api/video/generate`

```json
{
  "prompt": "A calm ocean wave rolling onto a sandy beach at sunrise, cinematic",
  "duration": 5,
  "size": "16:9",
  "model": "muse-video",
  "alias": "video-a",
  "images": [],
  "extra": ""
}
```

响应返回新任务与最新视频总览；任务会在后台继续轮询上游，完成后由 `/api/video/overview` 返回 `local_url`。

---

## PowerShell 调用示例

```powershell
$base = 'http://127.0.0.1:8790'

Invoke-RestMethod "$base/api/overview" | ConvertTo-Json -Depth 5

Invoke-RestMethod -Method Post -Uri "$base/api/video/generate" `
  -ContentType 'application/json' `
  -Body (@{
    prompt   = 'A calm ocean wave rolling onto a sandy beach at sunrise, cinematic'
    duration = 5
    size     = '16:9'
    alias    = 'video-a'
  } | ConvertTo-Json)
```
