"""Small, read-only Git helpers used to tie heartbeats to the clone's history.

Git runs without the user's system or global configuration, without prompts, with
``core.fsmonitor`` off and with every transport refused, so a hostile repository config cannot run
programs from here, and a partial clone cannot start a fetch. The one user setting that is honoured
is ``safe.directory``, read only when Git refuses a clone that belongs to another account.

Every helper returns ``None`` when Git is missing or the path is not inside a Git repository, so a
ledger kept outside Git keeps working as before. A repository that Git cannot read, or that has no
work tree at the ledger, is a different case and raises :class:`GitCheckError`.
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path

_SAFE_OPTIONS = ("-c", "core.fsmonitor=false", "-c", "protocol.ext.allow=never")
_SHA_RE = re.compile(r"\A[0-9a-f]{7,40}\Z")
_FULL_SHA_RE = re.compile(r"\A(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
_TIMEOUT_S = 10
# Git before 2.38 says "unsafe repository".
_OTHER_OWNER = ("dubious ownership", "unsafe repository")
_NOT_A_REPOSITORY = "not a git repository"


class GitCheckError(RuntimeError):
    """Git could not read a repository, so nothing can be said about its history."""


def _env(*, user_config: bool = False) -> dict[str, str]:
    env = dict(os.environ)
    if not user_config:
        env["GIT_CONFIG_NOSYSTEM"] = "1"
        env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_TERMINAL_PROMPT"] = "0"
    # In a partial clone, looking up a missing object starts a fetch, and the repository's own
    # config names the program that the fetch runs. No protocol is allowed, on any Git version.
    env["GIT_ALLOW_PROTOCOL"] = ""
    env["GIT_NO_LAZY_FETCH"] = "1"
    # The messages are compared below, so Git must not translate them.
    env["LC_ALL"] = "C"
    env.pop("LANGUAGE", None)
    env.pop("GIT_DIR", None)
    env.pop("GIT_WORK_TREE", None)
    return env


def _run(
    args: Sequence[str], env: dict[str, str]
) -> subprocess.CompletedProcess[str] | None:
    """Run Git and return the finished process, or ``None`` when Git is not installed."""
    try:
        return subprocess.run(
            ["git", *args],
            capture_output=True,
            encoding="utf-8",
            errors="surrogateescape",
            env=env,
            timeout=_TIMEOUT_S,
            check=False,
        )
    except FileNotFoundError:
        return None
    except subprocess.TimeoutExpired as exc:
        raise GitCheckError(f"git did not answer within {_TIMEOUT_S} seconds") from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise GitCheckError(f"git could not be run: {exc}") from exc


def _git(
    root: str | Path, *args: str, safe: tuple[str, ...] = ()
) -> subprocess.CompletedProcess[str] | None:
    """Run Git in ``root``, trusting other accounts' clones only as ``safe`` says."""
    command = [*_SAFE_OPTIONS, "-C", str(root), *args]
    env = _env()
    if not safe:
        return _run(command, env)
    # Git before 2.38 ignores safe.directory on the command line, so it is passed in a file.
    try:
        with tempfile.TemporaryDirectory(prefix="coordledger-") as folder:
            config = Path(folder) / "gitconfig"
            config.write_text(
                "[safe]\n" + "".join(f"\tdirectory = {_quoted(value)}\n" for value in safe),
                encoding="utf-8",
                errors="surrogateescape",
            )
            env["GIT_CONFIG_GLOBAL"] = str(config)
            return _run(command, env)
    except OSError as exc:
        raise GitCheckError(f"could not pass safe.directory to git: {exc}") from exc


def _quoted(value: str) -> str:
    """Quote ``value`` for a Git configuration file."""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{escaped}"'


def _failure(proc: subprocess.CompletedProcess[str]) -> GitCheckError:
    lines = proc.stderr.encode("utf-8", "replace").decode("utf-8").strip().splitlines()
    return GitCheckError(lines[0] if lines else f"git exited with status {proc.returncode}")


def _user_safe_directories() -> tuple[str, ...]:
    """Return the user's own ``safe.directory`` settings, in the order Git reads them."""
    values: list[str] = []
    for scope in ("--system", "--global"):
        proc = _run(
            ["config", scope, "--includes", "-z", "--get-all", "safe.directory"],
            _env(user_config=True),
        )
        if proc is not None and proc.returncode == 0:
            values += proc.stdout.split("\0")[:-1]
    return tuple(values)


def _is_git_entry(entry: Path) -> bool:
    # Git skips an empty ".git" folder too.
    try:
        return os.path.lexists(entry) and not (entry.is_dir() and not any(entry.iterdir()))
    except OSError:
        return True


def _has_git_entry(root: str | Path) -> bool:
    path = Path(root).resolve()
    return any(_is_git_entry(folder / ".git") for folder in (path, *path.parents))


def _safe_directories_for(root: str | Path) -> tuple[str, ...] | None:
    """Return the ``safe.directory`` values needed to read the work tree holding ``root``.

    Returns ``None`` when Git is missing or ``root`` is not in a repository, and raises
    :class:`GitCheckError` when there is one but Git cannot read it or finds no work tree there.
    """
    safe: tuple[str, ...] = ()
    proc = _git(root, "rev-parse", "--is-inside-work-tree")
    if proc is not None and proc.returncode != 0 and any(m in proc.stderr for m in _OTHER_OWNER):
        safe = _user_safe_directories()
        if safe:
            proc = _git(root, "rev-parse", "--is-inside-work-tree", safe=safe)
    if proc is None:
        return None
    if proc.returncode == 0:
        if proc.stdout.strip() == "true":
            return safe
        raise GitCheckError(
            "Git finds a repository but no work tree here; check core.bare and core.worktree"
        )
    if _NOT_A_REPOSITORY in proc.stderr and not _has_git_entry(root):
        return None
    raise _failure(proc)


def _resolve(root: str | Path, commit: str, safe: tuple[str, ...]) -> str | None:
    """Return the full SHA of ``commit``, or ``None`` when the clone does not have it."""
    proc = _git(root, "rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}", safe=safe)
    if proc is None or proc.returncode != 0:
        return None
    sha = proc.stdout.strip().lower()
    return sha if _FULL_SHA_RE.fullmatch(sha) else None


def _head(root: str | Path, safe: tuple[str, ...]) -> str | None:
    """Return the full SHA of ``HEAD``, or ``None`` when the branch has no commit yet.

    Raises :class:`GitCheckError` when ``HEAD`` names a commit that Git cannot read.
    """
    sha = _resolve(root, "HEAD", safe)
    if sha is not None:
        return sha
    branch = _git(root, "symbolic-ref", "--quiet", "HEAD", safe=safe)
    if branch is not None and branch.returncode == 0:
        name = branch.stdout.strip()
        refs = _git(root, "for-each-ref", "--format=%(refname)", name, safe=safe)
        # A damaged branch is only a warning here, so any message counts as a failure.
        clean = refs is not None and refs.returncode == 0 and not refs.stderr.strip()
        if refs is not None and clean and name not in refs.stdout.splitlines():
            return None
    raise GitCheckError("Git cannot read the commit that HEAD names")


def in_work_tree(root: str | Path) -> bool:
    """Return True when ``root`` is inside a Git work tree and Git can be run.

    Raises :class:`GitCheckError` when there is a clone but Git cannot read it.
    """
    return _safe_directories_for(root) is not None


def head_commit(root: str | Path) -> str | None:
    """Return the full SHA of ``HEAD`` for the work tree holding ``root``, or ``None``.

    A repository with no commits has none, and the SHA-256 of a ``sha256`` repository does not fit
    the ledger format, so it is left out too. Raises :class:`GitCheckError` when there is a clone
    but Git cannot read it.
    """
    safe = _safe_directories_for(root)
    sha = None if safe is None else _head(root, safe)
    return sha if sha is not None and _SHA_RE.fullmatch(sha) else None


def commit_in_history(root: str | Path, commit: str) -> bool | None:
    """Return whether ``commit`` is ``HEAD`` or one of its ancestors.

    Returns ``None`` when there is no history to check: Git is missing or ``root`` is not in a
    work tree. Returns ``False`` for a commit the clone does not have at all, including in a
    repository with no commits yet, whose history holds no commit. Raises
    :class:`GitCheckError` when there is a clone but Git cannot read it.
    """
    if not _SHA_RE.fullmatch(commit.lower()):
        return False
    safe = _safe_directories_for(root)
    if safe is None:
        return None
    head = _head(root, safe)
    resolved = None if head is None else _resolve(root, commit.lower(), safe)
    if head is None or resolved is None:
        return False
    proc = _git(root, "merge-base", "--is-ancestor", resolved, head, safe=safe)
    if proc is None:
        return None
    if proc.returncode in (0, 1):
        return proc.returncode == 0
    raise _failure(proc)
