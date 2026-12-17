# 隐私与安全说明

## 数据边界

Muse Hub 的定位是**本机单用户工具**。它不提供多用户鉴权，也不适合部署到公网。

| 数据 | 存放位置 | 是否进 Git | 是否返回浏览器 |
| --- | --- | --- | --- |
| 账号别名、DSH 会话 ID、角色 | `accounts.json` | 否（.gitignore） | 是（面板展示） |
| 已读游标、最近回复 | `state.json` | 否 | 是（面板展示） |
| 派单记录 | `jobs.json` | 否 | 是 |
| 本机 Muse 令牌缓存（按 UID） | `credentials.json` | 否 | 否，仅返回额度展示字段 |
| 视频账号映射 | `video_accounts.json` | 否 | 部分脱敏展示 |
| 视频任务与缓存 | `video_jobs.json`、`video_media/` | 否 | 任务摘要与本地播放地址 |
| 视频 Cookie | 上游 `data/` 目录 | 否 | 否 |
| 独立浏览器资料 | `browser-profiles/<alias>/` | 否 | 否 |
| 本地配置/API Key | `.env`、上游 `.env` | 否 | 否 |
| 共享库配置 | `shared.json` | 否 | 显示 repo/branch/路径（本机面板） |

## 凭据处理原则

1. **不保存 Muse 密码**：登录完全在你自己的 Muse 客户端/浏览器中完成。
2. **不保存 DSH launch token 到仓库**：只从 `DSH_WEB_URL_FILE` / `DSH_LAUNCH_TOKEN` / `~/.dsh/web-url.txt` 读取。`.env` 默认被忽略。
3. **DPAPI 本机解密**：`muse_auth.ps1` 与 `muse_cookie.ps1` 依赖 Windows DPAPI（`LOCAL=user`），缓存内容只有当前 Windows 用户能解密。跨机器复制 `credentials.json` 不能直接复用，应在本机重新 `sync`。
4. **视频 Cookie 不经过前端返回**：`/api/video/import` 只返回导入摘要（账号 ID、Cookie 数量、状态），不返回 Cookie 内容。
5. **不可信上游输出**：生成结果来自第三方网页端；视频文件在本地缓存并提供播放，不要将未知来源文件转成可执行内容运行。

## 本地网络暴露面

- Hub：`127.0.0.1:8790`
- 视频上游：`127.0.0.1:18610`
- 上游 CDP：`127.0.0.1:19210`
- DSH 本地 API：默认 `127.0.0.1:3080`

不要把这些端口通过路由器端口映射、ngrok/内网穿透或反向代理暴露到公网。若必须跨机访问，请自行在前面加一层带认证的 TLS 隧道，并限制来源 IP（这不在本项目支持范围内）。

## 开源发布前检查清单

发布自己的分支/仓库前，至少确认：

- [ ] `.env`、`accounts.json`、`state.json`、`jobs.json`、`credentials.json`、`video_accounts.json`、`video_jobs.json`、`shared.json` 未被跟踪
- [ ] `browser-profiles/`、`muse2api-profiles/`、`video_media/`、`vendor/` 未被跟踪
- [ ] `git log --all --stat` 中没有自己误提交的令牌/Cookie/个人路径（如果曾提交，应撤销提交并轮换相关凭据）
- [ ] 截图和演示视频已遮挡账号备注、别名、会话 ID、额度信息、提示词与生成结果
- [ ] README 中的示例路径使用 `C:\path\to\...` 或 `<your-account>` 占位符，没有真实用户名/QQ/邮箱/手机号

本仓库提供了自动静态检查脚本：

```powershell
python scripts\check_privacy.py
```

它会检查禁止提交的运行时文件、常见令牌格式、Windows 盘符下的用户目录绝对路径（例如盘符 + `Users` 目录）与私密文件扩展名，并在发现问题时以非零码退出。该脚本只是第一道防线，发布前仍建议人工复核 `git diff` 与 `git log -p`。

## 漏洞报告 / 安全问题

如果发现会导致本地凭据泄露、Cookie 被返回给未授权请求或任意文件读取的问题，请通过 GitHub Security Advisory（仓库 Security 标签页）私下报告，不要在公开 issue 中粘贴真实令牌、Cookie、会话 ID 或截图。
