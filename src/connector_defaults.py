from __future__ import annotations

import re
import subprocess
from pathlib import Path


def normalize_trello_board_id(raw: str) -> str:
    """Return Trello short board id (from URL or bare id). Empty if input is empty."""
    s = (raw or "").strip()
    if not s:
        return ""
    m = re.search(r"trello\.com/b/([A-Za-z0-9]+)", s, re.IGNORECASE)
    if m:
        return m.group(1)
    m = re.search(r"/b/([A-Za-z0-9]+)", s)
    if m:
        return m.group(1)
    s = s.strip().strip("/")
    # strip query/fragment if user pasted URL we did not match
    s = s.split("?")[0].split("#")[0]
    return s


def _parse_github_remote_url(url: str) -> tuple[str, str]:
    """Parse ``owner`` and ``repo`` from a GitHub ``git`` remote URL."""
    u = (url or "").strip()
    if not u:
        return "", ""
    if u.startswith("git@github.com:"):
        path = u.removeprefix("git@github.com:").removesuffix(".git")
        parts = path.split("/", 1)
        if len(parts) == 2:
            return parts[0].strip(), parts[1].strip()
        return "", ""
    if "github.com" in u.lower():
        try:
            tail = re.split(r"github\.com[/:]", u, maxsplit=1, flags=re.IGNORECASE)[1]
        except IndexError:
            return "", ""
        tail = tail.strip("/").removesuffix(".git")
        parts = tail.split("/")
        if len(parts) >= 2:
            return parts[0].strip(), parts[1].strip()
    return "", ""


def github_owner_repo_from_git(repo_root: Path) -> tuple[str, str]:
    """Best-effort ``(owner, repo)`` from ``git remote get-url origin``."""
    try:
        url = subprocess.check_output(
            ["git", "-C", str(repo_root), "remote", "get-url", "origin"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=5,
        ).strip()
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return "", ""
    return _parse_github_remote_url(url)
