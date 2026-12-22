# Upgrade plan: drop-in agent hooks (Claude Code first)

Status: steps 1 to 5 are built; the guide is [HOOKS.md](../HOOKS.md). Hooks for other agents are welcome. The plan
builds on the shared windows view in issue #51 and on the gate fix in pull request #52.

**Where the result differs from the plan below:**

- A guard is also tried on the command without any `NAME=value` word, wherever it stands. Otherwise a pattern that wants
  a word at the start of a command would not see it in `cd /srv && DEBUG=1 reboot`, and that command would run unchecked.
- `COORDLEDGER_OP=` counts only as the very first word. A guarded command that sets it anywhere else is refused.
- The hook blocks every tool whose input has no text named `command`, so no tool only looks guarded.
- A command that only calls `coordledger` is never guarded, so an operation with "reboot" in its title can be announced.
- An explicit `--config` that drops a guard is refused, like every other weaker setting. The two lists are not merged.
- An unreadable event ends with exit code 2, on which Claude Code blocks the call.
- The example ledger has no guard yet, because release 0.4.0 stops at the unknown key. It can get one with the next release.
- The settings contain `"onFailure": "block"`. Without it, Claude Code runs the command when the hook cannot start.

## Why

coordledger answers "may I run this?", but only when an agent remembers to ask. In the README's scenario,
agent A hard-resets a shared host while agent B is halfway through a migration. If agent A never calls
`coordledger start`, nothing stops it.

Coding agents now support hooks that run before every tool call and can block it. A ready-made hook makes the
gate automatic: a command that matches a guarded pattern is refused unless its operation passed the gate and
was claimed. The agent sees the refusal reasons and can act on them (announce, wait for an ack, ask a human).

This plan starts with Claude Code, because its PreToolUse hook can deny a call and explain why, and keeps the
core generic so other agents can use the same check from a wrapper script.

## What users get

In the ledger's `coordledger.toml`:

```toml
[[guard]]
kind = "hard_reset"
pattern = '^\s*(sudo\s+)?(reboot|shutdown|systemctl\s+(reboot|poweroff))\b'

[[guard]]
kind = "deploy"
pattern = '\bkubectl\s+apply\b|\bterraform\s+apply\b'
```

In the agent's Claude Code settings (`.claude/settings.json` in the project):

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [
          { "type": "command", "command": "coordledger hook claude-code --ledger /path/to/ledger --as agent-a" }
        ]
      }
    ]
  }
}
```

Then:

- Commands that match no guard run as before. The hook adds a few milliseconds and never touches the ledger.
- A guarded command runs only when it names its operation (`COORDLEDGER_OP=<id> reboot`) and that operation
  was claimed by this participant with `coordledger start` and still passes the gate.
- Otherwise the call is denied with the gate's reasons and the next step, for example
  "agent-b has not acknowledged agent-a-20261014-api-deploy; ask agent-b or wait".

## Non-goals

- **Not access control.** Anyone who can edit the ledger or the agent's settings can get around this. The
  README's existing warning stays, and the hook docs repeat it.
- No network calls of its own, no daemon, standard library only.
- The hook never writes to the ledger. Claiming stays an explicit `coordledger start` step, so the record of
  who started what is the same as today.

## Design decisions to settle first

Please discuss these on the tracking issue before writing code. The plan below assumes the first option each
time.

1. **Where guards live.** (a) In the ledger's `coordledger.toml`, so the team agrees on them in a pull request
   and the existing rule "an explicit `--config` may add rules but not drop or relax any" applies; or (b) in a
   local file per agent. Recommended: (a), with `--config` able to add guards.
2. **How a command names its operation.** (a) A leading environment assignment, `COORDLEDGER_OP=<id>`; or
   (b) the hook picks the only claimed operation of the guard's kind. Recommended: (a) because it is explicit
   and shows up in the agent's transcript; (b) can be a later convenience.
3. **What happens when the ledger cannot be read.** Recommended: deny every shell command while the config cannot be read, since the hook cannot tell which ones are guarded
   (fail closed, matching the project's design) and say why. Because the hook is registered only for the
   shell tool, other tools keep working.

## How the code works today

- `coordledger/check.py`: `LedgerConfig`, `load_config()` and its strict key check (`_CONFIG_FIELDS`; unknown
  keys raise `ConfigError`), `RUNNABLE_STATUS = ("acknowledged", "ready")`, `ACTIVE_STATUSES`, and
  `evaluate_gate()`.
- `coordledger/gate.py`: `check_gate()`, which loads the operation, acks, authorization and heartbeat and
  returns `{"ok": ..., "checks": ..., "reasons": [...]}`.
- `coordledger/ops.py`: `start_operation()`. Note how it re-checks a claim after a push: it calls
  `check_gate()` again and accepts the result when the only failing reason is
  `status_runnable: status=started`. The hook uses the same rule.
- `coordledger/cli.py`: `_build_parser()` and the `_cmd_*` functions.

## Step-by-step

### Step 1: guards in the configuration

1. Add `guard` to `_CONFIG_FIELDS` in `check.py` and a `guards: tuple[Guard, ...]` field to `LedgerConfig`,
   where `Guard` is a frozen dataclass with `kind: str` and `pattern: re.Pattern[str]`.
2. Validate each entry: `kind` must be one of the configured `kinds`; `pattern` must compile; reject unknown
   keys inside a guard. Raise `ConfigError` with the guard's position on failure.
3. When an explicit `--config` is merged with the ledger's own config, guards from both apply (never fewer).
4. Mention `[[guard]]` in the **Configuration reference** section of the README and add the field to the
   bundled JSON schema for the config, if there is one.
5. Tests in `tests/` for valid guards, a bad regex, an unknown kind, an unknown key, and merging.

### Step 2: the decision function (generic, no Claude Code specifics)

Add `coordledger/hook.py` with:

```python
def decide(ledger_root, command: str, *, participant: str, config_path=None, now=None) -> Decision
```

`Decision` holds `allow: bool`, `guard_kind: str | None`, `op_id: str | None` and `reasons: list[str]`.

1. Load the config. On error, return deny with the error as the reason.
2. Find the guards whose pattern matches `command` (`re.search`). None match: return allow with no reasons.
3. Parse leading `NAME=value` assignments with `shlex.split` (stop at the first word that is not an
   assignment). No `COORDLEDGER_OP`: return deny, listing this participant's operations of the matched kind
   that are `ready` or `started` and whose window covers `now` (reuse the listing from issue #51 once it
   exists), and say: "run `coordledger start <id>`, then prefix the command with `COORDLEDGER_OP=<id>`".
4. Load the operation. It must exist, be owned by `participant`, have the guard's kind, and have status
   `started`. Otherwise deny and say which of these failed.
5. Call `check_gate(..., participant=participant, now=now)`. Allow only if `ok` is true or the only failing
   reason is `status_runnable: status=started`, exactly as `start_operation()` does after a push. Otherwise
   deny with the remaining reasons.
6. Never raise to the caller: catch everything, and deny with `"internal error: <type>: <message>"`.

Unit tests for each branch, using small ledgers built in `tmp_path` (follow the existing test helpers and the
`examples/two-agent-ledger` layout) and fixed `now` values.

### Step 3: the Claude Code adapter

Add `coordledger hook claude-code` to `cli.py`:

1. Read one JSON object from standard input. For the shell tool, Claude Code sends the tool name and the
   command (`tool_name` and `tool_input.command` at the time of writing). Check the current hooks reference
   before implementing, and keep the field access in one small function so it is easy to update.
2. If the tool is not the shell tool, or the JSON cannot be parsed as a hook event, allow (exit 0) for
   non-shell tools and deny for malformed input on the shell tool.
3. Call `decide()`.
4. Allow: exit 0 with no output.
5. Deny: print the JSON decision that Claude Code documents for PreToolUse (a deny decision with a reason
   string) to standard output and exit 0. The reason is the decision's reasons joined into a few short lines,
   ending with the suggested next step. If you choose the simpler documented alternative (exit code 2 with
   the reason on standard error), say so in the docs.
6. `--ledger`, `--config` and `--as` work as in other commands; `COORDLEDGER_AS` also applies.

Tests run `main(["hook", "claude-code", ...])` with fake standard input for: unguarded command, guarded
command without an operation, wrong owner, not started, gate failing (missing ack), gate passing, malformed
JSON, and a non-shell tool.

### Step 4: a generic wrapper for other agents

Add `coordledger hook check --command "<cmd>"` that prints the decision (`--json` for scripts) and exits 0
for allow and 1 for deny. Any agent framework or shell wrapper can call it before running a command.

### Step 5: docs and example

1. New page `docs/HOOKS.md`: what the hook does, the settings snippet, the full flow
   (announce, ack, authorize, ready, heartbeat, `start`, then run with `COORDLEDGER_OP=`), what it does not
   protect against, and how to remove it.
2. Add guards to `examples/two-agent-ledger/coordledger.toml` and a short walk-through to the README's
   Quickstart.
3. Add the new commands to the README's CLI table and exit codes.

## How to split the work

| Part | Depends on | Size |
|---|---|---|
| Step 1, guards in config | nothing | small |
| Step 2, `decide()` | step 1 | medium |
| Step 3, Claude Code adapter | step 2 | small |
| Step 4, generic `hook check` | step 2 | small |
| Step 5, docs and example | steps 3 and 4 | small |
| Windows view (issue #51) | nothing | small to medium, already specified |

Please say on the tracking issue which part you are taking.

## Done when

- A Claude Code session with the hook installed cannot run a guarded command unless its operation was claimed
  and still passes the gate, and the refusal explains what is missing.
- Unguarded commands are unaffected.
- All new code is covered by offline tests, `ruff check .` and `pytest` pass, and there are still no runtime
  dependencies.

## Risks

- **Blocking too much.** Broad patterns frustrate people and they will remove the hook. Keep the examples
  narrow, and print which guard matched so a bad pattern is easy to find.
- **Shell parsing.** Commands can be chained (`cd x && reboot`) or quoted. Match guards against the whole
  command string, not only the first word, and document that patterns are a convenience, not a sandbox.
- **Hook format changes.** Keep the Claude Code-specific parsing and output in one small function with its own
  tests, separate from `decide()`.
