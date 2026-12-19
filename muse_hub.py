#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""muse-hub: 多 Muse 账号注册表、路由与本地面板。

每个 Muse 账号绑定一个独立的 DSH 桥接会话；注册表只保存别名、会话 ID、
角色、状态和游标，不保存账号密码。周额度查询所需的 Muse 本机令牌仅缓存在
本机 credentials.json，由服务端使用，绝不返回给浏览器。
"""
import argparse
import base64
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

import requests

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def _load_dotenv_file():
    """Load local optional .env (KEY=VALUE) without overriding real environment vars."""
    path = Path(__file__).resolve().parent / ".env"
    if not path.exists():
        return
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key, val = key.strip(), val.strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                val = val[1:-1]
            if key and key.replace("_", "a").isalnum():
                os.environ.setdefault(key, val)
    except Exception:
        pass


_load_dotenv_file()

HUB_DIR = Path(__file__).resolve().parent
# Optional workspace root for DSH sessions / shared libraries (defaults to this folder).
ROOT = Path(os.environ.get("MUSE_HUB_WORKSPACE") or HUB_DIR).resolve()
ACCOUNTS_PATH = HUB_DIR / "accounts.json"
STATE_PATH = HUB_DIR / "state.json"
JOBS_PATH = HUB_DIR / "jobs.json"
MUSE_CREDENTIALS_PATH = HUB_DIR / "credentials.json"
MUSE_AUTH_SCRIPT = HUB_DIR / "muse_auth.ps1"
MUSE_SUBSCRIPTION_URL = "https://hatch-api.meta.ai/hatch/subscription?include=agreement"
MUSE_LOGIN_URL = "https://muse.ai/"
MUSE_APP_ID = r"shell:AppsFolder\Facebook.Muse_8xx8rvfyw5nnt!App"
MUSE_COOKIE_SCRIPT = HUB_DIR / "muse_cookie.ps1"
VIDEO_ACCOUNTS_PATH = HUB_DIR / "video_accounts.json"
VIDEO_JOBS_PATH = HUB_DIR / "video_jobs.json"
VIDEO_MEDIA_DIR = HUB_DIR / "video_media"
BROWSER_PROFILES_DIR = HUB_DIR / "browser-profiles"
MUSE2API_DIR = Path(os.environ.get("MUSE2API_DIR") or
                    (HUB_DIR / "vendor" / "museAPI-video" / "upstream" / "muse2api")).resolve()
MUSE2API_BASE = os.environ.get("MUSE2API_BASE") or "http://127.0.0.1:18610"
DEFAULT_CWD = str(ROOT)
ALIAS_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$")
JOB_RE = re.compile(r"job=([A-Za-z0-9_.\-]+)")
DELIVERY_RE = re.compile(r"【MUSE[^】]*交付[^】]*job=([A-Za-z0-9_.\-]+)")


class HubError(Exception):
    pass


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def read_json(path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise HubError("读取 %s 失败：%s" % (path.name, exc))


def save_json(path, data):
    tmp = path.with_name(path.name + ".tmp%d" % os.getpid())
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def load_accounts():
    d = read_json(ACCOUNTS_PATH, {"version": 1, "default": None, "accounts": {}})
    d.setdefault("version", 1)
    d.setdefault("default", None)
    d.setdefault("accounts", {})
    if not isinstance(d["accounts"], dict):
        raise HubError("accounts.json 的 accounts 必须是对象")
    return d


def load_state():
    d = read_json(STATE_PATH, {"version": 1, "accounts": {}})
    d.setdefault("version", 1)
    d.setdefault("accounts", {})
    return d


def load_jobs():
    d = read_json(JOBS_PATH, {"version": 1, "jobs": {}})
    d.setdefault("version", 1)
    d.setdefault("jobs", {})
    return d


def load_credentials():
    d = read_json(MUSE_CREDENTIALS_PATH, {"version": 1, "accounts": {}})
    d.setdefault("version", 1)
    d.setdefault("accounts", {})
    return d


def read_live_muse_auth():
    """读取 Muse 客户端本机登录（DPAPI 解出后仅留在服务端内存）。"""
    if not MUSE_AUTH_SCRIPT.exists():
        raise HubError("缺少 Muse 凭据读取脚本 muse_auth.ps1")
    exe = shutil.which("powershell") or "powershell"
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    try:
        proc = subprocess.run(
            [exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(MUSE_AUTH_SCRIPT)],
            capture_output=True, timeout=30, creationflags=flags)
    except subprocess.TimeoutExpired:
        raise HubError("读取 Muse 本机登录凭据超时")
    except Exception as exc:
        raise HubError("读取 Muse 本机登录凭据失败：%s" % exc)
    if proc.returncode != 0:
        lines = proc.stderr.decode("utf-8", "replace").strip().splitlines()
        raise HubError("读取 Muse 本机登录凭据失败：%s" %
                       (lines[-1] if lines else "退出码 %s" % proc.returncode))
    try:
        data = json.loads(proc.stdout.decode("utf-8-sig", "replace"))
    except Exception:
        raise HubError("Muse 凭据返回格式异常")
    snap = data.get("snapshot") if isinstance(data, dict) else None
    if not isinstance(snap, dict) or not snap.get("abraToken") or not snap.get("abraUserID"):
        raise HubError("Muse 本机未登录或登录状态不完整")
    return snap


def fetch_muse_subscription(abra_token):
    """用 Muse 本机 abraToken 读取周额度（不暴露 token）。"""
    try:
        r = requests.get(MUSE_SUBSCRIPTION_URL,
                         headers={"Authorization": "Bearer " + abra_token,
                                  "Accept": "application/json",
                                  "User-Agent": "muse-hub/1.0"},
                         timeout=15)
    except Exception as exc:
        raise HubError("连接 Muse 额度接口失败：%s" % exc)
    if r.status_code == 401:
        raise HubError("Muse 登录已失效，请在 Muse 客户端重新登录后点「同步本机 Muse」")
    if r.status_code != 200:
        raise HubError("Muse 额度接口返回 HTTP %s" % r.status_code)
    try:
        raw = r.json()
    except Exception:
        raise HubError("Muse 额度接口返回非 JSON")
    tier = raw.get("tier") or {}
    usage = raw.get("usage") or {}
    pct = usage.get("percent_used")
    if pct is None:
        raise HubError("Muse 额度响应缺少 percent_used")
    resets = usage.get("resets_at")
    reset_text = raw.get("status_subtitle") or ""
    if not reset_text and resets:
        try:
            reset_text = datetime.fromtimestamp(int(resets)).strftime("%m月%d日")
        except Exception:
            reset_text = ""
    return {
        "ok": True,
        "tier_id": tier.get("tier_id"),
        "tier_name": tier.get("name") or raw.get("usage_row_label") or "",
        "percent_used": pct,
        "resets_at": resets,
        "reset_text": reset_text,
        "quota_status": usage.get("quota_status"),
        "used_label": raw.get("usage_row_value_label") or ("已使用 %s%%" % pct),
        "topup_balance": raw.get("topup_balance"),
        "topup_total": raw.get("topup_total"),
        "topup_label": raw.get("topup_row_value_label") or "",
        "fetched_at": now(),
        "fetched_ts": int(time.time()),
    }


def muse_sync(alias=None):
    """读取当前 Muse 客户端登录，拉取额度并绑定到指定/默认账号。"""
    accounts = load_accounts()
    state = load_state()
    if not accounts["accounts"]:
        raise HubError("还没有登记桥接会话；先新建或 bind 一个账号，再同步 Muse 登录")
    snap = read_live_muse_auth()
    uid = str(snap.get("abraUserID") or "")
    quota = fetch_muse_subscription(snap["abraToken"])
    creds = load_credentials()
    creds["accounts"][uid] = {
        "abra_user_id": uid,
        "abra_meta_account_id": str(snap.get("abraMetaAccountID") or ""),
        "frl_account_id": str(snap.get("frlAccountID") or ""),
        "abra_token": snap.get("abraToken") or "",
        "frl_token": snap.get("frlToken") or "",
        "refresh_token": snap.get("refreshToken") or "",
        "updated_at": now(),
    }
    save_json(MUSE_CREDENTIALS_PATH, creds)
    vmap = load_video_accounts()
    target = alias
    if not target:
        matched = [a for a, acc in accounts["accounts"].items()
                   if str(acc.get("muse_uid") or "") == uid]
        if not matched:
            matched = [a for a, vac in (vmap.get("accounts") or {}).items()
                       if str(vac.get("muse_uid") or "") == uid]
        target = matched[0] if matched else accounts.get("default")
    in_accounts = bool(target and target in accounts["accounts"])
    in_video = bool(target and target in (vmap.get("accounts") or {}))
    if not target or not (in_accounts or in_video):
        raise HubError("请指定要绑定到哪个账号别名")
    old_uid = ""
    if in_accounts:
        old_uid = str(accounts["accounts"][target].get("muse_uid") or "")
    elif in_video:
        old_uid = str((vmap.get("accounts") or {})[target].get("muse_uid") or "")
    if old_uid and old_uid != uid:
        raise HubError("当前 Muse 客户端登录的不是别名 %s 绑定的账号；先在客户端切换到该账号再同步（现有绑定未改动）" % target)
    if not old_uid and uid:
        owners = [a for a, acc in accounts["accounts"].items()
                  if a != target and str(acc.get("muse_uid") or "") == uid]
        owners += [a for a, vac in (vmap.get("accounts") or {}).items()
                   if a != target and str(vac.get("muse_uid") or "") == uid]
        if owners:
            raise HubError("当前 Muse 客户端登录的账号已绑定到 %s；先在 Muse 客户端切换到别名 %s 对应的账号，再回来点同步" % (owners[0], target))
    if in_accounts:
        acc = accounts["accounts"][target]
        acc["muse_uid"] = uid
        acc["muse_meta_id"] = str(snap.get("abraMetaAccountID") or "")
        save_json(ACCOUNTS_PATH, accounts)
    if in_video:
        vac = (vmap.get("accounts") or {})[target]
        vac["muse_uid"] = uid
        vac["muse_meta_id"] = str(snap.get("abraMetaAccountID") or "")
        save_json(VIDEO_ACCOUNTS_PATH, vmap)
    st = state.setdefault("accounts", {}).setdefault(target, {})
    st["quota"] = quota
    st["quota_checked_at"] = now()
    st.pop("quota_error", None)
    save_json(STATE_PATH, state)
    return {"alias": target, "muse_uid": uid, "quota": quota}


def refresh_quota(alias):
    accounts = load_accounts()
    vmap = load_video_accounts()
    acc = (accounts.get("accounts") or {}).get(alias)
    if acc is None:
        acc = (vmap.get("accounts") or {}).get(alias)
    if acc is None:
        raise HubError("未知账号别名：%s" % alias)
    state = load_state()
    uid = str(acc.get("muse_uid") or "")
    if not uid:
        raise HubError("账号 %s 尚未绑定 Muse 登录；先登录该账号的 Muse 客户端，再点该卡片的「同步本机 Muse」" % alias)
    rec = (load_credentials().get("accounts") or {}).get(uid) or {}
    if not rec.get("abra_token"):
        raise HubError("本机没有 %s 的 Muse 令牌缓存；请登录后点「同步本机 Muse」" % alias)
    try:
        quota = fetch_muse_subscription(rec["abra_token"])
    except HubError as exc:
        st = state.setdefault("accounts", {}).setdefault(alias, {})
        st["quota_error"] = str(exc)
        st["quota_checked_at"] = now()
        save_json(STATE_PATH, state)
        raise
    st = state.setdefault("accounts", {}).setdefault(alias, {})
    st["quota"] = quota
    st["quota_checked_at"] = now()
    st.pop("quota_error", None)
    save_json(STATE_PATH, state)
    return quota


def open_muse_login():
    opened_browser = False
    opened_app = False
    try:
        opened_browser = bool(webbrowser.open(MUSE_LOGIN_URL))
    except Exception:
        pass
    if os.name == "nt":
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.Popen(["explorer.exe", MUSE_APP_ID],
                             creationflags=flags, close_fds=True)
            opened_app = True
        except Exception:
            pass
    return {"login_url": MUSE_LOGIN_URL, "browser": opened_browser, "app": opened_app}


# ===================== 视频工作台（muse2api 上游） =====================

def _muse2api_key():
    env_path = MUSE2API_DIR / ".env"
    if env_path.exists():
        try:
            for line in env_path.read_text(encoding="utf-8").splitlines():
                s = line.strip()
                if not s or s.startswith("#") or "=" not in s:
                    continue
                k, v = s.split("=", 1)
                if k.strip() == "MUSE2API_KEY":
                    return v.strip().strip("'\"")
        except OSError:
            pass
    return os.environ.get("MUSE2API_KEY") or ""


def muse2api_call(method, path, payload=None, timeout=30, stream=False):
    key = _muse2api_key()
    if not key:
        raise HubError("上游 muse2api 未配置 MUSE2API_KEY")
    url = MUSE2API_BASE.rstrip("/") + "/" + str(path).lstrip("/")
    try:
        r = requests.request(method, url,
                             headers={"Authorization": "Bearer " + key},
                             json=payload, timeout=timeout, stream=stream)
    except Exception as exc:
        raise HubError("连接视频上游 muse2api 失败：%s" % exc)
    if r.status_code >= 400:
        detail = ""
        try:
            j = r.json()
            detail = j.get("detail") or j.get("error") or j.get("message") or str(j)
        except Exception:
            detail = (r.text or "")[:300]
        raise HubError("视频上游返回 HTTP %s：%s" % (r.status_code, detail))
    if stream:
        return r
    if r.status_code == 204:
        return {}
    try:
        return r.json()
    except Exception:
        return {"raw": (r.text or "")[:200]}


def _cookie_expires(value):
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return int(value) if value > 0 else None
    s = str(value).strip()
    if not s or s.lower() in ("session", "none", "null"):
        return None
    try:
        f = float(s)
        return int(f) if f > 0 else None
    except ValueError:
        pass
    s = s.replace("Z", "+00:00")
    s = re.sub(r"(\.\d{6})\d+", r"\1", s)
    try:
        return int(datetime.fromisoformat(s).timestamp())
    except Exception:
        return None


def parse_cookie_input(text):
    """接受 Cookie-Editor JSON 数组/对象、{"cookies": ...} 或 Cookie 头字符串。"""
    text = (text or "").strip()
    if not text:
        raise HubError("Cookie 内容为空")
    raw_cookies = []
    if text[0] in "[{":
        try:
            obj = json.loads(text)
        except Exception:
            raise HubError("Cookie-Editor JSON 解析失败，请复制完整导出内容")
        if isinstance(obj, dict) and "cookies" in obj:
            obj = obj["cookies"]
        if isinstance(obj, dict):
            raw_cookies = [{"name": k, "value": v} for k, v in obj.items()
                           if isinstance(v, (str, int, float))]
        elif isinstance(obj, list):
            raw_cookies = obj
        else:
            raise HubError("Cookie 格式无法识别")
    else:
        s = re.sub(r"^\s*cookie\s*:\s*", "", text, flags=re.I)
        for part in re.split(r"[;\n]\s*", s):
            if "=" in part:
                k, v = part.split("=", 1)
                raw_cookies.append({"name": k.strip(), "value": v.strip()})
    out = {}
    full = []
    seen_keys = {}
    for c in raw_cookies:
        if not isinstance(c, dict):
            continue
        name = str(c.get("name") or "").strip()
        value = c.get("value")
        if not name or value is None:
            continue
        value = str(value)
        if not value:
            continue
        # 完整保留 Cookie 对象原样（domain / path / secure / httpOnly / sameSite / expires 等），
        # 不按域名过滤、不按同名互相覆盖：以 (name, domain, path) 区分。
        item = {"name": name, "value": value}
        for k in ("domain", "path", "secure", "httpOnly", "sameSite", "expirationDate",
                  "expires", "hostOnly", "session", "storeId", "priority",
                  "sameParty", "sourceScheme", "sourcePort"):
            if k in c and c[k] is not None:
                item[k] = c[k]
        # 纯 Cookie 头（无 domain）默认归属 muse.ai
        if not item.get("domain"):
            item["domain"] = ".muse.ai"
            item.setdefault("hostOnly", False)
        if not item.get("path"):
            item["path"] = "/"
        key = (name, str(item.get("domain", "")).lower(), str(item.get("path", "/")))
        if key in seen_keys:
            full[seen_keys[key]] = item
        else:
            seen_keys[key] = len(full)
            full.append(item)

    # 只有 muse.ai / *.muse.ai 域的 Cookie 进入给上游用的 Cookie 头（其它域原样保留在 cookies_full 里）
    muse_items = [c for c in full
                  if str(c.get("domain", "")).lower().lstrip(".") == "muse.ai"
                  or str(c.get("domain", "")).lower().lstrip(".").endswith(".muse.ai")]
    for c in muse_items:
        name = c["name"]
        out[name] = {"value": c["value"],
                     "expires": _cookie_expires(c.get("expires", c.get("expirationDate")))}
    missing = [n for n in ("hatch_sess", "hatch_vml") if n not in out]
    if missing:
        raise HubError("Cookie 缺少 Muse 核心字段：%s；请从已登录 muse.ai 的 Cookie-Editor 导出 Muse Cookie" %
                       ", ".join(missing))
    return {
        "header": "; ".join("%s=%s" % (n, out[n]["value"]) for n in out),
        "cookies": {n: out[n]["value"] for n in out},
        "expires": {n: out[n]["expires"] for n in out if out[n]["expires"]},
        "cookies_full": full,
    }


def read_live_muse_cookies():
    """从本机 Muse 客户端 DPAPI 凭据解出 Cookie（仅留在服务端内存）。"""
    if not MUSE_COOKIE_SCRIPT.exists():
        raise HubError("缺少 Muse Cookie 读取脚本 muse_cookie.ps1")
    exe = shutil.which("powershell") or "powershell"
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    try:
        proc = subprocess.run(
            [exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(MUSE_COOKIE_SCRIPT)],
            capture_output=True, timeout=30, creationflags=flags)
    except subprocess.TimeoutExpired:
        raise HubError("读取本机 Muse Cookie 超时")
    except Exception as exc:
        raise HubError("读取本机 Muse Cookie 失败：%s" % exc)
    if proc.returncode != 0:
        lines = proc.stderr.decode("utf-8", "replace").strip().splitlines()
        raise HubError("读取本机 Muse Cookie 失败：%s" %
                       (lines[-1] if lines else "退出码 %s" % proc.returncode))
    try:
        data = json.loads(proc.stdout.decode("utf-8-sig", "replace"))
        receipt = data.get("receipt") or {}
        cookies_list = json.loads(base64.b64decode(receipt.get("data") or ""))
    except Exception:
        raise HubError("Muse Cookie 数据格式异常")
    if not isinstance(cookies_list, list):
        raise HubError("Muse Cookie 数据格式异常")
    return parse_cookie_input(json.dumps(cookies_list, ensure_ascii=False))


def load_video_accounts():
    d = read_json(VIDEO_ACCOUNTS_PATH, {"version": 1, "accounts": {}})
    if not isinstance(d, dict):
        d = {"version": 1, "accounts": {}}
    d.setdefault("version", 1)
    d.setdefault("accounts", {})
    return d


def load_video_jobs():
    d = read_json(VIDEO_JOBS_PATH, {"version": 1, "jobs": {}})
    if not isinstance(d, dict):
        d = {"version": 1, "jobs": {}}
    d.setdefault("version", 1)
    d.setdefault("jobs", {})
    return d


def video_import(alias=None, cookie_text=None, label=None):
    accounts = load_accounts()
    alias = (alias or accounts.get("default") or "").strip()
    if not alias:
        raise HubError("先填写绑定别名（例如 primary 或 video-a）")
    if not ALIAS_RE.match(alias):
        raise HubError("别名只能包含英文字母、数字、下划线和连字符，并以字母或数字开头")
    source = "cookie_editor" if cookie_text else "local_muse"
    parsed = parse_cookie_input(cookie_text) if cookie_text else read_live_muse_cookies()
    vmap = load_video_accounts()
    existing = (vmap.get("accounts") or {}).get(alias)
    known = (accounts.get("accounts") or {}).get(alias) or {}
    label = (label or known.get("label") or alias).strip()
    upstream_label = label if label.lower().startswith(alias.lower()) else "%s · %s" % (alias, label)
    upid = existing.get("upstream_id") if existing else None
    mode = "updated"
    if upid:
        try:
            muse2api_call("POST", "/admin/accounts/%s/cookies" % upid,
                          {"cookie_header": parsed["header"],
                           "cookies": parsed["cookies"],
                           "expires": parsed["expires"],
                           "cookies_full": parsed.get("cookies_full") or []}, timeout=20)
        except HubError as exc:
            if "404" not in str(exc):
                raise
            upid = None
    if not upid:
        resp = muse2api_call("POST", "/admin/accounts",
                             {"label": upstream_label,
                              "cookie_header": parsed["header"],
                              "cookies": parsed["cookies"],
                              "expires": parsed["expires"],
                              "cookies_full": parsed.get("cookies_full") or []}, timeout=20)
        added = resp.get("added") or []
        if not added or not added[0].get("id"):
            raise HubError("上游未返回新账号 ID")
        upid = added[0]["id"]
        if resp.get("essential_missing"):
            raise HubError("上游提示缺少核心 Cookie：%s" % ", ".join(resp["essential_missing"]))
        mode = "created"
    entry = dict(existing or {})
    entry.update({"upstream_id": upid, "label": upstream_label,
                  "imported_at": now(), "source": source})
    vmap["accounts"][alias] = entry
    save_json(VIDEO_ACCOUNTS_PATH, vmap)
    return {"ok": True, "alias": alias, "mode": mode, "source": source,
            "cookie_count": len(parsed["cookies"]), "upstream_id": upid,
            "label": upstream_label}


# ===================== 群聊模型（群主=user，管理员=DSH，成员=Muse） =====================

def _upstream_accounts():
    try:
        data = muse2api_call("GET", "/admin/accounts", timeout=10)
        return data.get("accounts") or []
    except HubError:
        return []


def _upstream_delete_account(upid):
    upid = str(upid or "").strip()
    if not upid:
        return {"deleted": False, "id": "", "reason": "没有上游账号 ID"}
    try:
        muse2api_call("DELETE", "/admin/accounts/%s" % quote(upid, safe=""), timeout=20)
        return {"deleted": True, "id": upid}
    except HubError as exc:
        if "404" in str(exc):
            return {"deleted": True, "id": upid, "note": "上游已不存在"}
        return {"deleted": False, "id": upid, "error": str(exc)}


def _quota_signature(q):
    """同一 Muse 账号的额度特征（套餐 + 重置日 + 已用百分比 + 额外额度），用来提示重复成员。"""
    q = _normalize_quota(q)
    if not q:
        return None
    parts = [q.get("tier_name"), q.get("reset_text"), q.get("percent_used"), q.get("topup_label")]
    if any(p in (None, "") for p in parts):
        return None
    return "|".join(str(p) for p in parts)


def _next_member_alias(accounts, vmap):
    i = 1
    while True:
        cand = "m%d" % i
        if cand not in accounts["accounts"] and cand not in vmap["accounts"]:
            return cand
        i += 1


def group_invite(label=None, alias=None, mode="local", cookie=None, roles=None,
                 with_session=True, notes=None, cwd=None):
    """邀请一个 Muse 入群：可选同时开通 DSH 对话（桥接会话）并接入视频通道。"""
    mode = (mode or "local").strip().lower()
    if mode not in ("local", "cookie", "browser"):
        raise HubError("入群方式只能是 local（读本机客户端）/ cookie（粘贴 Cookie）/ browser（先开专属浏览器登录）")
    accounts = load_accounts()
    vmap = load_video_accounts()
    state = load_state()
    alias = (alias or "").strip() or _next_member_alias(accounts, vmap)
    if not ALIAS_RE.match(alias):
        raise HubError("别名只能是字母/数字/_/-，最长 32 字符")
    if alias in accounts["accounts"] or alias in vmap["accounts"]:
        raise HubError("群里已经有成员叫 %s；换一个别名，或在成员卡片上「更新登录 / 合并重复」" % alias)
    if mode == "cookie" and not (cookie or "").strip():
        raise HubError("方式选了粘贴 Cookie，但内容是空的")
    label = (label or "").strip() or alias
    role_list = clean_roles(roles or (["general", "video"] if with_session else ["video"]))
    if "video" not in role_list:
        role_list.append("video")
    sid = None
    client = None
    created_bridge = False
    if with_session:
        client = get_client()
        cwd = (cwd or "").strip() or DEFAULT_CWD
        created = client.create(cwd)
        sid = created.get("sessionId") if isinstance(created, dict) else ""
        if not sid:
            raise HubError("session/create 没有返回 sessionId")
        title = "Muse · %s · %s" % (alias, label)
        try:
            client.rename(sid, title)
        except Exception:
            pass
        accounts["accounts"][alias] = {
            "label": label, "session_id": sid, "roles": role_list,
            "status": "active", "notes": (notes or "").strip(), "cwd": cwd,
            "created_at": now()}
        if not accounts.get("default"):
            accounts["default"] = alias
        created_bridge = True
    imported = None
    opened = None
    try:
        if mode == "browser":
            vmap["accounts"][alias] = {"label": label, "imported_at": now(), "source": "browser_pending"}
            save_json(VIDEO_ACCOUNTS_PATH, vmap)
            opened = open_alias_browser(alias)
        else:
            imported = video_import(alias, cookie_text=(cookie or None) if mode == "cookie" else None, label=label)
    except Exception:
        if created_bridge:
            accounts["accounts"].pop(alias, None)
            if accounts.get("default") == alias:
                accounts["default"] = next(iter(accounts["accounts"]), None)
        fresh = load_video_accounts()
        entry = (fresh.get("accounts") or {}).get(alias) or {}
        if alias in (fresh.get("accounts") or {}) and not entry.get("upstream_id"):
            fresh["accounts"].pop(alias, None)
            save_json(VIDEO_ACCOUNTS_PATH, fresh)
        raise
    boot = {"sent": False, "reason": "未开通 DSH 对话"}
    if created_bridge:
        state.setdefault("accounts", {})[alias] = {"cursor": 0, "last_checked": None, "last_reply": None}
        boot = boot_new_session(client, state, alias, sid, load_shared())
        save_json(ACCOUNTS_PATH, accounts)
        save_json(STATE_PATH, state)
    return {"ok": True, "alias": alias, "label": label, "session_id": sid,
            "upstream_id": (imported or {}).get("upstream_id"),
            "mode": mode, "boot": boot, "opened": opened, "imported": imported}


def group_remove(alias, delete_upstream=True):
    """移出群聊：删登记（桥接 + 视频通道），可选删上游账号；DSH 会话与聊天记录保留。"""
    alias = (alias or "").strip()
    if not alias:
        raise HubError("缺少成员别名")
    accounts = load_accounts()
    vmap = load_video_accounts()
    state = load_state()
    in_bridge = alias in accounts["accounts"]
    in_video = alias in (vmap.get("accounts") or {})
    if not in_bridge and not in_video:
        raise HubError("群里没有成员：%s" % alias)
    removed_upstream = []
    if in_video:
        vac = vmap["accounts"].pop(alias) or {}
        save_json(VIDEO_ACCOUNTS_PATH, vmap)
        if delete_upstream and vac.get("upstream_id"):
            removed_upstream.append(_upstream_delete_account(vac["upstream_id"]))
    if in_bridge:
        accounts["accounts"].pop(alias, None)
        if accounts.get("default") == alias:
            accounts["default"] = next(iter(accounts["accounts"]), None)
        save_json(ACCOUNTS_PATH, accounts)
    if (state.get("accounts") or {}).pop(alias, None) is not None:
        save_json(STATE_PATH, state)
    return {"removed": alias, "had_bridge": in_bridge, "had_video": in_video,
            "upstream_removed": removed_upstream}


def group_merge(keep, drop):
    """合并两个疑似同一 Muse 账号的成员：保留 keep，把 drop 的视频通道并过去并删除多余上游账号。"""
    keep = (keep or "").strip()
    drop = (drop or "").strip()
    if not keep or not drop or keep == drop:
        raise HubError("给出两个不同的成员别名：保留哪个、合并掉哪个")
    accounts = load_accounts()
    vmap = load_video_accounts()
    state = load_state()
    if drop not in accounts["accounts"] and drop not in vmap["accounts"]:
        raise HubError("群里没有成员：%s" % drop)
    if keep not in accounts["accounts"] and keep not in vmap["accounts"]:
        raise HubError("群里没有成员：%s" % keep)
    k_v = (vmap.get("accounts") or {}).get(keep)
    d_v = (vmap.get("accounts") or {}).get(drop)
    extra_upstream = []
    if d_v:
        if not k_v:
            merged = dict(d_v)
            merged["label"] = merged.get("label") or keep
            vmap["accounts"][keep] = merged
            k_v = merged
        else:
            k_src = k_v.get("source")
            d_src = d_v.get("source")
            k_ts = k_v.get("quota_checked_at") or ""
            d_ts = d_v.get("quota_checked_at") or ""
            swap = (d_src == "cookie_editor" and k_src != "cookie_editor") or \
                   (k_src == d_src and d_ts > k_ts)
            if swap:
                old_id = k_v.get("upstream_id")
                new_id = d_v.get("upstream_id")
                merged = dict(d_v)
                merged["label"] = k_v.get("label") or d_v.get("label") or keep
                if not merged.get("quota") and k_v.get("quota"):
                    merged["quota"] = k_v.get("quota")
                if old_id and old_id != new_id:
                    extra_upstream.append(old_id)
                vmap["accounts"][keep] = merged
                k_v = merged
            else:
                if d_v.get("upstream_id") and d_v.get("upstream_id") != k_v.get("upstream_id"):
                    extra_upstream.append(d_v.get("upstream_id"))
        vmap["accounts"].pop(drop, None)
        save_json(VIDEO_ACCOUNTS_PATH, vmap)
    if drop in accounts["accounts"]:
        accounts["accounts"].pop(drop, None)
        if accounts.get("default") == drop:
            accounts["default"] = keep if keep in accounts["accounts"] else next(iter(accounts["accounts"]), None)
        save_json(ACCOUNTS_PATH, accounts)
    if (state.get("accounts") or {}).pop(drop, None) is not None:
        save_json(STATE_PATH, state)
    up_results = [_upstream_delete_account(x) for x in extra_upstream if x]
    if k_v and k_v.get("upstream_id"):
        try:
            muse2api_call("PATCH", "/admin/accounts/%s" % quote(k_v["upstream_id"], safe=""),
                          {"label": k_v.get("label") or keep}, timeout=15)
        except HubError:
            pass
    return {"keep": keep, "drop": drop, "kept_upstream_id": (k_v or {}).get("upstream_id"),
            "upstream_removed": up_results}


def group_enable_chat(alias):
    """给纯视频成员开通 DSH 对话（新建桥接会话并登记）。"""
    alias = (alias or "").strip()
    accounts = load_accounts()
    vmap = load_video_accounts()
    state = load_state()
    if alias in accounts["accounts"]:
        raise HubError("%s 已经开通 DSH 对话" % alias)
    vac = (vmap.get("accounts") or {}).get(alias)
    if not vac:
        raise HubError("群里没有成员：%s" % alias)
    client = get_client()
    cwd = DEFAULT_CWD
    created = client.create(cwd)
    sid = created.get("sessionId") if isinstance(created, dict) else ""
    if not sid:
        raise HubError("session/create 没有返回 sessionId")
    label = vac.get("label") or alias
    title = "Muse · %s · %s" % (alias, label)
    try:
        client.rename(sid, title)
    except Exception:
        pass
    accounts["accounts"][alias] = {
        "label": label, "session_id": sid, "roles": ["general", "video"],
        "status": "active", "notes": "由视频成员开通 DSH 对话", "cwd": cwd, "created_at": now()}
    if not accounts.get("default"):
        accounts["default"] = alias
    state.setdefault("accounts", {})[alias] = {"cursor": 0, "last_checked": None, "last_reply": None}
    boot = boot_new_session(client, state, alias, sid, load_shared())
    save_json(ACCOUNTS_PATH, accounts)
    save_json(STATE_PATH, state)
    return {"ok": True, "alias": alias, "session_id": sid, "title": title, "boot": boot}


def _browser_exe():
    roots = [os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"),
             os.environ.get("LOCALAPPDATA")]
    rels = [
        ("Microsoft", "Edge", "Application", "msedge.exe"),
        ("Google", "Chrome", "Application", "chrome.exe"),
    ]
    for root in roots:
        if not root:
            continue
        for rel in rels:
            p = Path(root).joinpath(*rel)
            if p.exists():
                return p
    return None


def open_alias_browser(alias):
    """为每个 Muse 账号打开互相隔离的浏览器资料，避免同浏览器切号导致旧 Cookie 被注销。"""
    alias = (alias or "").strip()
    if not ALIAS_RE.match(alias):
        raise HubError("先填写有效的账号别名")
    vmap = load_video_accounts()
    accounts = load_accounts()
    if alias not in (vmap.get("accounts") or {}) and alias not in (accounts.get("accounts") or {}):
        raise HubError("别名 %s 尚未导入；先在下方导入 Cookie 后再打开它的专用浏览器" % alias)
    exe = _browser_exe()
    if not exe:
        raise HubError("找不到 Edge 或 Chrome 浏览器")
    profile_dir = BROWSER_PROFILES_DIR / alias
    profile_dir.mkdir(parents=True, exist_ok=True)
    args = [str(exe), "--user-data-dir=%s" % str(profile_dir),
            "--no-first-run", "--no-default-browser-check",
            "--new-window", "--window-size=1280,900", "https://muse.ai/"]
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    try:
        subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         close_fds=True, creationflags=flags)
    except Exception as exc:
        raise HubError("打开账号浏览器失败：%s" % exc)
    return {"ok": True, "alias": alias, "browser": exe.name, "profile_dir": str(profile_dir)}


def _cache_video_media(job):
    url = job.get("url")
    if not url:
        return
    full = url if url.startswith("http") else MUSE2API_BASE.rstrip("/") + "/" + url.lstrip("/")
    if not full.startswith(MUSE2API_BASE.rstrip("/")):
        return
    parsed = urlparse(full)
    filename = Path(parsed.path).name
    if not filename:
        return
    filename = re.sub(r"[^A-Za-z0-9_.\-]", "_", filename)
    VIDEO_MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    target = VIDEO_MEDIA_DIR / filename
    if not (target.exists() and target.stat().st_size > 0):
        r = muse2api_call("GET", parsed.path, timeout=180, stream=True)
        tmp = target.with_name(target.name + ".part")
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(65536):
                if chunk:
                    f.write(chunk)
        os.replace(tmp, target)
    job["local_url"] = "/video_media/" + filename
    job["media_file"] = filename


def _refresh_video_job(job):
    res = muse2api_call("GET", "/v1/videos/%s" % job["id"], timeout=15)
    job["status"] = res.get("status") or job.get("status")
    job["progress"] = res.get("progress", job.get("progress"))
    raw_url = res.get("url") or res.get("video", {}).get("url") or job.get("url")
    if raw_url and not raw_url.startswith("http"):
        raw_url = MUSE2API_BASE.rstrip("/") + "/" + raw_url.lstrip("/")
    job["url"] = raw_url
    job["error"] = res.get("error")
    actual = res.get("upstream_account") or res.get("account")
    job["upstream_account"] = actual
    # 账号一致性核对：实际使用的上游账号必须与所选别名绑定的上游账号一致
    try:
        vmap = load_video_accounts()
        expected = ((vmap.get("accounts") or {}).get(job.get("alias") or "") or {}).get("upstream_id")
    except Exception:
        expected = None
    if expected and actual:
        job["account_mismatch"] = (expected != actual)
        if expected != actual:
            job["account_mismatch_detail"] = "期望 %s，实际 %s" % (expected, actual)
    else:
        job["account_mismatch"] = None
    if res.get("requested_account"):
        job["requested_account"] = res.get("requested_account")
    if res.get("diag"):
        job["diag"] = res.get("diag")
    if res.get("api_prompt"):
        job["api_prompt"] = res["api_prompt"]
    if res.get("elapsed") is not None:
        job["elapsed"] = res["elapsed"]
    job["updated_at"] = now()


def video_overview(refresh=True):
    vmap = load_video_accounts()
    jobs = load_video_jobs()
    upstream_ok = True
    upstream_error = None
    up_accounts = {}
    try:
        muse2api_call("GET", "/healthz", timeout=4)
    except HubError as exc:
        upstream_ok = False
        upstream_error = str(exc)
    if upstream_ok:
        try:
            data = muse2api_call("GET", "/admin/accounts", timeout=10)
            for a in data.get("accounts") or []:
                up_accounts[a.get("id")] = {"ok": a.get("ok"), "note": a.get("note"),
                                            "label": a.get("label"),
                                            "enabled": a.get("enabled", True),
                                            "needs_reauth": a.get("needs_reauth"),
                                            "cookies_imported_at": a.get("created_at"),
                                            "expires_at": a.get("expires_at"),
                                            "quota": a.get("quota")}
        except HubError as exc:
            upstream_error = str(exc)
    changed = False
    for job in list(jobs["jobs"].values()):
        if refresh and job.get("status") not in ("completed", "failed", "canceled"):
            try:
                _refresh_video_job(job)
                changed = True
            except HubError as exc:
                job["upstream_error"] = str(exc)
        if job.get("status") == "completed" and job.get("url") and not job.get("local_url"):
            try:
                _cache_video_media(job)
                changed = True
            except HubError as exc:
                job["cache_error"] = str(exc)
    if changed:
        save_json(VIDEO_JOBS_PATH, jobs)
    rows = []
    sigs = {}
    for alias, info in (vmap.get("accounts") or {}).items():
        up = up_accounts.get(info.get("upstream_id")) or {}
        quota = _normalize_quota(info.get("quota")) or _normalize_quota(up.get("quota"))
        sig = _quota_signature(quota)
        if sig and info.get("upstream_id"):
            sigs.setdefault(sig, []).append(alias)
    for alias, info in (vmap.get("accounts") or {}).items():
        up = up_accounts.get(info.get("upstream_id")) or {}
        quota = _normalize_quota(info.get("quota")) or _normalize_quota(up.get("quota"))
        sig = _quota_signature(quota)
        dups = [x for x in sigs.get(sig, []) if x != alias] if sig else []
        rows.append({**info, "alias": alias, "upstream_ok": up.get("ok"),
                     "upstream_label": up.get("label"),
                     "duplicate_of": dups[0] if dups else None,
                     "duplicate_aliases": dups,
                     "note": up.get("note"), "enabled": up.get("enabled", True),
                     "needs_reauth": up.get("needs_reauth"),
                     "upstream_ok_state": up.get("ok"),
                     "cookies_imported_at": up.get("cookies_imported_at"),
                     "cookies_expires_at": up.get("expires_at"),
                     "quota": quota,
                     "quota_error": info.get("quota_error"),
                     "quota_checked_at": info.get("quota_checked_at") or (quota or {}).get("fetched_ts")})
    job_list = sorted(jobs["jobs"].values(),
                      key=lambda j: j.get("created_at") or 0, reverse=True)[:50]
    return {"upstream_ok": upstream_ok, "upstream_error": upstream_error,
            "accounts": rows, "jobs": job_list,
            "media_dir": str(VIDEO_MEDIA_DIR)}


def _normalize_quota(q):
    """把上游 quota 统一成页面 quotaHtml 能直接渲染的结构。"""
    if not isinstance(q, dict) or q.get("weekly_used_pct") is None:
        return None
    pct = q.get("weekly_used_pct")
    extra = []
    if q.get("extra_used_pct") is not None:
        extra.append("已使用 %s%%" % q.get("extra_used_pct"))
    if q.get("extra_left"):
        extra.append(str(q.get("extra_left")))
    return {
        "source": "upstream",
        "tier_name": q.get("plan") or q.get("tier_name") or "",
        "percent_used": pct,
        "used_label": "已使用 %s%%" % pct,
        "reset_text": q.get("weekly_reset") or q.get("reset_text") or "",
        "topup_label": " · ".join(extra),
        "extra_expires": q.get("extra_expires"),
        "raw": q.get("raw"),
        "fetched_ts": q.get("checked_at") or q.get("fetched_ts") or int(time.time()),
        "fetched_at": q.get("fetched_at") or "",
    }


def video_quota(alias):
    """通过上游浏览器打开 muse.ai 设置面板读取额度（不需要登录本地 Muse 客户端）。"""
    alias = (alias or "").strip()
    vmap = load_video_accounts()
    acc = (vmap.get("accounts") or {}).get(alias)
    if acc is None:
        raise HubError("未知视频账号别名：%s" % alias)
    aid = acc.get("upstream_id")
    if not aid:
        raise HubError("别名 %s 还没有上游账号 ID；先导入 Cookie" % alias)
    try:
        q = muse2api_call("POST", "/admin/accounts/%s/quota" % aid, timeout=240)
    except HubError as exc:
        acc["quota_error"] = str(exc)
        acc["quota_checked_at"] = now()
        save_json(VIDEO_ACCOUNTS_PATH, vmap)
        raise
    quota = _normalize_quota(q)
    if not quota:
        err = "额度面板未读到有效数据；旧缓存未覆盖"
        acc["quota_error"] = err
        acc["quota_checked_at"] = now()
        save_json(VIDEO_ACCOUNTS_PATH, vmap)
        raise HubError(err)
    acc["quota"] = quota
    acc["quota_checked_at"] = now()
    acc.pop("quota_error", None)
    save_json(VIDEO_ACCOUNTS_PATH, vmap)
    return quota


def _job_media_name(job):
    name = job.get("media_file")
    if name:
        return os.path.basename(str(name))
    for key in ("url", "local_url"):
        u = job.get(key) or ""
        if u:
            name = os.path.basename(urlparse(u).path)
            if name:
                return name
    return ""


def video_delete(job_id):
    """删除一条已结束的视频任务：上游任务记录 + 上游媒体文件 + Hub 本地缓存。"""
    job_id = (job_id or "").strip()
    if not job_id:
        raise HubError("缺少任务 ID")
    jobs = load_video_jobs()
    job = (jobs.get("jobs") or {}).get(job_id)
    if not job:
        raise HubError("任务不存在：%s" % job_id)
    if job.get("status") in ("queued", "processing"):
        raise HubError("任务还在%s，等它结束再删" % ("排队" if job.get("status") == "queued" else "生成中"))
    errors = []
    media_removed = []
    try:
        muse2api_call("DELETE", "/admin/tasks/%s" % quote(job_id, safe=""), timeout=15)
    except HubError as exc:
        if "404" not in str(exc):
            errors.append("上游任务记录：%s" % exc)
    name = _job_media_name(job)
    if name and "/" not in name and "\\" not in name and ".." not in name:
        try:
            muse2api_call("DELETE", "/admin/media/%s" % quote(name, safe=""), timeout=15)
            media_removed.append("upstream:" + name)
        except HubError as exc:
            if "404" not in str(exc):
                errors.append("上游媒体：%s" % exc)
        local = VIDEO_MEDIA_DIR / name
        if local.is_file():
            try:
                local.unlink()
                media_removed.append("hub:" + name)
            except OSError as exc:
                errors.append("本地缓存：%s" % exc)
    jobs["jobs"].pop(job_id, None)
    save_json(VIDEO_JOBS_PATH, jobs)
    return {"deleted": True, "id": job_id, "media_removed": media_removed, "errors": errors}


def video_generate(prompt, duration=5, size="16:9", model="muse-video", alias=None,
                   images=None, videos=None, audios=None, files=None,
                   extra=None, timeout=None, requested_by="hub"):
    prompt = (prompt or "").strip()
    if not prompt:
        raise HubError("提示词为空")
    try:
        duration = int(duration or 5)
    except (TypeError, ValueError):
        raise HubError("时长必须是数字")
    if duration < 1 or duration > 15:
        raise HubError("时长需在 1-15 秒内（Muse 常用 5/6/8/10 秒）")
    size = str(size or "16:9").strip()
    if size not in ("16:9", "9:16", "1:1", "4:3", "3:4", "21:9"):
        raise HubError("画幅需为 16:9 / 9:16 / 1:1 等")
    payload = {"prompt": prompt, "model": model or "muse-video",
               "duration": duration, "size": size}
    # 把所选账号别名传给上游：上游按别名锁定账号，不再由账号池自行挑选
    if alias:
        payload["account"] = str(alias)
    if images:
        payload["images"] = images
    if videos:
        payload["videos"] = videos
    if audios:
        payload["audios"] = audios
    if files:
        payload["files"] = files
    if extra:
        payload["extra"] = str(extra)
    if timeout:
        payload["timeout"] = int(timeout)
    res = muse2api_call("POST", "/v1/videos", payload, timeout=30)
    tid = res.get("task_id") or res.get("id")
    if not tid:
        raise HubError("上游创建任务未返回 task id")
    jobs = load_video_jobs()
    job = {"id": tid, "alias": alias or "", "prompt": prompt, "duration": duration,
           "size": size, "model": payload["model"], "status": res.get("status") or "queued",
           "progress": res.get("progress", 10),
           "created_at": res.get("created_at") or int(time.time()),
           "updated_at": now(), "url": None, "local_url": None, "error": None,
           "requested_by": requested_by}
    jobs["jobs"][tid] = job
    save_json(VIDEO_JOBS_PATH, jobs)
    return job


def wait_video_job(task_id, wait_seconds=600):
    deadline = time.time() + max(1, int(wait_seconds))
    while True:
        ov = video_overview(refresh=True)
        job = next((j for j in ov.get("jobs", []) if j.get("id") == task_id), None)
        if not job:
            raise HubError("找不到视频任务：%s" % task_id)
        if job.get("status") in ("completed", "failed", "canceled"):
            return job
        if time.time() >= deadline:
            return job
        time.sleep(3)


SHARED_PATH = HUB_DIR / "shared.json"
DEFAULT_SHARED = {
    "version": 1,
    "enabled": False,
    "repo": "",
    "branch": "main",
    "boot_path": "BOOT.md",
    "memory_path": "memory/MEMORY.md",
    "local_path": str(ROOT / "shared-library"),
    "inject_on_dispatch": True,
    "inject_on_send": False,
    "boot_on_new": True,
}


def load_shared():
    d = read_json(SHARED_PATH, {})
    out = dict(DEFAULT_SHARED)
    if isinstance(d, dict):
        out.update({k: v for k, v in d.items() if k in DEFAULT_SHARED})
    return out


def _git_brief(local_path):
    p = Path(local_path or "")
    info = {"exists": p.is_dir(), "is_git": (p / ".git").exists(),
            "commit": None, "branch": None, "boot_exists": None, "memory_exists": None}
    if not info["exists"]:
        return info
    shared = load_shared()
    for key, field in (("boot_exists", shared.get("boot_path") or "BOOT.md"),
                       ("memory_exists", shared.get("memory_path") or "memory/MEMORY.md")):
        info[key] = (p / field).exists()
    if info["is_git"]:
        for key, args in (("commit", ["git", "-C", str(p), "rev-parse", "--short", "HEAD"]),
                          ("branch", ["git", "-C", str(p), "rev-parse", "--abbrev-ref", "HEAD"])):
            try:
                r = subprocess.run(args, capture_output=True, text=True, timeout=4)
                info[key] = r.stdout.strip() if r.returncode == 0 else None
            except Exception:
                pass
    return info


def shared_status():
    shared = load_shared()
    return {"config": shared, "local": _git_brief(shared.get("local_path"))}


def shared_header(shared):
    repo = str(shared.get("repo") or "").rstrip("/")
    branch = shared.get("branch") or "main"
    boot = shared.get("boot_path") or "BOOT.md"
    memory = shared.get("memory_path") or "memory/MEMORY.md"
    return "\n".join([
        "【共享库必读 · 所有 Muse 先读】",
        "GitHub：%s（分支 %s）" % (repo, branch),
        "顺序：%s → %s → 本次任务相关 skills/*/SKILL.md" % (boot, memory),
        "入口：%s/blob/%s/%s" % (repo, branch, boot),
        "读法：git clone/pull 到你的工作目录，或直接打开上面链接。",
        "读完在回复/交付首行写：共享库已读 (rev=短哈希)；读不到就明确写“共享库不可达”，不要编造。",
        "禁止把任何 Token、密码、Cookie 写进仓库或消息。",
    ])


def boot_text(shared):
    return shared_header(shared) + "\n\n【启动确认】这是新桥接会话的首次启动。读完共享库后，只回复一行：共享库已就绪 (rev=<短哈希>)。"


def boot_new_session(client, state, alias, sid, shared):
    if not (shared.get("enabled") and shared.get("boot_on_new")):
        return {"sent": False, "reason": "disabled"}
    try:
        client.prompt(sid, boot_text(shared))
        state.setdefault("accounts", {}).setdefault(alias, {})["last_boot_at"] = now()
        return {"sent": True}
    except Exception as exc:
        return {"sent": False, "error": str(exc)}


def get_account(accounts, alias):
    if alias not in accounts["accounts"]:
        known = "、".join(accounts["accounts"].keys()) or "（空）"
        raise HubError("没有账号别名 %s；现有：%s" % (alias, known))
    return accounts["accounts"][alias]


def clean_roles(raw):
    if isinstance(raw, (list, tuple)):
        items = [str(x).strip() for x in raw]
    else:
        items = [x.strip() for x in str(raw or "").split(",")]
    out = []
    for x in items:
        if x and x not in out:
            out.append(x)
    return out or ["general"]


def get_launch_token():
    token = os.environ.get("DSH_LAUNCH_TOKEN", "").strip()
    if token:
        return token
    candidates = []
    env_file = os.environ.get("DSH_WEB_URL_FILE")
    if env_file:
        candidates.append(Path(env_file))
    candidates.append(Path.home() / ".dsh" / "web-url.txt")
    for path in candidates:
        if path.exists():
            raw = path.read_text(encoding="utf-8", errors="ignore")
            m = re.search(r"[?&]token=([^&\s#]+)", raw)
            if m:
                return m.group(1)
    raw = os.environ.get("DSH_WEB_URL", "")
    m = re.search(r"[?&]token=([^&\s#]+)", raw)
    if m:
        return m.group(1)
    raise HubError("找不到 DSH launch token；请设置 DSH_WEB_URL_FILE 指向 web-url.txt")


class DSHClient:
    def __init__(self):
        self.base = os.environ.get("DSH_API_BASE", "http://127.0.0.1:3080").rstrip("/")
        self.session = requests.Session()
        token = get_launch_token()
        r = self.session.get(self.base + "/?token=" + token, allow_redirects=False, timeout=20)
        if r.status_code not in (302, 303):
            raise HubError("DSH token 交换失败：HTTP %s" % r.status_code)

    def call(self, method, args):
        body = {
            "type": "client-request",
            "rpcId": "musehub-" + uuid.uuid4().hex[:10],
            "method": method,
            "payload": {"args": args},
        }
        try:
            r = self.session.post(self.base + "/api/" + method, json=body, timeout=90)
        except requests.RequestException as exc:
            raise HubError("连接 DSH API 失败：%s" % exc)
        if r.status_code >= 400:
            raise HubError("DSH API %s HTTP %s" % (method, r.status_code))
        try:
            d = r.json()
        except Exception:
            raise HubError("DSH API %s 返回非 JSON" % method)
        res = d.get("result") or {}
        if not res.get("ok"):
            err = res.get("error") or {}
            raise HubError("DSH RPC %s 失败：%s %s" % (method, err.get("code"), err.get("message")))
        return res.get("value")

    def state(self, sid):
        return self.call("session/state", {"request": {"sessionId": sid}})

    def events(self, sid, through=-1, max_messages=120):
        return self.call("session/events", {"request": {
            "address": {"kind": "session", "sessionId": sid},
            "throughSeq": through, "maxMessages": max_messages}})

    def prompt(self, sid, text):
        return self.call("session/prompt", {"request": {
            "requestId": "musehub-" + uuid.uuid4().hex[:12],
            "sessionId": sid, "mode": "queue",
            "content": [{"type": "text", "text": text}]}})

    def create(self, cwd, session_id=None):
        req = {"cwd": cwd}
        if session_id:
            req["sessionId"] = session_id
        return self.call("session/create", {"request": req})

    def rename(self, sid, title):
        return self.call("session/rename", {"request": {"sessionId": sid, "title": title}})


_CLIENT = None


def get_client(force=False):
    global _CLIENT
    if force or _CLIENT is None:
        _CLIENT = DSHClient()
    return _CLIENT


def part_text(p):
    t = p.get("type")
    if t == "text":
        return p.get("text", "")
    if t == "image":
        return "[image %s %s]" % (p.get("mediaType") or "", p.get("name") or "")
    if t == "file":
        return "[file receipt=%s]" % (p.get("receiptId") or "")
    return "[%s]" % t


def extract_messages(value):
    out = []
    for rec in (value or {}).get("records") or []:
        ev = rec.get("event") or rec
        data = ev.get("data") or {}
        mt = ev.get("type") or ""
        msg = data.get("message")
        if msg is None and mt == "user/message":
            msg = {"role": "user", "content": data.get("content") or []}
        if msg and msg.get("role") in ("user", "assistant"):
            parts = []
            for p in msg.get("content") or []:
                if p.get("type") == "reasoning":
                    continue
                parts.append(part_text(p))
            out.append({"seq": ev.get("seq"), "role": msg.get("role"),
                        "text": "\n".join(parts), "type": mt})
    out.sort(key=lambda r: int(r.get("seq") or 0))
    return out


def poll_alias(client, accounts, state, jobs, alias, max_messages=120):
    acc = get_account(accounts, alias)
    sid = acc["session_id"]
    st = state.setdefault("accounts", {}).setdefault(alias, {})
    live = client.state(sid)
    saved = int(st.get("cursor") or 0)
    through = int(live.get("cursor") or 0)
    if through > saved:
        ev = client.events(sid, through, max_messages)
        recs = extract_messages(ev)
    else:
        ev = {"cursor": through, "records": [], "hasMore": False}
        recs = []
    new_msgs = []
    for r in recs:
        seq = int(r.get("seq") or 0)
        if seq > saved and r.get("role") == "assistant" and (r.get("text") or "").strip():
            new_msgs.append(r)
            for job_id in DELIVERY_RE.findall(r.get("text") or ""):
                for j in (jobs.get("jobs") or {}).values():
                    if j.get("account") == alias and j.get("job") == job_id and j.get("status") != "delivered":
                        j["status"] = "delivered"
                        j["delivered_at"] = now()
                        j["delivered_seq"] = seq
    max_seq = int(live.get("cursor") or 0)
    for r in recs:
        max_seq = max(max_seq, int(r.get("seq") or 0))
    if recs or live.get("cursor") is not None:
        st["cursor"] = max(saved, max_seq)
    st["last_checked"] = now()
    if new_msgs:
        last = new_msgs[-1]
        st["last_reply"] = {"seq": last.get("seq"), "preview": (last.get("text") or "")[:400], "at": now()}
    return {"live": live, "new": new_msgs, "saved_before": saved, "has_more": ev.get("hasMore", False)}


def prepare_text(text, alias, job, boot_block=None):
    text = (text or "").strip()
    if not text:
        raise HubError("消息内容为空")
    parts = []
    if job and not text.lstrip().startswith("【MUSE"):
        parts.append("【MUSE 派单 account=%s job=%s】" % (alias, job))
    if boot_block and "共享库必读" not in text:
        parts.append(boot_block)
    parts.append(text)
    return "\n\n".join(parts)


def send_to_alias(client, accounts, state, jobs, alias, text, job=None, file_hint=None, with_boot=False):
    acc = get_account(accounts, alias)
    if acc.get("status", "active") != "active":
        raise HubError("账号 %s 当前是 %s，先用 toggle 启用" % (alias, acc.get("status")))
    shared = load_shared()
    boot_block = shared_header(shared) if with_boot and shared.get("enabled") else None
    payload = prepare_text(text, alias, job, boot_block)
    res = client.prompt(acc["session_id"], payload)
    st = state.setdefault("accounts", {}).setdefault(alias, {})
    st["last_sent"] = {"at": now(), "job": job or None, "boot": bool(boot_block), "preview": payload[:300]}
    if boot_block:
        st["last_boot_at"] = now()
    if job:
        key = alias + ":" + job
        jobs.setdefault("jobs", {})[key] = {
            "job": job, "account": alias, "session_id": acc["session_id"],
            "status": "dispatched", "at": now(), "file": file_hint or None,
            "boot": bool(boot_block), "preview": payload[:300],
        }
    return {"alias": alias, "session_id": acc["session_id"], "job": job,
            "boot": bool(boot_block), "response": res, "text_preview": payload[:300]}


def select_account(client, accounts, role=None):
    candidates = []
    for alias, acc in accounts["accounts"].items():
        if acc.get("status", "active") != "active":
            continue
        roles = acc.get("roles") or []
        if role and role not in roles and "general" not in roles:
            continue
        try:
            live = client.state(acc["session_id"])
        except Exception:
            continue
        q = len(live.get("queue") or [])
        # 空闲优先；同为空闲时，专项角色优先于 general，再比队列，最后按别名。
        score = (1 if live.get("running") else 0,
                 0 if (not role or role in roles) else 1, q, alias)
        candidates.append((score, alias))
    if not candidates:
        raise HubError("没有可用账号（检查 status 与 roles）")
    candidates.sort(key=lambda x: x[0])
    return candidates[0][1]


def live_or_error(client, sid):
    try:
        return client.state(sid), None
    except Exception as exc:
        return None, str(exc)


def build_overview():
    accounts = load_accounts()
    vmap = load_video_accounts()
    state = load_state()
    jobs = load_jobs()
    client = None
    client_error = None
    try:
        client = get_client()
    except Exception as exc:
        client_error = str(exc)
    up_quota = {}
    try:
        up = muse2api_call("GET", "/admin/accounts", timeout=6)
        for a in up.get("accounts") or []:
            q = _normalize_quota(a.get("quota"))
            if q:
                up_quota[a.get("id")] = q
    except Exception:
        pass
    rows = []
    for alias, acc in accounts["accounts"].items():
        live, err = live_or_error(client, acc["session_id"]) if client else (None, client_error)
        st = state.get("accounts", {}).get(alias, {})
        vac = (vmap.get("accounts") or {}).get(alias) or {}
        vq = _normalize_quota(vac.get("quota")) or up_quota.get(vac.get("upstream_id"))
        acc_jobs = [j for j in (jobs.get("jobs") or {}).values() if j.get("account") == alias]
        acc_jobs.sort(key=lambda x: x.get("at") or "", reverse=True)
        rows.append({
            "alias": alias, "label": acc.get("label") or alias,
            "session_id": acc.get("session_id"), "roles": acc.get("roles") or [],
            "status": acc.get("status", "active"), "notes": acc.get("notes") or "",
            "is_default": accounts.get("default") == alias,
            "live": live, "error": err, "last_reply": st.get("last_reply"),
            "last_checked": st.get("last_checked"), "last_boot_at": st.get("last_boot_at"),
            "quota": vq or st.get("quota"),
            "quota_error": vac.get("quota_error") or (None if vq else st.get("quota_error")),
            "has_video": bool(vac),
            "muse_uid": acc.get("muse_uid"),
            "video_only": False,
            "video_source": vac.get("source"),
            "upstream_id": vac.get("upstream_id"),
            "jobs": acc_jobs[:5],
        })
    for alias, vac in (vmap.get("accounts") or {}).items():
        if alias in accounts["accounts"]:
            continue
        st = state.get("accounts", {}).get(alias, {})
        vq = _normalize_quota(vac.get("quota")) or up_quota.get(vac.get("upstream_id"))
        rows.append({
            "alias": alias, "label": vac.get("label") or alias,
            "session_id": None, "roles": ["video"],
            "status": "video_only",
            "notes": "纯视频账号（未建桥接会话，仅用于视频生成与额度）",
            "is_default": False, "live": None, "error": None,
            "last_reply": None, "last_checked": st.get("last_checked"),
            "last_boot_at": st.get("last_boot_at"),
            "quota": vq or st.get("quota"),
            "quota_error": vac.get("quota_error") or (None if vq else st.get("quota_error")),
            "has_video": True,
            "muse_uid": vac.get("muse_uid"),
            "video_only": True,
            "video_source": vac.get("source"),
            "upstream_id": vac.get("upstream_id"),
            "jobs": [],
        })
    all_jobs = list((jobs.get("jobs") or {}).values())
    all_jobs.sort(key=lambda x: x.get("at") or "", reverse=True)
    return {"default": accounts.get("default"), "accounts": rows,
            "jobs": all_jobs[:50], "client_error": client_error,
            "shared": shared_status(), "server_time": now()}


def poll_all(alias_list=None):
    accounts = load_accounts()
    state = load_state()
    jobs = load_jobs()
    client = get_client()
    targets = alias_list or [a for a, acc in accounts["accounts"].items()
                             if acc.get("status", "active") == "active"]
    out = {}
    for alias in targets:
        try:
            out[alias] = {"ok": True, **poll_alias(client, accounts, state, jobs, alias)}
        except Exception as exc:
            out[alias] = {"ok": False, "error": str(exc)}
    save_json(STATE_PATH, state)
    save_json(JOBS_PATH, jobs)
    return out


def cmd_list(args):
    accounts = load_accounts()
    if not accounts["accounts"]:
        print("还没有登记任何账号。用 new/bind 添加。")
        return
    for alias, acc in accounts["accounts"].items():
        star = "*" if accounts.get("default") == alias else " "
        print("%s %-12s %-8s roles=%-22s %s  session=%s" % (
            star, alias, acc.get("status", "active"),
            ",".join(acc.get("roles") or []), acc.get("label") or "", acc.get("session_id")))


def cmd_status(args):
    accounts = load_accounts()
    client = get_client()
    if args.json:
        print(json.dumps(build_overview(), ensure_ascii=False, indent=2))
        return
    print("%-12s %-8s %-8s %-5s %-7s %s" % ("别名", "状态", "DSH", "队列", "运行", "会话ID"))
    for alias, acc in accounts["accounts"].items():
        try:
            live = client.state(acc["session_id"])
            dsh = "ok"
            q = len(live.get("queue") or [])
            running = "yes" if live.get("running") else "no"
        except Exception as exc:
            dsh, q, running = "err", "-", "-"
            print("# %s: %s" % (alias, exc))
        print("%-12s %-8s %-8s %-5s %-7s %s" % (
            alias, acc.get("status", "active"), dsh, q, running, acc.get("session_id")))


def cmd_send(args):
    accounts = load_accounts()
    state = load_state()
    jobs = load_jobs()
    client = get_client()
    text = args.text or ""
    if args.file:
        text = Path(args.file).read_text(encoding="utf-8")
    if not text.strip():
        raise HubError("send 需要文本或 --file")
    alias = args.target
    if alias == "auto":
        alias = select_account(client, accounts, args.role)
        print("auto → %s" % alias)
    if alias == "all":
        targets = [a for a, acc in accounts["accounts"].items() if acc.get("status", "active") == "active"]
    else:
        targets = [alias]
    shared = load_shared()
    with_boot = args.boot if args.boot is not None else bool(shared.get("enabled") and shared.get("inject_on_send"))
    for a in targets:
        try:
            r = send_to_alias(client, accounts, state, jobs, a, text, job=args.job or None,
                              file_hint=args.file, with_boot=with_boot)
            print("已发送 → %s (%s)%s%s" % (a, r["session_id"], " job=" + args.job if args.job else "",
                                           " [含共享库必读]" if r.get("boot") else ""))
        except HubError as exc:
            if len(targets) == 1:
                raise
            print("失败 → %s: %s" % (a, exc))
    save_json(STATE_PATH, state)
    save_json(JOBS_PATH, jobs)


def cmd_dispatch(args):
    accounts = load_accounts()
    state = load_state()
    jobs = load_jobs()
    client = get_client()
    text = Path(args.file).read_text(encoding="utf-8")
    if not text.strip():
        raise HubError("派单文件为空：%s" % args.file)
    targets = [args.to]
    if args.to == "auto":
        targets = [select_account(client, accounts, args.role)]
        print("auto → %s" % targets[0])
    elif "," in args.to:
        targets = [x.strip() for x in args.to.split(",") if x.strip()]
    shared = load_shared()
    with_boot = args.boot if args.boot is not None else bool(shared.get("enabled") and shared.get("inject_on_dispatch"))
    for alias in targets:
        existing = jobs.get("jobs", {}).get(alias + ":" + args.job)
        if existing and not args.force:
            print("跳过：job=%s 已派给 %s（%s）；加 --force 可重派" % (
                args.job, alias, existing.get("status")))
            continue
        r = send_to_alias(client, accounts, state, jobs, alias, text, job=args.job,
                          file_hint=str(Path(args.file).resolve()), with_boot=with_boot)
        print("已派单 → %s (%s) job=%s%s" % (alias, r["session_id"], args.job,
                                             " [含共享库必读]" if r.get("boot") else ""))
    save_json(STATE_PATH, state)
    save_json(JOBS_PATH, jobs)


def cmd_poll(args):
    accounts = load_accounts()
    targets = args.aliases or [a for a, acc in accounts["accounts"].items()
                               if acc.get("status", "active") == "active"]
    results = poll_all(targets)
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return
    any_new = False
    for alias, res in results.items():
        if not res.get("ok"):
            print("! %s: %s" % (alias, res.get("error")))
            continue
        for m in res.get("new") or []:
            any_new = True
            print("\n=== %s · seq %s ===\n%s" % (alias, m.get("seq"), m.get("text")))
    if not any_new:
        print("没有新回复")


def cmd_new(args):
    accounts = load_accounts()
    state = load_state()
    jobs = load_jobs()
    alias = args.alias
    if not ALIAS_RE.match(alias):
        raise HubError("别名只能是字母/数字/_/-，最长 32 字符")
    if alias in accounts["accounts"]:
        raise HubError("别名已存在：%s；换一个或先 rm" % alias)
    client = get_client()
    cwd = args.cwd or DEFAULT_CWD
    res = client.create(cwd)
    sid = res.get("sessionId") if isinstance(res, dict) else str(res or "")
    if not sid:
        raise HubError("session/create 没有返回 sessionId：%r" % (res,))
    label = args.label or alias
    title = "Muse · %s · %s" % (alias, label)
    try:
        client.rename(sid, title)
    except Exception as exc:
        print("提示：会话已创建，但改名失败（可在 DSH 界面手动改名）：%s" % exc)
    accounts["accounts"][alias] = {
        "label": label, "session_id": sid,
        "roles": clean_roles(args.roles), "status": "active",
        "notes": args.notes or "", "cwd": cwd, "created_at": now(),
    }
    if not accounts.get("default"):
        accounts["default"] = alias
    state.setdefault("accounts", {})[alias] = {"cursor": 0, "last_checked": None, "last_reply": None}
    boot = boot_new_session(client, state, alias, sid, load_shared())
    save_json(ACCOUNTS_PATH, accounts)
    save_json(STATE_PATH, state)
    save_json(JOBS_PATH, jobs)
    print("已创建并登记 %s" % alias)
    print("DSH 桥接会话：%s" % sid)
    print("DSH 会话标题：%s" % title)
    print("首次读取共享库：%s" % ("已发送" if boot.get("sent") else "未发送（%s）" % (boot.get("error") or boot.get("reason"))))
    print("下一步：在该 Muse 账号的连接器里接入这个 DSH 会话（或把会话 ID 填进连接器）。")


def cmd_bind(args):
    accounts = load_accounts()
    state = load_state()
    alias = args.alias
    if not ALIAS_RE.match(alias):
        raise HubError("别名只能是字母/数字/_/-，最长 32 字符")
    acc = accounts["accounts"].get(alias)
    if acc is None:
        acc = {"label": args.label or alias, "roles": clean_roles("general"),
               "status": "active", "notes": "", "created_at": now()}
        accounts["accounts"][alias] = acc
    acc["session_id"] = args.session
    if args.label:
        acc["label"] = args.label
    if args.roles:
        acc["roles"] = clean_roles(args.roles)
    if args.notes is not None:
        acc["notes"] = args.notes
    if not accounts.get("default"):
        accounts["default"] = alias
    state.setdefault("accounts", {})[alias] = {"cursor": args.cursor, "last_checked": None, "last_reply": None}
    shared = load_shared()
    with_boot = args.boot if args.boot is not None else bool(shared.get("enabled") and shared.get("boot_on_new"))
    boot = {"sent": False, "reason": "disabled"}
    if with_boot:
        boot = boot_new_session(get_client(), state, alias, args.session, shared)
    save_json(ACCOUNTS_PATH, accounts)
    save_json(STATE_PATH, state)
    print("已绑定 %s ↔ %s" % (alias, args.session))
    print("首次读取共享库：%s" % ("已发送" if boot.get("sent") else "未发送（%s）" % (boot.get("error") or boot.get("reason"))))


def cmd_use(args):
    accounts = load_accounts()
    get_account(accounts, args.alias)
    accounts["default"] = args.alias
    save_json(ACCOUNTS_PATH, accounts)
    print("默认账号：%s" % args.alias)


def cmd_toggle(args):
    accounts = load_accounts()
    acc = get_account(accounts, args.alias)
    acc["status"] = "paused" if acc.get("status", "active") == "active" else "active"
    save_json(ACCOUNTS_PATH, accounts)
    print("%s → %s" % (args.alias, acc["status"]))


def cmd_rm(args):
    accounts = load_accounts()
    if args.alias not in accounts["accounts"]:
        raise HubError("没有别名：%s" % args.alias)
    del accounts["accounts"][args.alias]
    if accounts.get("default") == args.alias:
        accounts["default"] = next(iter(accounts["accounts"]), None)
    save_json(ACCOUNTS_PATH, accounts)
    print("已移除 %s（只删登记，不删 DSH 会话和聊天记录）" % args.alias)


def cmd_shared(args):
    shared = load_shared()
    changed = False
    for key in ("repo", "branch", "local_path", "boot_path", "memory_path"):
        val = getattr(args, key, None)
        if val is not None:
            shared[key] = val.strip()
            changed = True
    for key in ("enabled", "inject_on_dispatch", "inject_on_send", "boot_on_new"):
        val = getattr(args, key, None)
        if val is not None:
            shared[key] = bool(val)
            changed = True
    if changed:
        save_json(SHARED_PATH, shared)
    status = shared_status()
    if args.json:
        print(json.dumps(status, ensure_ascii=False, indent=2))
        return
    cfg, local = status["config"], status["local"]
    print("共享库：%s" % ("启用" if cfg.get("enabled") else "停用"))
    print("仓库：%s（分支 %s）" % (cfg.get("repo"), cfg.get("branch")))
    print("本地克隆：%s" % cfg.get("local_path"))
    print("本地状态：exists=%s git=%s commit=%s branch=%s" % (
        local.get("exists"), local.get("is_git"), local.get("commit"), local.get("branch")))
    print("入口文件：%s=%s  记忆=%s=%s" % (
        cfg.get("boot_path"), "有" if local.get("boot_exists") else "缺失",
        cfg.get("memory_path"), "有" if local.get("memory_exists") else "缺失"))
    print("注入：派单=%s 发消息=%s 新建账号首次问候=%s" % (
        cfg.get("inject_on_dispatch"), cfg.get("inject_on_send"), cfg.get("boot_on_new")))


def cmd_sync(args):
    res = muse_sync(args.alias or None)
    if getattr(args, "json", False):
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return
    q = res["quota"]
    print("已把本机 Muse 登录绑定到账号 %s（Muse UID %s）" % (res["alias"], res["muse_uid"]))
    print("%s：%s；%s；%s" % (q.get("tier_name"), q.get("used_label"),
                             q.get("reset_text"), q.get("topup_label")))


def cmd_quota(args):
    q = refresh_quota(args.alias)
    if getattr(args, "json", False):
        print(json.dumps(q, ensure_ascii=False, indent=2))
        return
    print("%s（%s）" % (args.alias, q.get("tier_name")))
    print("周额度：%s；%s" % (q.get("used_label"), q.get("reset_text")))
    if q.get("topup_label"):
        print("额外额度：%s" % q.get("topup_label"))


def cmd_video_import(args):
    cookie_text = None
    if getattr(args, "cookie_file", None):
        try:
            cookie_text = Path(args.cookie_file).read_text(encoding="utf-8")
        except OSError as exc:
            raise HubError("读取 Cookie 文件失败：%s" % exc)
    res = video_import(getattr(args, "alias", None) or None,
                       cookie_text=cookie_text, label=getattr(args, "label", None) or None)
    if getattr(args, "json", False):
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return
    print("已%s视频账号：%s（上游 ID %s，%s 条 Cookie，来源：%s）" % (
        "更新" if res.get("mode") == "updated" else "导入", res.get("alias"),
        res.get("upstream_id"), res.get("cookie_count"),
        "Cookie-Editor" if res.get("source") == "cookie_editor" else "本机 Muse"))


def cmd_video_gen(args):
    prompt = getattr(args, "prompt", None) or ""
    if getattr(args, "file", None):
        try:
            prompt = Path(args.file).read_text(encoding="utf-8")
        except OSError as exc:
            raise HubError("读取提示词文件失败：%s" % exc)
    job = video_generate(prompt, duration=args.duration, size=args.size,
                         model=args.model, alias=args.alias or None,
                         images=args.image or None, extra=args.extra or None,
                         timeout=args.video_timeout or None, requested_by="dsh")
    if args.wait:
        job = wait_video_job(job["id"], args.wait)
    if getattr(args, "json", False):
        print(json.dumps(job, ensure_ascii=False, indent=2))
        return
    print("任务 %s：%s（进度 %s%%）" % (job.get("id"), job.get("status"), job.get("progress")))
    if job.get("status") == "completed":
        video_url = job.get("url") or ""
        if video_url and not video_url.startswith("http"):
            video_url = MUSE2API_BASE.rstrip("/") + "/" + video_url.lstrip("/")
        print("视频地址：%s" % video_url)
        if job.get("local_url"):
            print("本地文件：%s" % (VIDEO_MEDIA_DIR / job.get("media_file", "")))
    elif job.get("error"):
        print("错误：%s" % job.get("error"))
    elif not args.wait:
        print("稍后用 `muse_hub.py video-status --task %s` 查询，或重新运行时加 `--wait 600`。" % job.get("id"))


def cmd_video_status(args):
    ov = video_overview(refresh=not getattr(args, "no_refresh", False))
    if getattr(args, "task", None):
        job = next((j for j in ov.get("jobs", []) if j.get("id") == args.task), None)
        if not job:
            raise HubError("找不到视频任务：%s" % args.task)
        if getattr(args, "json", False):
            print(json.dumps(job, ensure_ascii=False, indent=2))
            return
        print("任务 %s：%s（进度 %s%%）" % (job.get("id"), job.get("status"), job.get("progress")))
        if job.get("error"):
            print("错误：%s" % job.get("error"))
        if job.get("url"):
            print("上游视频：%s" % job.get("url"))
        if job.get("local_url"):
            print("本地视频：http://127.0.0.1:8790%s" % job.get("local_url"))
        return
    if getattr(args, "json", False):
        print(json.dumps(ov, ensure_ascii=False, indent=2))
        return
    print("视频上游：%s%s" % ("在线" if ov.get("upstream_ok") else "不在线",
                          "" if ov.get("upstream_ok") else "（%s）" % ov.get("upstream_error")))
    for a in ov.get("accounts", []):
        print("账号 %s → 上游 %s（%s）%s" % (
            a.get("alias"), a.get("upstream_id"), a.get("label"),
            "" if a.get("upstream_ok") is not False else " · 测试未通过"))
    if not ov.get("jobs"):
        print("还没有视频任务")
    for j in ov.get("jobs", [])[:20]:
        print("- %s [%s] %s%% %s" % (j.get("id"), j.get("status"), j.get("progress", 0),
                                    (j.get("prompt") or "")[:60]))


def cmd_serve(args):
    port = args.port
    server = ThreadingHTTPServer(("127.0.0.1", port), HubHandler)
    print("Muse Hub 控制台： http://127.0.0.1:%d" % port)
    print("仅监听本机；Ctrl+C 结束")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")


class HubHandler(BaseHTTPRequestHandler):
    server_version = "MuseHub/1.0"

    def log_message(self, fmt, *args):
        return

    def _send_bytes(self, code, content, content_type):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def _json(self, code, obj):
        self._send_bytes(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                         "application/json; charset=utf-8")

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b"{}"
        try:
            return json.loads(raw.decode("utf-8")) if raw else {}
        except Exception:
            raise HubError("请求体不是有效 JSON")

    def _serve_media(self, raw_name):
        name = unquote(raw_name or "")
        if not name or "/" in name or "\\" in name or name in (".", ".."):
            self._json(404, {"ok": False, "error": "not found"})
            return
        base = VIDEO_MEDIA_DIR.resolve()
        target = (base / name).resolve()
        if target.parent != base or not target.is_file():
            self._json(404, {"ok": False, "error": "not found"})
            return
        size = target.stat().st_size
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        start, end = 0, max(0, size - 1)
        code = 200
        rng = self.headers.get("Range")
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)", rng.strip())
            if m and size:
                if not m.group(1) and m.group(2):
                    start = max(0, size - int(m.group(2)))
                else:
                    start = int(m.group(1) or 0)
                    end = int(m.group(2) or end)
                end = min(end, size - 1)
                if start > end:
                    start, end = end, start
                code = 206
        length = (end - start + 1) if size else 0
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        if code == 206:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if not length:
            return
        remaining = length
        with open(target, "rb") as f:
            f.seek(start)
            while remaining > 0:
                chunk = f.read(min(262144, remaining))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    break
                remaining -= len(chunk)
        return

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            html = (HUB_DIR / "dashboard.html").read_text(encoding="utf-8")
            self._send_bytes(200, html.encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/api/overview":
            try:
                self._json(200, {"ok": True, **build_overview()})
            except Exception as exc:
                self._json(500, {"ok": False, "error": str(exc)})
        elif path == "/api/shared":
            try:
                self._json(200, {"ok": True, **shared_status()})
            except Exception as exc:
                self._json(500, {"ok": False, "error": str(exc)})
        elif path == "/api/video/overview":
            try:
                self._json(200, {"ok": True, **video_overview(refresh=True)})
            except Exception as exc:
                self._json(500, {"ok": False, "error": str(exc)})
        elif path.startswith("/video_media/"):
            self._serve_media(path[len("/video_media/"):])
        else:
            self._json(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            body = self._body()
            if path == "/api/poll":
                out = poll_all(body.get("aliases") or None)
                self._json(200, {"ok": True, "results": out, **build_overview()})
            elif path == "/api/send":
                accounts = load_accounts()
                state = load_state()
                jobs = load_jobs()
                client = get_client()
                text = body.get("text") or ""
                job = (body.get("job") or "").strip() or None
                target = body.get("account") or accounts.get("default") or "auto"
                if target == "auto":
                    target = select_account(client, accounts, body.get("role"))
                targets = ([a for a, acc in accounts["accounts"].items()
                            if acc.get("status", "active") == "active"]
                           if target == "all" else [target])
                shared = load_shared()
                auto_boot = bool(shared.get("enabled") and (shared.get("inject_on_send") or
                                  (job and shared.get("inject_on_dispatch"))))
                with_boot = body.get("boot") if isinstance(body.get("boot"), bool) else auto_boot
                results = []
                for a in targets:
                    results.append(send_to_alias(client, accounts, state, jobs, a, text,
                                                 job=job, with_boot=with_boot))
                save_json(STATE_PATH, state)
                save_json(JOBS_PATH, jobs)
                self._json(200, {"ok": True, "results": results, **build_overview()})
            elif path == "/api/new":
                alias = (body.get("alias") or "").strip()
                if not ALIAS_RE.match(alias):
                    raise HubError("别名只能是字母/数字/_/-，最长 32 字符")
                accounts = load_accounts()
                state = load_state()
                if alias in accounts["accounts"]:
                    raise HubError("别名已存在：%s" % alias)
                client = get_client()
                cwd = (body.get("cwd") or "").strip() or DEFAULT_CWD
                created = client.create(cwd)
                sid = created.get("sessionId") if isinstance(created, dict) else ""
                if not sid:
                    raise HubError("session/create 没有返回 sessionId")
                label = (body.get("label") or alias).strip()
                title = "Muse · %s · %s" % (alias, label)
                try:
                    client.rename(sid, title)
                except Exception:
                    pass
                accounts["accounts"][alias] = {
                    "label": label, "session_id": sid,
                    "roles": clean_roles(body.get("roles") or ["general"]),
                    "status": "active", "notes": (body.get("notes") or "").strip(),
                    "cwd": cwd, "created_at": now()}
                if not accounts.get("default"):
                    accounts["default"] = alias
                state.setdefault("accounts", {})[alias] = {"cursor": 0, "last_checked": None, "last_reply": None}
                boot = boot_new_session(client, state, alias, sid, load_shared())
                save_json(ACCOUNTS_PATH, accounts)
                save_json(STATE_PATH, state)
                self._json(200, {"ok": True, "alias": alias, "session_id": sid,
                                 "title": title, "boot": boot, **build_overview()})
            elif path == "/api/use":
                accounts = load_accounts()
                alias = body.get("alias")
                get_account(accounts, alias)
                accounts["default"] = alias
                save_json(ACCOUNTS_PATH, accounts)
                self._json(200, {"ok": True, **build_overview()})
            elif path == "/api/toggle":
                accounts = load_accounts()
                acc = get_account(accounts, body.get("alias"))
                acc["status"] = "paused" if acc.get("status", "active") == "active" else "active"
                save_json(ACCOUNTS_PATH, accounts)
                self._json(200, {"ok": True, **build_overview()})
            elif path == "/api/quota":
                quota = refresh_quota(body.get("alias") or "")
                self._json(200, {"ok": True, "quota": quota, **build_overview()})
            elif path == "/api/muse_sync":
                synced = muse_sync(body.get("alias") or None)
                self._json(200, {"ok": True, "synced": synced, **build_overview()})
            elif path == "/api/muse_login":
                opened = open_muse_login()
                self._json(200, {"ok": True, **opened})
            elif path == "/api/video/import":
                imported = video_import(body.get("alias") or None,
                                        cookie_text=body.get("cookie") or None,
                                        label=body.get("label") or None)
                self._json(200, {"ok": True, "imported": imported,
                                 **video_overview(refresh=False)})
            elif path == "/api/video/browser":
                opened = open_alias_browser(body.get("alias") or "")
                self._json(200, {"ok": True, "opened": opened,
                                 **video_overview(refresh=False)})
            elif path == "/api/video/generate":
                images = body.get("images") or None
                if isinstance(images, str):
                    images = [x.strip() for x in images.splitlines() if x.strip()]
                job = video_generate(body.get("prompt") or "",
                                     duration=body.get("duration", 5),
                                     size=body.get("size", "16:9"),
                                     model=body.get("model") or "muse-video",
                                     alias=body.get("alias") or None,
                                     images=images,
                                     extra=body.get("extra") or None,
                                     timeout=body.get("timeout") or None)
                self._json(200, {"ok": True, "job": job,
                                 **video_overview(refresh=False)})
            elif path == "/api/video/delete":
                deleted = video_delete(body.get("id") or "")
                self._json(200, {"ok": True, "deleted": deleted,
                                 **video_overview(refresh=False)})
            elif path == "/api/video/quota":
                alias = (body.get("alias") or "").strip()
                try:
                    quota = video_quota(alias)
                    self._json(200, {"ok": True, "alias": alias, "quota": quota,
                                     "quota_error": None, **video_overview(refresh=False)})
                except HubError as exc:
                    self._json(200, {"ok": True, "alias": alias, "quota": None,
                                     "quota_error": str(exc),
                                     **video_overview(refresh=False)})
            elif path == "/api/group/invite":
                inv = group_invite(label=body.get("label") or None,
                                   alias=body.get("alias") or None,
                                   mode=body.get("mode") or "local",
                                   cookie=body.get("cookie") or None,
                                   roles=body.get("roles") or None,
                                   with_session=body.get("with_session", True) is not False,
                                   notes=body.get("notes") or None)
                self._json(200, {"ok": True, "invited": inv,
                                 **video_overview(refresh=False)})
            elif path == "/api/group/remove":
                removed = group_remove(body.get("alias") or "",
                                       delete_upstream=body.get("delete_upstream", True) is not False)
                self._json(200, {"ok": True, "removed": removed,
                                 **video_overview(refresh=False)})
            elif path == "/api/group/merge":
                merged = group_merge(body.get("keep") or "", body.get("drop") or "")
                self._json(200, {"ok": True, "merged": merged,
                                 **video_overview(refresh=False)})
            elif path == "/api/group/enable_chat":
                chat = group_enable_chat(body.get("alias") or "")
                self._json(200, {"ok": True, "chat": chat, **build_overview()})
            else:
                self._json(404, {"ok": False, "error": "not found"})
        except HubError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
        except Exception as exc:
            self._json(500, {"ok": False, "error": str(exc)})


def build_parser():
    p = argparse.ArgumentParser(prog="muse_hub.py", description="多 Muse 账号注册、路由与本地面板")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="列出账号").set_defaults(func=cmd_list)

    s = sub.add_parser("new", help="新建 DSH 桥接会话并登记账号")
    s.add_argument("alias")
    s.add_argument("--label", default="")
    s.add_argument("--roles", default="general", help="逗号分隔：general,image,video")
    s.add_argument("--notes", default="")
    s.add_argument("--cwd", default="")
    s.set_defaults(func=cmd_new)

    s = sub.add_parser("bind", help="绑定已有 DSH 会话（也可登记新别名）")
    s.add_argument("alias")
    s.add_argument("session")
    s.add_argument("--label", default="")
    s.add_argument("--roles", default="")
    s.add_argument("--notes", default=None)
    s.add_argument("--cursor", type=int, default=0)
    s.add_argument("--boot", action=argparse.BooleanOptionalAction, default=None,
                   help="绑定后发送共享库启动确认（默认按 shared.json 的 boot_on_new）")
    s.set_defaults(func=cmd_bind)

    s = sub.add_parser("use", help="设置默认账号")
    s.add_argument("alias")
    s.set_defaults(func=cmd_use)

    s = sub.add_parser("toggle", help="暂停/启用账号")
    s.add_argument("alias")
    s.set_defaults(func=cmd_toggle)

    s = sub.add_parser("rm", help="移除账号登记")
    s.add_argument("alias")
    s.set_defaults(func=cmd_rm)

    s = sub.add_parser("status", help="查看账号和 DSH 状态")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_status)

    s = sub.add_parser("send", help="给某账号/auto/all 发消息")
    s.add_argument("target")
    s.add_argument("text", nargs="?")
    s.add_argument("--file")
    s.add_argument("--job")
    s.add_argument("--role", default="")
    s.add_argument("--boot", action=argparse.BooleanOptionalAction, default=None,
                   help="强制/关闭共享库必读前缀（默认按 shared.json 的 inject_on_send）")
    s.set_defaults(func=cmd_send)

    s = sub.add_parser("dispatch", help="按 job 派单到指定/自动账号")
    s.add_argument("job")
    s.add_argument("--file", required=True)
    s.add_argument("--to", default="auto", help="auto 或别名，或逗号分隔多个别名")
    s.add_argument("--role", default="video")
    s.add_argument("--force", action="store_true")
    s.add_argument("--boot", action=argparse.BooleanOptionalAction, default=None,
                   help="强制/关闭共享库必读前缀（默认按 shared.json 的 inject_on_dispatch）")
    s.set_defaults(func=cmd_dispatch)

    s = sub.add_parser("shared", help="查看/设置所有 Muse 共用 GitHub 知识库配置")
    s.add_argument("--json", action="store_true")
    s.add_argument("--repo", default=None)
    s.add_argument("--branch", default=None)
    s.add_argument("--local-path", dest="local_path", default=None)
    s.add_argument("--boot-path", dest="boot_path", default=None)
    s.add_argument("--memory-path", dest="memory_path", default=None)
    for key in ("enabled", "inject_on_dispatch", "inject_on_send", "boot_on_new"):
        s.add_argument("--" + key.replace("_", "-"), dest=key,
                       action=argparse.BooleanOptionalAction, default=None)
    s.set_defaults(func=cmd_shared)

    s = sub.add_parser("sync", help="读取本机 Muse 客户端登录并把周额度绑定到账号")
    s.add_argument("alias", nargs="?", default="")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_sync)

    s = sub.add_parser("quota", help="刷新某账号的 Muse 周额度")
    s.add_argument("alias")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_quota)

    s = sub.add_parser("video-import", help="把本机 Muse 或 Cookie-Editor 导出 Cookie 导入视频上游")
    s.add_argument("alias", nargs="?", default="")
    s.add_argument("--cookie-file", help="Cookie-Editor 导出的 JSON 文件；不传则自动读取本机 Muse 客户端")
    s.add_argument("--label", default="")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_video_import)

    s = sub.add_parser("video-gen", help="直接给 Muse 视频上游派单（无需等人传话）")
    s.add_argument("--prompt")
    s.add_argument("--file", help="从文本文件读取提示词")
    s.add_argument("--duration", type=int, default=5)
    s.add_argument("--size", default="16:9")
    s.add_argument("--model", default="muse-video")
    s.add_argument("--alias", default="", help="请求归属的 Muse 账号别名（用于登记）")
    s.add_argument("--image", action="append", help="参考图 URL/data，可重复")
    s.add_argument("--extra", default="")
    s.add_argument("--video-timeout", type=int, default=0)
    s.add_argument("--wait", type=int, default=0, help="等待完成的最大秒数，例如 600")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_video_gen)

    s = sub.add_parser("video-status", help="查看视频账号与任务状态")
    s.add_argument("--task", default="")
    s.add_argument("--no-refresh", action="store_true")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_video_status)

    s = sub.add_parser("poll", help="拉取各账号的新回复（并推进各自游标）")
    s.add_argument("aliases", nargs="*")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_poll)

    s = sub.add_parser("serve", help="启动本地控制台")
    s.add_argument("--port", type=int, default=8790)
    s.set_defaults(func=cmd_serve)
    return p


def main():
    args = build_parser().parse_args()
    try:
        args.func(args)
    except HubError as exc:
        print("错误：%s" % exc, file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()
