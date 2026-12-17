# 排障指南

## DSH 相关

### 找不到 DSH launch token

现象：`HubError: 找不到 DSH launch token；请设置 DSH_WEB_URL_FILE 指向 web-url.txt`

排查：

1. 确认 DSH Desktop 正在运行。
2. 找到它的 `web-url.txt`（包含 `?token=...` 的链接），在 `.env` 中设置路径：

   ```dotenv
   DSH_WEB_URL_FILE=C:\path\to\web-url.txt
   ```

3. 或复制到默认位置：`%USERPROFILE%\.dsh\web-url.txt`。
4. 确认 `DSH_API_BASE` 与实际本地 API 端口一致（默认 `http://127.0.0.1:3080`）。

### token 交换失败（HTTP 302/303/401）

- DSH 重启后旧 token 可能失效，重新读取 `web-url.txt`。
- 若 `.env` 里同时设置了旧的 `DSH_LAUNCH_TOKEN`，它会优先于文件路径；清空它再试。

### `session/create` 失败或返回无 `sessionId`

- 确认 DSH 版本支持该 RPC 方法。
- 检查传入的 `cwd` 目录是否存在、当前用户是否有写权限；暂时改用默认 `cwd` 测试。
- 可先在 `bind` 流程中直接绑定 DSH 里已有会话，绕开 `new`。

## 多账号与路由

### 发送/派单串到其他会话

- 检查 `accounts.json` 中每个别名的 `session_id` 是否唯一。
- 用 `python muse_hub.py status` 核对每张卡片对应的会话。
- 重新绑定：`python muse_hub.py bind <alias> <correct-session-id> --cursor <当前游标>`。

### `poll` 没有新回复

- 确认 Muse 连接器实际消费了派单并产生了新 assistant 消息。
- 游标只前进不后退；如果刚换过会话，需要 `bind --cursor 0` 重置或填该新会话当前游标。

## Muse 周额度

### `sync` 报找不到登录或账号不匹配

- 本机 Microsoft Store Muse 客户端未登录，或登录缓存路径与打包家族名不一致。
- 确认 Windows 用户就是运行 Hub 的用户（DPAPI `LOCAL=user` 绑定用户）。
- 一个客户端同时只登录一个账号；先在客户端切换到目标账号，再 `sync <alias>`。
- 如果当前登录 UID 已绑定到其他别名，Hub 会拒绝误绑；要迁移绑定请先确认是否真的需要重新绑定，避免额度卡片串号。

### 额度显示 0 或字段缺失

- 额度接口字段可能随 Muse 更新而变化；查看 `python muse_hub.py quota <alias> --json` 的原始字段。
- 令牌可能已过期：重新在客户端登录并 `sync`。

## 视频工作台

### 上游 health 正常但生成卡住/超时

按顺序排查：

1. **Cookie 是否有效**：在面板视频账号列表刷新/查看状态；401 表示 Cookie 失效。重新登录对应专用浏览器/客户端并重新导入。
2. **是否停在分享授权卡片**：应用 `patches/muse2api-auto-approve-share.patch`。没有该补丁时，生成完成后可能停在“允许上传并创建公开链接”的弹窗，直到超时。
3. **超时是否够长**：`.env` 中设置 `MUSE2API_VIDEO_TIMEOUT=1800`（10–15 秒视频建议 30 分钟以上，慢 VM 可更高），然后重启上游。未生效时用 `/admin/status` 或 `/healthz` 验证配置。
4. **是否登录页渲染慢**：`MUSE2API_LOGIN_WAIT=120` 或更高；查看上游日志中是否出现“页面加载超时（未出现聊天输入框）”。
5. **浏览器/账号池并发**：`MUSE2API_MAX_CONCURRENCY=2`，多个任务会排队；检查是否有同一账号正忙。
6. **任务状态与日志**：查看 Hub 的 `video_jobs.json` 与上游 `muse2api.log`。

### Cookie 导入后一会儿就 401

- 不要在同一浏览器里登录多个账号后切换/退出；退出会注销之前的 `hatch_sess` 会话。
- 每个别名点击「打开专用浏览器」使用独立资料目录，并在该窗口始终只登录这一个账号。
- 草稿型隐私模式、清除站点数据、退出登录都会使 Cookie 失效。

### 自动读取本机 Muse Cookie 失败

- `muse_cookie.ps1` 只适用于 Windows 上 Microsoft Store 安装的 Muse 客户端，并且要求客户端已登录。
- 检查脚本能否运行：`powershell -ExecutionPolicy Bypass -File muse_cookie.ps1` 应输出 JSON；若无输出，检查客户端数据目录是否存在。
- 跨平台或版本差异场景请使用 Cookie-Editor 手动导入。

### 视频生成成功但页面播放失败

- 确认 Hub 对 `video_media/` 有读写权限。
- 直接访问 `http://127.0.0.1:8790/video_media/<文件名>` 测试；支持 Range，可拖动播放。
- 某些浏览器插件会拦截本地媒体，尝试无痕窗口或换浏览器。

### 提示“上游 muse2api 未配置 MUSE2API_KEY”

- 在 Hub `.env` 或系统环境变量设置 `MUSE2API_KEY`，或在 `vendor/museAPI-video/upstream/muse2api/.env` 写入与上游启动时一致的 Key。
- 保存后重启 Hub 与上游。

## 共享库

### 面板显示共享库不存在/入口文件缺失

- `shared.json` 的 `local_path` 应为存在且已 `git clone` 的仓库目录；`repo` 应为有效 URL。
- 入口默认是 `BOOT.md` 与 `memory/MEMORY.md`；可在 `shared.json` 或用 `python muse_hub.py shared --boot-path/--memory-path` 修改。
- 如果只想用远程链接而不克隆本地，仍建议保留本地目录，否则 Git 状态显示为空。

### 不想自动注入

```powershell
python muse_hub.py shared --no-enabled
# 或只关闭某类注入
python muse_hub.py shared --no-inject-dispatch --no-boot-new
```

单次临时控制：`send ... --no-boot`、`dispatch ... --no-boot`。
