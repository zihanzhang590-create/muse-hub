# Muse Hub

**把多个 Muse 账号，管成一个群。**

*Local-first group console for multiple Muse accounts — invite members, dispatch tasks, track weekly quota, share agent memory, and generate video from one local dashboard.*

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/zihanzhang590-create/muse-hub?display_name=tag)](https://github.com/zihanzhang590-create/muse-hub/releases)
[![CI](https://github.com/zihanzhang590-create/muse-hub/actions/workflows/ci.yml/badge.svg)](https://github.com/zihanzhang590-create/muse-hub/actions/workflows/ci.yml)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB)
![Platform Windows](https://img.shields.io/badge/Platform-Windows-0078D4)
![Local-first](https://img.shields.io/badge/Privacy-Local--first-success)

Muse Hub 是一个运行在本机的轻量控制台，用「群聊」的方式管理多个 Muse 账号：**你是群主，定方向；DeepSeek Harness (DSH) 是管理员，维护成员、转达消息；每一位 Muse 都是一张成员卡**——会话、状态、周额度、视频通道和最近回复，一眼看清。

每个成员把 **Muse 账号、DSH 桥接会话、短别名和独立浏览器资料** 绑定在一起。DSH 只需要记住别名，就能选号发消息、按任务派单、轮询回复、查看周额度，并把提示词直接交给视频上游生成视频——不再依赖人工在聊天窗口之间来回传话。

- **邀请入群**：一次完成备注名、别名、登录方式（本机客户端 / Cookie-Editor / 专属浏览器）、角色与 DSH 对话开通
- **成员维护**：设为默认、暂停/启用、移出群聊、更新登录；按额度特征检测疑似重复成员并一键合并
- **视频工作台**：按成员锁定上游账号生成视频，任务卡片支持提示词展开/复制/回填、下载与删除，成片自动缓存回放
- **周额度一目了然**：进度条、剩余百分比、重置时间与额外额度，视频成员可直接查询，不依赖本机客户端登录态
- **共享记忆与技能**：所有成员启动/派单时自动注入统一的 Git 知识库入口（`BOOT.md` → 记忆 → 技能）
- **双入口**：全部能力同时提供 CLI 与本地 HTTP API，面板、DSH 与脚本共用

> 本项目只管理本机已有的登录态，不存储 Muse 密码或 DSH launch token。所有缓存、Cookie 和浏览器资料都被 `.gitignore` 排除，不会进入 Git 仓库。

---

## 目录

- [核心能力](#核心能力)
- [系统架构](#系统架构)
- [目录结构](#目录结构)
- [快速开始](#快速开始)
- [接入第一个账号](#接入第一个账号)
- [日常使用](#日常使用)
- [Muse 周额度与登录](#muse-周额度与登录)
- [共享记忆与技能库](#共享记忆与技能库)
- [视频工作台](#视频工作台)
- [CLI 命令参考](#cli-命令参考)
- [HTTP API](#http-api)
- [配置项](#配置项)
- [隐私与安全设计](#隐私与安全设计)
- [常见问题](#常见问题)
- [第三方项目与致谢](#第三方项目与致谢)
- [License](#license)

---

## 核心能力

| 模块 | 能力 |
| --- | --- |
| **多账号注册表** | 任意命名的别名（如 `primary`、`video-a`）映射到独立 DSH 会话、角色、备注与状态 |
| **消息路由** | `send`、`dispatch`、`poll`、`auto` 选号、多账号广播；每个账号维护独立已读游标，不会串会话 |
| **本地面板** | 群聊式深色控制台：群主（你）定方向、管理员（DSH）维护成员与转达消息，每位 Muse 是一张成员卡（会话、状态、额度、视频通道、最近回复）；支持邀请入群、合并重复、移出群聊、派单记录 |
| **Muse 周额度** | 成员卡显示周额度进度条、剩余百分比、重置时间、套餐与额外额度；视频成员可由上游浏览器直接查询，也可读取本机 Muse 客户端登录态 |
| **共享记忆与技能** | 可配置一个 GitHub 知识库，所有 Muse 会话启动/派单时自动注入统一读取入口（`BOOT.md` → 记忆 → 技能） |
| **直接视频生成** | 内嵌视频工作台，直连本地 `muse2api` 上游，按成员提交提示词、时长、画幅与参考图，自动缓存并回放成片；任务卡片支持展开/复制提示词、一键回填、下载与删除 |
| **多账号隔离** | 每个视频账号可打开独立浏览器资料；支持自动读取本机 Muse Cookie 或粘贴 Cookie-Editor 导出 JSON |
| **双入口** | 所有能力同时提供 CLI 与本地 HTTP API，DSH / 脚本 / 面板可共用 |

### English overview

Muse Hub is a local-first, single-machine web console and CLI that manages multiple Muse accounts like a group chat: you set the direction, DeepSeek Harness administers the members, and each Muse account is a member card with its session, status, weekly quota, video channel and latest reply. Invite members in one step, merge duplicates, dispatch and poll messages by short alias, optionally inject a shared Git knowledge base as a boot protocol, and generate video per member through a self-hosted `muse2api` upstream. Credentials stay on your machine in git-ignored runtime files.

![Muse Hub 控制台预览（演示数据）](docs/images/dashboard.png)

<p align="center"><sub>本地控制台预览 · 图中为演示数据</sub></p>

---

## 系统架构

```mermaid
flowchart LR
    User["你 / DSH"] -->|CLI 或 HTTP| Hub["Muse Hub<br/>127.0.0.1:8790"]
    Hub -->|本地 DSH API| DSH["DeepSeek Harness<br/>session / prompt / events"]

    Hub -->|按 UID 缓存 abraToken| Quota["Muse 周额度接口"]
    Hub -->|Cookie + API Key| Upstream["muse2api 上游<br/>127.0.0.1:18610"]
    Upstream -->|CDP 驱动浏览器| MuseWeb["muse.ai 网页端"]
    Upstream -->|MP4 缓存/公开链接| Hub

    Hub -->|git 状态/入口检查| Shared["GitHub 共享库<br/>BOOT.md / MEMORY.md / skills"]
    DSH <-->|连接器绑定会话| MuseChat["独立 Muse 会话/账号"]
    MuseChat --> Shared
```

关键设计：

- **别名是唯一入口**：账号表只保存别名、会话 ID、角色、状态、游标等元数据。
- **每个账号独立会话**：某号上下文过长时只给它新建会话并 `bind`，不影响其他号。
- **所有服务只监听回环地址**：DSH `127.0.0.1:3080`、Hub `127.0.0.1:8790`、视频上游 `127.0.0.1:18610`。
- **敏感数据本地化**：Muse 令牌缓存于 `credentials.json`，视频上游 Cookie 位于上游 `data/`，浏览器资料位于 `browser-profiles/`，均不进入 Git。
- **不保存账号密码**：登录、续期、Cookie 导入全部在你自己的客户端/浏览器中完成。

---

## 目录结构

```text
muse-hub/
├─ muse_hub.py             # CLI + 本地 HTTP 服务（单文件核心）
├─ dashboard.html          # 本地控制台页面
├─ muse_auth.ps1           # Windows DPAPI：读取 Muse 客户端当前登录令牌（额度用）
├─ muse_cookie.ps1         # Windows DPAPI：读取 Muse 客户端当前 muse.ai Cookie（视频用）
├─ start-muse-hub.cmd      # Windows 一键启动（可选拉起视频上游）
├─ shared.example.json     # 共享记忆库配置模板
├─ .env.example            # 本地环境变量模板
├─ requirements.txt        # Python 依赖（仅 requests）
├─ patches/
│  └─ muse2api-auto-approve-share.patch   # 上游自动批准“公开分享”弹窗补丁
├─ docs/                   # 架构、API、安全与排障文档
├─ examples/               # 示例提示词
└─ vendor/                 # 可选第三方上游克隆目录（.gitignore）
```

运行时会在本地生成（均被 `.gitignore` 忽略）：

```text
accounts.json          # 账号别名 ↔ DSH 会话
state.json             # 已读游标、最近回复
jobs.json              # 派单记录
credentials.json       # 本机 Muse 令牌缓存（服务端使用，不返回页面）
video_accounts.json    # 别名 ↔ 视频上游账号
video_jobs.json        # 视频任务与本地缓存
video_media/           # 完成的视频缓存
browser-profiles/      # 每个别名的独立浏览器资料
shared.json            # 共享库配置
.env                   # 本地配置与密钥
```

---

## 快速开始

### 1. 环境要求

- **Windows 10/11**（核心功能与 DPAPI 辅助脚本面向 Windows）
- **Python 3.10+**（已在 3.11 测试）
- **Git**（可选：仅共享库状态检查、克隆上游需要）
- **DeepSeek Harness Desktop**，本机 API 默认 `http://127.0.0.1:3080`
- 浏览器：Microsoft Edge 或 Chrome（视频上游使用）
- 可选：Microsoft Store 安装的 **Muse Desktop**（自动读取本机登录/额度/Cookie 时用）
- 可选：视频上游 [museAPI-video](https://github.com/LIUFelix2004/museAPI-video)（含其自带的 `upstream/muse2api`）

### 2. 安装 Hub

```powershell
git clone https://github.com/zihanzhang590-create/muse-hub.git
cd muse-hub

python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

Copy-Item .env.example .env
```

按需编辑 `.env`。最小配置通常只需要：

```dotenv
DSH_API_BASE=http://127.0.0.1:3080
# 如果 ~/.dsh/web-url.txt 不存在，指定 DSH 的 web-url.txt：
# DSH_WEB_URL_FILE=C:\path\to\web-url.txt
```

### 3. 启动 Hub

```powershell
python muse_hub.py serve --port 8790
```

打开 <http://127.0.0.1:8790>。

也可以运行 `start-muse-hub.cmd`；当 `vendor/museAPI-video/upstream/muse2api/.venv` 存在且 `18610` 未监听时，它会顺带拉起视频上游。

### 4. 可选：安装视频上游 muse2api

```powershell
git clone https://github.com/LIUFelix2004/museAPI-video.git vendor\museAPI-video

cd vendor\museAPI-video\upstream\muse2api
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
Copy-Item .env.example .env
```

编辑 `vendor\museAPI-video\upstream\muse2api\.env`，至少设置：

```dotenv
MUSE2API_KEY=m2a_replace_with_your_own_random_key
MUSE2API_HOST=127.0.0.1
MUSE2API_PORT=18610
# Windows 下指向你的 Edge/Chrome 可执行文件（或留空自动探测）
MUSE2API_CHROMIUM=C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe
MUSE2API_PROFILE_ROOT=C:\path\to\muse2api-profiles
MUSE2API_LOGIN_WAIT=120
MUSE2API_VIDEO_TIMEOUT=1800
MUSE2API_MAX_CONCURRENCY=2
```

把 Muse Hub 的 `MUSE2API_KEY` 配成与上游一致（Hub 会优先读取系统环境变量，其次读取上游 `.env`）。

应用本项目附带的上游补丁（自动批准“上传文件并创建公开链接”授权卡片，并支持直接下载公开 MP4 链接）：

```powershell
cd ..\..
git apply ..\..\patches\muse2api-auto-approve-share.patch
cd upstream\muse2api
```

启动上游：

```powershell
cd vendor\museAPI-video\upstream\muse2api
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 18610
```

健康检查：<http://127.0.0.1:18610/healthz>。

> 上游是独立第三方项目，本仓库只提供集成代码与补丁，不包含它的源码。未安装上游时，Hub 的账号/消息/额度/共享库功能仍可独立使用。

---

## 接入第一个账号

推荐流程：

1. 在面板的「邀请 Muse 入群」或命令行新建一个桥接会话：

   ```powershell
   python muse_hub.py new primary --label "主账号" --roles general,image,video
   ```

   Hub 会调用本机 DSH 创建独立会话，并把返回的 `sessionId` 登记到 `accounts.json`。若在 DSH 里失败，检查 `DSH_API_BASE` 与 `web-url.txt` 的 launch token。

2. 在该 Muse 账号的 **DSH 连接器** 中接入刚创建的 DSH 会话。连接器也可自行创建会话，此时直接绑定：

   ```powershell
   python muse_hub.py bind video-a session-xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx --label "视频号" --roles video
   ```

3. 打开控制台确认卡片在线，或在 CLI 查看：

   ```powershell
   python muse_hub.py list
   python muse_hub.py status
   ```

`new` / `bind` 默认会在共享库启用时发送一次“共享库启动确认”；不需要时加 `--no-boot`。

### 群聊模型（面板）

面板把账号组织成一个群聊：**你是群主**（定方向、发话、派单），**DSH 是管理员**（维护成员、转达消息、汇总回复），**每个 Muse 账号是一位成员**。

- 点「邀请 Muse 入群」一次完成：备注名、别名（留空自动 `m1`、`m2`…）、入群方式（读取本机 Muse 客户端当前登录 / 粘贴 Cookie-Editor JSON / 先开专属浏览器登录）、角色，以及是否「同时开通 DSH 对话」。
- 每位成员一张卡：头像、别名、角色、状态（默认 / DSH 空闲 / 运行中 / 需重新登录 / 视频在线 / 未开通 DSH 对话）、DSH 会话、视频通道、周额度、最近回复预览；按钮有 发消息、查额度、打开专属浏览器、开通 DSH 对话、设为默认、暂停/启用、移出群聊、更新登录。
- 同一个 Muse 账号只应出现一次。导入时如果额度特征（套餐、重置日、已用百分比、额外额度）与现有成员一致，会标记「疑似重复」并给出「合并重复（保留 X）」按钮；移出群聊会同时清理它的上游视频账号，但保留 DSH 聊天记录。
- 「在群里说话 / 派单」可以选择单个成员、`auto`（自动挑一个空闲的）或 `all`；尚未开通 DSH 对话的纯视频成员在下拉里置灰，点它卡上的「开通 DSH 对话」即可建会话。

---

## 日常使用

### 发消息

```powershell
# 指定别名
python muse_hub.py send muse-b "检查一下今天的任务"

# 自动选号：按角色匹配、启用且空闲优先
python muse_hub.py send auto "总结最新进展" --role general

# 对所有启用账号广播
python muse_hub.py send all "今晚统一更新共享库"
```

### 按 job 派单

```powershell
# 派给指定账号
python muse_hub.py dispatch 2026-12-18_plateau_01 --file .\examples\video-prompt.txt --to video-a

# 自动挑一个空闲视频号
python muse_hub.py dispatch 2026-12-18_plateau_01 --file .\examples\video-prompt.txt --to auto --role video

# 同时发给多个账号（同一 job 按账号分别记录）
python muse_hub.py dispatch 2026-12-18_plateau_01 --file .\examples\video-prompt.txt --to video-a,video-b
```

派单会自动在正文前加入 `【MUSE 派单 account=... job=...】` 标记；重复 job 默认跳过，`--force` 可重派。

### 收回复

```powershell
python muse_hub.py poll            # 拉取所有启用账号的新 assistant 消息并推进各自游标
python muse_hub.py poll muse-b     # 只检查某个账号
```

面板里的「检查新回复」走的是同一套逻辑。游标保存在 `state.json`，每个账号独立，重启不会重复刷旧回复。

### 维护账号

```powershell
python muse_hub.py use muse-b      # 设为默认
python muse_hub.py toggle muse-b   # 暂停 / 恢复
python muse_hub.py rm muse-b       # 仅移除登记，不改 DSH 会话与聊天历史
```

---

## Muse 周额度与登录

成员卡会展示 `percent_used` 周额度进度条、剩余比例、重置时间、套餐名与词元余额（视接口返回）。

数据来源：

- `muse_auth.ps1` 用 Windows DPAPI 解密本机 Microsoft Store Muse 客户端缓存中的令牌（仅当前 Windows 用户可解密）。
- Hub 用服务端令牌请求 `https://hatch-api.meta.ai/hatch/subscription?include=agreement` 获取额度。
- 令牌按 Muse UID 缓存在本机 `credentials.json`，不发送给浏览器，也不进入 Git。
- 一个 Muse 客户端同一时间只能登录一个账号；切换账号后再到对应别名上点「同步本机 Muse」。

CLI：

```powershell
python muse_hub.py sync primary          # 读取本机 Muse 登录并绑定到别名
python muse_hub.py sync video-a --json   # 输出 JSON
python muse_hub.py quota primary         # 用缓存令牌刷新额度
```

说明：

- 仅接入视频通道、尚未建立 DSH 会话的成员（卡片标记「未开通 DSH 对话」）也会出现在群成员里，同样可以查额度。
- 视频成员卡上的「查额度」让上游浏览器打开 muse.ai 设置面板读取周额度（不依赖本机客户端登录态），结果缓存在 `video_accounts.json`。
- 如果本机客户端当前登录的账号已绑定到其他别名，Hub 会拒绝误绑，避免额度串号。

---

## 共享记忆与技能库

希望所有 Muse 账号共享统一记忆与技能时，可以准备一个独立的 Git 仓库，例如：

```text
BOOT.md
memory/MEMORY.md
skills/
  shared_library_bootstrap/SKILL.md
  ...
```

配置到 Hub：

```powershell
Copy-Item shared.example.json shared.json
python muse_hub.py shared `
  --repo https://github.com/your-org/your-muse-memory `
  --local-path .\shared-library `
  --enabled
```

注入规则保存在 `shared.json`：

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `enabled` | `false` | 总开关 |
| `inject_on_dispatch` | `true` | 派单前自动附加“共享库必读”块 |
| `inject_on_send` | `false` | 普通 `send` 默认不附加，可 `--boot` 强制 |
| `boot_on_new` | `true` | 新建/绑定账号后立即发送启动确认 |
| `repo` / `branch` | — | 共享库地址与分支 |
| `local_path` | — | 本地克隆位置（用于面板显示 commit 与文件是否存在） |
| `boot_path` / `memory_path` | `BOOT.md` / `memory/MEMORY.md` | 启动与记忆入口 |

```powershell
python muse_hub.py shared --json
python muse_hub.py send muse-b "你好" --boot
python muse_hub.py dispatch job1 --file .\task.txt --no-boot
```

共享库可以公开，也可以在私有仓库中由各账号自行配置只读凭据；Hub 本身不保存任何 GitHub 凭据。

---

## 视频工作台

面板内置「视频工作台」：提示词、时长、画幅、参考图、由哪位群成员出片与任务队列一体化。提交后 Hub 会调用本机 `muse2api` 上游，锁定所选成员对应的 Muse 账号生成，完成后自动下载并缓存到 `video_media/`，通过支持 Range 的 `/video_media/<name>` 在页面内播放。

任务卡片会折叠长提示词（可展开/收起），并提供「复制提示词」「填入提示词框」（同时带回时长、画幅与账号）「下载」「删除」。删除会同时清理 Hub 任务记录、上游任务记录、上游媒体文件与本地缓存；排队中/生成中的任务需等结束后再删。超长错误信息收进可展开的「错误信息」。

### 接入视频账号

**方式 A：自动读取本机 Muse 客户端**

1. 在 Muse 客户端登录对应账号。
2. 面板点「邀请 Muse 入群」，入群方式选「本机 Muse 客户端当前登录的账号」，或运行：

   ```powershell
   python muse_hub.py video-import primary --json
   ```

`muse_cookie.ps1` 会解密本机客户端缓存中的 `hatch_sess` / `hatch_vml` Cookie，并导入上游。

**方式 B：Cookie-Editor（多账号 / 地区受限时）**

1. 用专用浏览器窗口打开 <https://muse.ai/> 登录目标账号（也可先邀请入群，再点成员卡上的「打开专属浏览器」）。
2. 用浏览器扩展 Cookie-Editor 导出 JSON。
3. 粘贴到「邀请 Muse 入群」的文本框，填备注名/别名、勾选「同时开通 DSH 对话」后点「邀请入群」；已入群成员续期登录时，在它的卡片里展开「更新登录」粘贴新 JSON。

支持三种输入格式：Cookie-Editor JSON 数组、`{...}` 对象、以及 `name=value; name2=value2` 请求头字符串。

> 重要：不要在同一个浏览器里登录一个账号、导出、退出、再登录下一个账号。muse.ai 会在退出/切换时注销旧会话 Cookie。每个账号请使用**独立浏览器资料**：点击成员卡上的「打开专属浏览器」，它使用 `browser-profiles/<alias>` 独立目录，在该窗口只登录对应账号并保持登录。

### 生成视频

面板直接填写提示词并选择由哪位成员出片、时长、画幅；或使用 CLI：

```powershell
# 直接提交，返回任务 ID
python muse_hub.py video-gen --prompt "A calm ocean wave rolling onto a sandy beach at sunrise, cinematic" --duration 5 --size 16:9 --alias primary --json

# 等待完成（最多等待 1800 秒；上游超时同样建议 1800）
python muse_hub.py video-gen --file .\examples\video-prompt.txt --duration 10 --size 16:9 --alias video-a --wait 1800 --json

# 查询任务
python muse_hub.py video-status --task task_xxxx --json
python muse_hub.py video-status --json
```

支持参数：

- 时长：1–15 秒（实际能力受 Muse 网页端限制）
- 画幅：`16:9`、`9:16`、`1:1`、`4:3`、`3:4`、`21:9`
- 参考图：可重复传 `--image <data: 或公网 URL>`
- 内置 6 条英文视频提示词模板位于 `dashboard.html` 的 `VIDEO_TEMPLATES`

上游 `.env` 的关键项：

- `MUSE2API_LOGIN_WAIT=120`：等待 muse.ai 页面渲染完成（冷启动可能 30 秒以上）
- `MUSE2API_VIDEO_TIMEOUT=1800`：10–15 秒视频、服务端排队或 VM 较慢时建议至少 30 分钟
- `MUSE2API_CHROMIUM` / `MUSE2API_PROFILE_ROOT`：浏览器与隔离资料目录
- `MUSE2API_MAX_CONCURRENCY=2`：并发生成数量
- `MUSE2API_KEY`：上游 API Key；Hub 与上游保持一致

### 关于清晰度

Muse 网页端常见上限约为 **1280×720 / 24fps / 10 秒**。要求 4K 或 240fps 属于后期放大/补帧，画质不会凭空增加；Muse Hub 不做高成本视频后期，建议按实际需要导出或交给专业工具处理。

---

## CLI 命令参考

| 命令 | 作用 |
| --- | --- |
| `list` | 列出登记账号 |
| `new <alias> [--label] [--roles] [--cwd] [--notes]` | 新建 DSH 会话并登记账号 |
| `bind <alias> <session-id> [--label] [--roles] [--cursor] [--boot]` | 绑定已有 DSH 会话 |
| `use <alias>` | 设置默认账号 |
| `toggle <alias>` | 暂停 / 恢复账号 |
| `rm <alias>` | 移除账号登记 |
| `status [--json]` | 查看 DSH 在线状态、队列、运行状态 |
| `send <alias|auto|all> [text] [--file] [--job] [--role] [--boot]` | 发送文本或文件 |
| `dispatch <job> --file <path> [--to <alias|auto|a,b>] [--role] [--force] [--boot]` | 按 job 派单 |
| `poll [alias...] [--json]` | 拉取新回复并推进游标 |
| `shared [--repo] [--local-path] [--enabled/--no-enabled] ...` | 查看/修改共享库配置 |
| `sync [alias] [--json]` | 读取本机 Muse 登录并绑定/刷新周额度 |
| `quota <alias> [--json]` | 用缓存令牌刷新额度 |
| `video-import [alias] [--cookie-file <json>] [--label] [--json]` | 导入本机或 Cookie-Editor 视频账号 |
| `video-gen [--prompt|--file] [--duration] [--size] [--alias] [--image ...] [--wait] [--json]` | 直连视频上游生成 |
| `video-status [--task <id>] [--no-refresh] [--json]` | 查看视频账号与任务 |
| `serve [--port 8790]` | 启动本地控制台 |

运行 `python muse_hub.py <command> -h` 查看每个命令的完整参数。

---

## HTTP API

本地服务运行于 `127.0.0.1:8790`（可用 `serve --port` 修改），无登录鉴权，**仅适合单用户本机使用**。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/` | 控制台页面 |
| `GET` | `/api/overview` | 账号、状态、额度、最近回复、共享库与任务总览 |
| `GET` | `/api/shared` | 共享库配置与本地状态 |
| `GET` | `/api/video/overview` | 视频账号与任务总览（刷新上游状态） |
| `GET` | `/video_media/<file>` | 播放本地视频缓存（支持 `Range`） |
| `POST` | `/api/poll` | `{ "aliases": ["alias"] }` 拉取新回复 |
| `POST` | `/api/send` | `{ "account": "alias", "text": "...", "job": "optional" }` |
| `POST` | `/api/new` | `{ "alias": "...", "label": "...", "roles": "video" }` 新建会话 |
| `POST` | `/api/use` | `{ "alias": "..." }` 设默认账号 |
| `POST` | `/api/toggle` | `{ "alias": "..." }` 暂停/恢复 |
| `POST` | `/api/quota` | `{ "alias": "..." }` 刷新周额度 |
| `POST` | `/api/muse_sync` | `{ "alias": "..." }` 同步本机 Muse 登录 |
| `POST` | `/api/muse_login` | 打开 `muse.ai` 登录入口与 Muse 客户端 |
| `POST` | `/api/video/import` | `{ "alias": "...", "cookie": "<optional Cookie-Editor JSON/header>", "label": "..." }` |
| `POST` | `/api/video/browser` | `{ "alias": "..." }` 打开该别名的独立浏览器资料 |
| `POST` | `/api/video/generate` | `{ "prompt": "...", "duration": 5, "size": "16:9", "alias": "...", "images": [] }` |
| `POST` | `/api/video/delete` | `{ "id": "task_..." }` 删除已结束的视频任务（上游任务记录 + 上游媒体 + 本地缓存） |
| `POST` | `/api/video/quota` | `{ "alias": "..." }` 通过上游浏览器读取该成员的 Muse 周额度 |
| `POST` | `/api/group/invite` | `{ "label": "...", "alias": "...", "mode": "local\|cookie\|browser", "cookie": "...", "roles": ["general", "video"], "with_session": true }` 邀请 Muse 入群 |
| `POST` | `/api/group/remove` | `{ "alias": "...", "delete_upstream": true }` 移出群聊 |
| `POST` | `/api/group/merge` | `{ "keep": "primary", "drop": "1" }` 合并重复成员 |
| `POST` | `/api/group/enable_chat` | `{ "alias": "..." }` 给纯视频成员开通 DSH 对话 |

更详细的请求/响应说明见 [docs/API.md](docs/API.md)。

---

## 配置项

### `.env`（Hub）

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `DSH_API_BASE` | `http://127.0.0.1:3080` | 本机 DSH API 地址 |
| `DSH_WEB_URL_FILE` | `~/.dsh/web-url.txt` | 含 launch token 的 URL 文件；优先使用显式路径 |
| `DSH_LAUNCH_TOKEN` | — | 直接提供 launch token（优先级最高，不建议长期使用） |
| `MUSE_HUB_WORKSPACE` | Hub 目录 | 新建 DSH 会话默认 `cwd` 与共享库默认父目录 |
| `MUSE2API_DIR` | `./vendor/museAPI-video/upstream/muse2api` | 视频上游目录（用于读取 `.env`） |
| `MUSE2API_BASE` | `http://127.0.0.1:18610` | 视频上游 API 地址 |
| `MUSE2API_KEY` | 读取上游 `.env` | 上游 API Key |

### 上游 `muse2api/.env`（关键）

| 变量 | 建议 | 说明 |
| --- | --- | --- |
| `MUSE2API_KEY` | 自行生成 | 上游管理与 API 鉴权 Key |
| `MUSE2API_HOST` / `MUSE2API_PORT` | `127.0.0.1` / `18610` | 只在本机监听 |
| `MUSE2API_CHROMIUM` | Edge/Chrome 路径 | 浏览器可执行文件 |
| `MUSE2API_PROFILE_ROOT` | 自定目录 | 上游账号浏览器资料目录 |
| `MUSE2API_CDP_PORT` | `19210` | CDP 调试端口 |
| `MUSE2API_LOGIN_WAIT` | `120` | 等待网页加载完成（秒） |
| `MUSE2API_VIDEO_TIMEOUT` | `1800` | 视频生成超时（秒） |
| `MUSE2API_MAX_CONCURRENCY` | `2` | 并发生成数量 |
| `MUSE2API_REF_IMAGE_LOCAL_FILES` | `0` | 是否允许上游读取本地参考图路径（信任环境才设 1） |
| `MUSE2API_REF_IMAGE_PRIVATE_FETCH` | `0` | 是否允许上游访问内网/本机 URL |

---

## 隐私与安全设计

### 仓库里有什么 / 没有什么

**开源仓库包含**：`muse_hub.py`、`dashboard.html`、DPAPI 辅助脚本、启动脚本、模板配置、文档、上游补丁与示例提示词。

**仓库不包含**（已被 `.gitignore` 忽略，发布前也会用独立暂存目录再次扫描）：

- `accounts.json` / `state.json` / `jobs.json` —— 你的别名、DSH 会话 ID、派单记录
- `credentials.json` —— 本机 Muse 访问令牌
- `video_accounts.json` / `video_jobs.json` / `video_media/` —— 视频账号映射与生成作品
- `browser-profiles/` / `muse2api-profiles/` / `vendor/` —— 浏览器资料与第三方上游
- `.env` —— 本地配置与 API Key
- `shared.json` —— 你的共享记忆库地址与本地路径

### 本地敏感数据说明

1. **Muse 登录令牌**：`muse_auth.ps1` / `muse_cookie.ps1` 使用 Windows DPAPI（`LOCAL=user`）解密 Microsoft Store Muse 客户端缓存；只有当前 Windows 用户可解密。脚本只把明文输出给本机 Hub 进程，不写入仓库。
2. **额度缓存**：`credentials.json` 按 Muse UID 缓存令牌，仅服务端用于请求 Muse 额度接口；`/api/overview` 返回额度展示字段，不返回令牌原文。
3. **视频 Cookie**：保存在上游 `vendor/museAPI-video/upstream/muse2api/data/`（上游目录自管），由无头浏览器使用，不返回给 Hub 页面；再次强调上游目录不要提交到 Git。
4. **本地控制台无鉴权**：Hub 只绑定 `127.0.0.1`。不要用反向代理、端口转发或局域网分享把它暴露出去；同一台机器上的其他进程/用户也视为可访问。
5. **发布前自查**：如果复制本项目创建自己的仓库，先运行本仓库的隐私检查脚本（见 `docs/SECURITY.md`），确认提交历史中没有 `.env`、Cookie、令牌、真实姓名/用户名/会话 ID。
6. **截图脱敏**：分享控制台截图前，遮住账号备注、别名、DSH 会话 ID、额度数值、提示词与视频文件。

---

## 常见问题

### DSH 报 token 交换失败 / 找不到 launch token

- 确认 DSH Desktop 已启动并监听 `DSH_API_BASE`。
- 确认 `DSH_WEB_URL_FILE` 指向的 `web-url.txt` 存在且含 `?token=...`；或把该文件放到 `~/.dsh/web-url.txt`。
- 重启 DSH 后 token 可能变化，重新检查该文件。

### 视频导入后立刻 401

- 在同一个浏览器里退出/切换账号会注销之前的会话 Cookie。给每个账号使用独立浏览器资料（`browser-profiles/<alias>`），且不要在专用窗口退出登录。
- 可能是 Cookie 已过期：在客户端/浏览器重新登录后重新导入。

### 视频任务“等待生成超时，未出现新的生成结果”

- 上游默认超时 600 秒，对 10–15 秒视频或繁忙的 Muse VM 通常不够；将 `MUSE2API_VIDEO_TIMEOUT` 提高到 `1800` 或更高并重启上游。
- 确认上游已应用 `patches/muse2api-auto-approve-share.patch`，否则生成后可能停在“允许上传并创建公开链接”的授权卡片。
- 查看 `vendor/museAPI-video/upstream/muse2api/muse2api.log` 和 Hub 的 `video_jobs.json` 任务状态。
- 认证失效会明确返回 401/认证错误；单纯等待超时更多是生成耗时、排队或页面未呈现结果。

### 面板能打开但群成员为空

- 在面板点「邀请 Muse 入群」，或先运行 `python muse_hub.py new ...` / `bind ...` 登记 DSH 会话。
- 仅视频账号可直接通过 `video-import` 或「邀请入群」（不勾选同时开通 DSH 对话）登记，卡片会显示「未开通 DSH 对话」。

### 群里同一个 Muse 账号出现两次

- 面板导入时按额度特征（套餐、重置日、已用百分比、额外额度）提示「疑似重复」，点成员卡上的「合并重复（保留 X）」即可：保留一位成员，把另一位合并掉并删除多余的上游账号。
- 合并时优先保留 `cookie_editor` 来源或最近查询过额度的视频通道。

### 共享库不生效

- `python muse_hub.py shared --json` 查看 `enabled`、`repo`、`local_path` 与入口文件状态。
- 共享库未启用时默认不追加启动块；可临时用 `send ... --boot` / `dispatch ... --boot` 测试。

更多排障步骤见 [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)。

---

## 第三方项目与致谢

本项目的视频工作台集成以以下开源项目为基础，通过本机 HTTP API 调用上游，不打包上游源码：

- **[LIUFelix2004/museAPI-video](https://github.com/LIUFelix2004/museAPI-video)** —— 把 muse.ai 网页端能力包装为自托管视频创作平台（平台 UI、账号池与上游集成参考）。
- **[czg86389-hub/muse2api](https://github.com/czg86389-hub/muse2api)** —— MuseAPI-Video 复用的 MIT 许可上游（浏览器 + CDP 驱动 muse.ai 的 API 层）。
- 额度展示字段与格式参考了 **LIUFelix2004/museAPI-video** 的实现。

上游补丁见 [patches/muse2api-auto-approve-share.patch](patches/muse2api-auto-approve-share.patch)：自动批准生成后公开分享授权卡片，并直接通过 HTTP 下载公开 MP4 链接。补丁引用了上游 `engine.py` 的少量上下文片段，按 MIT 许可保留其版权声明，上游许可副本见 [patches/LICENSE.muse2api](patches/LICENSE.muse2api)。

本项目与上述项目及 muse.ai 均无隶属关系，也未获其官方背书。

---

## 免责声明与使用边界

- 请只接入你本人或已获授权的 Muse 账号。
- 本项目不内置任何账号、密钥、Cookie 或付费额度；生成视频、调用模型等行为可能消耗你账号的额度/付费资源，由你自行确认与承担。
- 第三方网页端接口可能随时变化；上游补丁与额度接口字段失效时需要自行更新。
- 本项目按 MIT 许可“按现状”提供，不附带任何明示或默示担保。

---

## License

[MIT](LICENSE) © 2026 muse-hub contributors
