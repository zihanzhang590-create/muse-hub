#!/usr/bin/env python3
"""Static privacy checks for Muse Hub before open-sourcing.

This is a first line of defence, not a substitute for reviewing git history.
Run from the repository root:

    python scripts/check_privacy.py
    python scripts/check_privacy.py --path some-dir
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

FORBIDDEN_NAMES = {
    "accounts.json",
    "state.json",
    "jobs.json",
    "credentials.json",
    "video_accounts.json",
    "video_jobs.json",
    "shared.json",
    ".env",
    ".git-credentials",
    "muse2api.log",
    "muse_hub.log",
}

FORBIDDEN_DIRS = {
    ".git",
    "__pycache__",
    ".venv",
    "node_modules",
    "browser-profiles",
    "muse2api-profiles",
    "video_media",
    "vendor",
    "tmp",
    "shared-library",
    "data",
}

BINARY_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".bmp",
    ".mp4", ".webm", ".mov", ".mp3", ".wav", ".pdf", ".zip", ".gz",
    ".exe", ".dll", ".so", ".dylib", ".pyc", ".pyo", ".sqlite", ".db",
}

# Patterns that indicate a real secret or a personal local path.
PATTERNS = [
    ("Windows user path", re.compile(r"[A-Za-z]:\\Users\\[^\\\s'\"`]+", re.IGNORECASE)),
    ("Windows user path (broken slash)", re.compile(r"[A-Za-z]:/Users/[^/\s'\"`]+", re.IGNORECASE)),
    ("GitHub classic token", re.compile(r"\bghp_[A-Za-z0-9]{30,}\b")),
    ("GitHub fine-grained token", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("GitLab token", re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}\b")),
    ("Slack token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Bearer token", re.compile(r"Bearer\s+[A-Za-z0-9._~+/-]{20,}={0,2}")),
    ("private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("Muse upstream API key", re.compile(r"\bMUSE2API_KEY\s*=\s*(?!\$\{|your|change|replace|example)[A-Za-z0-9_-]{12,}")),
    ("abra/frl token field", re.compile(r'"(?:abraToken|frlToken|refreshToken|access_token)"\s*:\s*"[^"]{12,}"')),
    ("cookie header assignment", re.compile(r"\bhatch_sess=[A-Za-z0-9._-]{20,}")),
]

# Values that look like documentation placeholders are still reported for
# paths, but tolerated in token-shaped examples.
PLACEHOLDER_OK = re.compile(
    r"(?:your_|change_me|replace_me|example|placeholder|xxxx|<[^>]+>|\.\.\.)",
    re.IGNORECASE,
)


def tracked_files(root: Path) -> list[Path]:
    """Return files that would be published: git-tracked if available, else walk."""
    if (root / ".git").exists():
        try:
            out = subprocess.check_output(
                ["git", "-C", str(root), "ls-files", "-z"], stderr=subprocess.DEVNULL
            )
            names = [n for n in out.decode("utf-8", "replace").split("\0") if n]
            return [root / n for n in names if (root / n).is_file()]
        except Exception:
            pass
    files: list[Path] = []
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(root)
        if any(part in FORBIDDEN_DIRS for part in rel.parts):
            continue
        if rel.parts and rel.parts[0] == ".git":
            continue
        files.append(p)
    return files


def check_file(path: Path, root: Path) -> list[str]:
    rel = path.relative_to(root) if path.is_relative_to(root) else path
    issues: list[str] = []
    if path.name in FORBIDDEN_NAMES:
        issues.append(f"[forbidden file] {rel}")
    if path.suffix.lower() in BINARY_SUFFIXES:
        return issues
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        issues.append(f"[unreadable] {rel}: {exc}")
        return issues
    for label, rx in PATTERNS:
        for m in rx.finditer(text):
            line_no = text.count("\n", 0, m.start()) + 1
            snippet = m.group(0).replace("\n", " ")[:120]
            if PLACEHOLDER_OK.search(snippet) and "Windows user path" not in label:
                continue
            issues.append(f"[{label}] {rel}:{line_no}: {snippet}")
    return issues


def main() -> int:
    ap = argparse.ArgumentParser(description="Scan files for secrets before publishing")
    ap.add_argument("--path", default=".", help="repository or directory to scan")
    ap.add_argument("--quiet", action="store_true", help="only print problems")
    args = ap.parse_args()
    root = Path(args.path).resolve()
    files = tracked_files(root)
    problems: list[str] = []
    for f in files:
        problems.extend(check_file(f, root))
    if not args.quiet:
        print(f"scanned {len(files)} file(s) under {root}")
    if problems:
        print(f"FAILED: {len(problems)} privacy issue(s):")
        for p in problems:
            print("  -", p)
        return 1
    print("OK: no forbidden files, tokens, or personal Windows user paths found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
