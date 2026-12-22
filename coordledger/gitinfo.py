"""Small, read-only Git helpers used to tie heartbeats to the clone's history.

Git runs without the user's system or global configuration, without prompts, and with
``core.fsmonitor`` off, so a hostile repository config cannot run programs from here. Every
helper returns ``None`` when Git is missing or the path is not inside a Git work tree, so a
ledger kept outside Git keeps working as before.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

_SAFE_OPTIONS = ("-c", "core.fsmonitor=false", "-c", "protocol.ext.allow=never")
_SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")
_TIMEOUT_S = 10


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_TERMINAL_PROMPT"] = "0"
    env.pop("GIT_DIR", None)
    env.pop("GIT_WORK_TREE", None)
    return env


def _git(root: str | Path, *args: str) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", *_SAFE_OPTIONS, "-C", str(root), *args],
            capture_output=True,
            text=True,
            env=_env(),
            timeout=_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def in_work_tree(root: str | Path) -> bool:
    """Return True when ``root`` is inside a Git work tree and Git can be run."""
    proc = _git(root, "rev-parse", "--is-inside-work-tree")
    return proc is not None and proc.returncode == 0 and proc.stdout.strip() == "true"


def head_commit(root: str | Path) -> str | None:
    """Return the full SHA of ``HEAD`` for the work tree holding ``root``, or ``None``."""
    if not in_work_tree(root):
        return None
    proc = _git(root, "rev-parse", "--verify", "--quiet", "HEAD^{commit}")
    if proc is None or proc.returncode != 0:
        return None
    sha = proc.stdout.strip().lower()
    return sha if _SHA_RE.fullmatch(sha) else None


def commit_in_history(root: str | Path, commit: str) -> bool | None:
    """Return whether ``commit`` is ``HEAD`` or one of its ancestors.

    Returns ``None`` when the answer is unknown: Git is missing or ``root`` is not in a work tree.
    Returns ``False`` for a commit the clone does not have at all, including in a repository with
    no commits yet, whose history holds no commit.
    """
    if not _SHA_RE.fullmatch(commit.lower()):
        return False
    if not in_work_tree(root):
        return None
    if head_commit(root) is None:
        return False
    resolved = _git(root, "rev-parse", "--verify", "--quiet", f"{commit.lower()}^{{commit}}")
    if resolved is None:
        return None
    if resolved.returncode != 0:
        return False
    proc = _git(root, "merge-base", "--is-ancestor", resolved.stdout.strip(), "HEAD")
    if proc is None:
        return None
    if proc.returncode == 0:
        return True
    if proc.returncode == 1:
        return False
    return None
