"""Decide whether a coding agent may run a shell command, for hooks that run before each one.

The ledger's config lists guards: patterns for commands that need a started operation. A guarded
command has to name its operation with a leading ``COORDLEDGER_OP=<operation id>``, and that
operation has to belong to this participant, be started, and still pass the gate.

:func:`decide` knows nothing about a particular agent. :func:`claude_code` translates between it
and the ``PreToolUse`` hook of Claude Code. Neither writes to the ledger.

This is a reminder that cannot be skipped by accident, not access control: patterns read the text
of a command, and whoever can edit the ledger or the agent's settings can get around them.
"""

from __future__ import annotations

import json
import re
import shlex
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from coordledger.check import (
    ACTIVE_STATUSES,
    RUNNABLE_STATUS,
    ConfigError,
    Guard,
    LedgerConfig,
    load_config,
    parse_timestamp,
    valid_operation_id,
    validate_operation,
)
from coordledger.gate import check_gate, load_operation
from coordledger.ops import LedgerOperationError, resolve_participant

__all__ = ["ENV_OPERATION", "Decision", "claude_code", "decide"]

ENV_OPERATION = "COORDLEDGER_OP"
# The operation counts only as the first word, where the shell reads it as plain text.
_OPERATION = re.compile(rf"""\s*{ENV_OPERATION}=(['"]?)([^\s'"`$();&|<>\\]*)\1(?:[ \t]+|\Z)""")
# NAME=value anywhere, whatever the value holds. The parts never go back over text they have read,
# so that a very long command takes no longer than its length.
_SUBSTITUTION = r"""(?:
    \$\( (?: [^()] | \( (?: [^()] | \([^()]*\) )*+ \) )*+ \) | \$\{ [^{}]* \} | `[^`]*`
)"""
_QUOTED = rf"""(?: \\. | '[^']*' | "(?: [^"\\$`] | \\. | {_SUBSTITUTION} | [$`] )*+" )"""
_ASSIGNMENT = re.compile(
    rf"""
    (?<![^\s;&|(){{`]) [A-Za-z_][A-Za-z0-9_]* \+? =
    (?: [^\s'"`$();&|<>\\] | {_QUOTED} | {_SUBSTITUTION} | \$ )*+
    [ \t]*
    """,
    re.VERBOSE | re.DOTALL,
)
# A backslash at the end of a line, which the shell takes away together with the line break.
_CONTINUATION = re.compile(r"\\\r?\n")
# Characters that can start a second command or a substitution.
_SHELL_SYNTAX = re.compile(r"[;&|<>()`$\\\n\r]")


@dataclass(frozen=True)
class Decision:
    """The answer for one command, with the guards that match it and the operation it names."""

    allow: bool
    reasons: tuple[str, ...] = ()
    next_step: str | None = None
    guards: tuple[Guard, ...] = ()
    op_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return the decision as plain data for JSON."""
        return {
            "allow": self.allow,
            "operation": self.op_id,
            "guards": [{"kind": guard.kind, "pattern": guard.pattern} for guard in self.guards],
            "reasons": list(self.reasons),
            "next_step": self.next_step,
        }

    def explain(self) -> str:
        """Return a few lines that tell the agent why, and what to do."""
        lines = [f"coordledger: {'allowed' if self.allow else 'refused'}"]
        if self.guards:
            kinds = ", ".join(dict.fromkeys(guard.kind for guard in self.guards))
            patterns = ", ".join(guard.pattern for guard in self.guards)
            lines[0] += f", this command is guarded as {kinds} (pattern {patterns})"
        lines += [f"- {reason}" for reason in self.reasons]
        if self.next_step is not None:
            lines.append(f"Next: {self.next_step}")
        return "\n".join(lines)


def _is_own_command(command: str) -> bool:
    """Say whether ``command`` is one call of coordledger itself and nothing else.

    Its arguments may well contain a guarded word, such as the title "reboot the host", and nobody
    could announce or claim if that were refused.
    """
    # An announcement is often written over several lines. A comment ends with its line, though,
    # also when that ends with a backslash.
    if "#" not in command:
        command = _CONTINUATION.sub("", command)
    command = command.strip()
    if _SHELL_SYNTAX.search(command):
        return False
    words = _ASSIGNMENT.sub("", command).split()
    if not words:
        return False
    program = words[0].rpartition("/")[2]
    if program in ("python", "python3"):
        return words[1:3] == ["-m", "coordledger"]
    return program == "coordledger"


def _matching_guards(config: LedgerConfig, command: str) -> tuple[Guard, ...]:
    if _is_own_command(command):
        return ()
    # Each further form can only make a guard match more. A pattern that wants a word at the start
    # of a command has to see it behind NAME=value too, or `cd /srv && A=b reboot` would run.
    joined = _CONTINUATION.sub("", command)
    forms = dict.fromkeys(
        form for text in (command, joined) for form in (text, _ASSIGNMENT.sub("", text))
    )
    return tuple(guard for guard in config.guards if any(guard.search(form) for form in forms))


def _own_operations(
    root: Path, config: LedgerConfig, participant: str, kind: str, now: float
) -> list[tuple[str, bool]]:
    """List this participant's operations of ``kind`` whose window is open, the started ones first.

    Each comes with whether it is started.
    """
    found: list[tuple[bool, str]] = []
    for path in (root / "ops" / participant).glob("*.json"):
        op, _ = load_operation(root, path.stem, config)
        if op is None or validate_operation(op, config) or op["kind"] != kind:
            continue
        start = parse_timestamp(op["planned"]["utc"])
        if start is None or not start <= now <= start + op["planned"]["window_s"]:
            continue
        if op["status"] in ACTIVE_STATUSES or op["status"] in RUNNABLE_STATUS:
            found.append((op["status"] not in ACTIVE_STATUSES, path.stem))
    return [(op_id, not waiting) for waiting, op_id in sorted(found)]


def _refuse(guards: tuple[Guard, ...], op_id: str | None, reason: str, next_step: str) -> Decision:
    return Decision(False, (reason,), next_step, guards, op_id)


def decide(
    ledger_root: str | Path,
    command: str,
    *,
    participant: str | None = None,
    config_path: str | Path | None = None,
    now: float | None = None,
) -> Decision:
    """Say whether ``participant`` may run the shell command ``command`` now.

    Unguarded commands are allowed. A guarded one is allowed when it starts with
    ``COORDLEDGER_OP=<operation id>``, all matching guards ask for the kind of that operation, the
    operation belongs to ``participant`` and is started, and the gate finds nothing wrong besides
    its being started already. Everything else is refused, and so is every command while the
    config cannot be read, because then nobody knows what is guarded. This function does not raise
    and does not write.
    """
    try:
        return _decide(
            Path(ledger_root),
            command,
            participant=participant,
            config_path=config_path,
            now=time.time() if now is None else now,
        )
    except (ConfigError, LedgerOperationError) as exc:
        return Decision(
            False,
            (str(exc),),
            "repair the ledger's config or the hook's --ledger, --config and --as options. Until "
            "then every shell command is refused, because nobody can tell which ones are guarded",
        )
    except Exception as exc:
        # An exception would end the hook with a code that most agents read as "go ahead".
        return Decision(
            False,
            (f"internal error: {type(exc).__name__}: {exc}",),
            "run `coordledger validate` in the ledger and report this as a bug of coordledger",
        )


def _decide(
    root: Path,
    command: str,
    *,
    participant: str | None,
    config_path: str | Path | None,
    now: float,
) -> Decision:
    config = load_config(root, config_path)
    actor = resolve_participant(config, participant)
    # The operation id is left out, since it often contains the guarded word.
    named = _OPERATION.match(command)
    if named:
        command = command[named.end() :]
    guards = _matching_guards(config, command)
    if not guards:
        # An agent is let through without a word. `hook check` shows the reason to a person who
        # tries out a pattern.
        why = "no guard matches this command" if config.guards else "the ledger's config has no guards"
        return Decision(True, (why,))

    options = f"--ledger {shlex.quote(str(root))} --as {actor}"
    kinds = list(dict.fromkeys(guard.kind for guard in guards))
    if len(kinds) > 1:
        return _refuse(
            guards,
            None,
            f"one command needs operations of different kinds: {', '.join(kinds)}",
            "split it into one command for each operation",
        )
    kind = kinds[0]
    if f"{ENV_OPERATION}=" in command:
        # Anywhere else it would name nothing: `cd /srv && COORDLEDGER_OP=x reboot`.
        return _refuse(
            guards,
            None,
            f"{ENV_OPERATION} counts only as the very first word of the command",
            f"start the command with {ENV_OPERATION}=<operation id> and a space, and do not set it "
            "anywhere else",
        )
    if not named:
        own = _own_operations(root, config, actor, kind, now)
        if own:
            first, started = own[0]
            claim = "" if started else f"claim it with `coordledger start {first} {options}`, then "
            names = ", ".join(op_id for op_id, _ in own)
            return _refuse(
                guards,
                None,
                f"the command does not name its operation; {actor} could use {names}",
                f"{claim}run the command again with {ENV_OPERATION}={first} as its first word",
            )
        return _refuse(
            guards,
            None,
            f"the command does not name its operation, and {actor} has none of kind {kind} that is "
            "ready and inside its window",
            "announce one with `coordledger announce`, collect the acknowledgments, claim it with "
            f"`coordledger start`, then run the command again with {ENV_OPERATION}=<operation id> as "
            "its first word",
        )

    op_id = named[2]
    op, error = load_operation(root, op_id, config)
    if op is None:
        return _refuse(
            guards,
            op_id if valid_operation_id(op_id) else None,
            error or f"there is no operation {op_id}",
            f"put the id of a started operation of kind {kind} after {ENV_OPERATION}=",
        )
    owner, op_kind, status = op.get("owner"), op.get("kind"), op.get("status")
    if owner != actor:
        return _refuse(
            guards, op_id, f"{op_id} belongs to {owner}, not to {actor}", "use your own operation"
        )
    if op_kind != kind:
        return _refuse(
            guards,
            op_id,
            f"{op_id} is of kind {op_kind}, and this command needs {kind}",
            f"use a started operation of kind {kind}",
        )
    if status not in ACTIVE_STATUSES:
        return _refuse(
            guards,
            op_id,
            f"{op_id} is not started, its status is {status}",
            f"`coordledger start {op_id} {options}`, and run the command only if that says YES",
        )
    # The gate is made for the moment before the start, so a started operation always has this one
    # reason. `start` applies the same exception when it looks again after a push.
    expected = f"status_runnable: status={status}"
    reasons = check_gate(root, op_id, now=now, participant=actor, config=config)["reasons"]
    if reasons != [expected]:
        others = tuple(reason for reason in reasons if reason != expected)
        return Decision(
            False,
            others or (f"{op_id} changed while it was checked",),
            f"see `coordledger gate {op_id} {options}`; do not run the command until this is settled",
            guards,
            op_id,
        )
    return Decision(True, guards=guards, op_id=op_id)


def claude_code(
    ledger_root: str | Path,
    event: str | bytes,
    *,
    participant: str | None = None,
    config_path: str | Path | None = None,
) -> str | None:
    """Answer one ``PreToolUse`` event of Claude Code: text for standard output, or None.

    None leaves the call to Claude Code's own permission rules, so a passed gate never skips a
    question to the person. ``ValueError`` means that this is not such an event.
    """
    data = json.loads(event)
    if not isinstance(data, dict) or data.get("hook_event_name") != "PreToolUse":
        raise ValueError("expected a PreToolUse event of Claude Code on standard input")
    tool_input = data.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if not isinstance(command, str):
        if data.get("tool_name") == "Monitor" and isinstance(tool_input, dict) and "ws" in tool_input:
            # It listens to a web socket instead of running a command.
            return None
        # Letting it pass would look like a guarded tool to the person who registered it.
        raise ValueError(
            f"the {data.get('tool_name')} call holds no text named command. Register this hook "
            "only for tools that have one"
        )
    decision = decide(ledger_root, command, participant=participant, config_path=config_path)
    if decision.allow:
        return None
    return json.dumps(
        {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": decision.explain(),
            }
        }
    )
