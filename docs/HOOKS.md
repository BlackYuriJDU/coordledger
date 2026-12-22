# Hooks: ask the gate before a risky command

> The guards and `coordledger hook` need a version after 0.4.0. Update **every** participant before you add a guard:
> 0.4.0 and older stop with `unknown configuration key(s): guard`.

An agent can forget to ask the gate. A hook cannot: the agent's program runs it before every shell command. You list the
risky commands in the ledger's config, and the hook refuses them until their operation was announced, acknowledged and
started. The agent reads the reason and the next step. All other commands run as before.

This page sets it up for Claude Code. [Other agents](#other-agents-and-scripts) can ask with one command.

## 1. Say which commands are risky

Add guards to the ledger's `coordledger.toml`. They are part of the ledger, so the team agrees on them in a pull request:

```toml
[[guard]]
kind = "service_restart"
pattern = '(^|[;&|(])\s*(sudo\s+)?(reboot|shutdown|systemctl\s+(restart|stop))\b'

[[guard]]
kind = "deploy"
pattern = '\b(kubectl|terraform)\s([^;&|\n]*\s)?apply\b'
```

- `kind` is one of the ledger's `kinds`. A matching command needs a started operation of this kind.
- `pattern` is a Python regular expression that may match anywhere in the command. Write it in single quotes, so that
  TOML leaves the backslashes alone. `^` also matches at the start of each line.
- Decide which mistake is cheaper. `\breboot\b` alone also stops `grep reboot /var/log/syslog`. The first pattern above
  wants the word where a command starts, and so it misses `nohup reboot`.
- Options can stand between two words. The second pattern allows for that, so it also stops
  `kubectl --context prod apply` and `terraform -chdir=infra apply`.
- Two things you need not care about: the hook also reads the command without its `NAME=value` words, so that
  `cd /srv && DEBUG=1 reboot` matches the first pattern, and it joins lines that end with a backslash.
- A command that only calls `coordledger` is never guarded, so a title may say "reboot".

Try a pattern before you rely on it:

```console
$ coordledger hook check --ledger team-ledger --as agent-a --command "cd /srv && sudo reboot"
coordledger: refused, this command is guarded as service_restart (pattern (^|[;&|(])\s*(sudo\s+)?(reboot|shutdown|systemctl\s+(restart|stop))\b)
- the command does not name its operation, and agent-a has none of kind service_restart that is ready and inside its window
Next: announce one with `coordledger announce`, collect the acknowledgments, claim it with `coordledger start`, then run the command again with COORDLEDGER_OP=<operation id> as its first word
$ coordledger hook check --ledger team-ledger --as agent-a --command "grep reboot /var/log/syslog"
coordledger: allowed
- no guard matches this command
```

## 2. Add the hook to Claude Code

In `.claude/settings.json` of the project, or in your user settings:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [
          {
            "type": "command",
            "command": "coordledger hook claude-code --ledger /path/to/team-ledger --as agent-a",
            "timeout": 30,
            "onFailure": "block"
          }
        ]
      }
    ]
  }
}
```

- Use the full path of the ledger, and of `coordledger` too if it lives in a virtual environment.
- The matcher `Bash` covers Claude Code's Monitor tool as well, which also runs shell commands.
- `--as` names the participant. Every agent has its own name and its own settings.
- **Keep `"onFailure": "block"`.** Without it, Claude Code runs the command when the hook cannot start, for example because
  `coordledger` is not installed, or when it takes too long, for example because of a slow pattern. The setting needs
  Claude Code 2.1.295 or newer ([hooks reference](https://code.claude.com/docs/en/hooks)).
- A passed gate does not skip Claude Code's own questions. Its permission rules still decide.

Now ask the agent to run a harmless guarded command, for example `kubectl apply --help`. It has to be refused. We tested
these settings with Claude Code 2.1.356, also with permission checks turned off (`--dangerously-skip-permissions`).

## 3. Run a guarded command

1. Announce: `coordledger announce --kind deploy ...`, and commit and push the ledger as usual.
2. Collect what the gate wants: acknowledgments, a person's authorization, a fresh heartbeat, status `ready`.
3. Claim it: `coordledger start <operation id>`.
4. Run the command with the operation as its first word:

   ```bash
   COORDLEDGER_OP=agent-a-20261222-web-deploy kubectl apply -f web.yaml
   ```

5. Record the evidence and set the status to `done`.

The hook allows the command when the operation belongs to this participant, has the kind of the guard, is started, and
the gate still finds nothing wrong: the window is open, nobody has objected since, the heartbeat is fresh.

One command names one operation, and `COORDLEDGER_OP=` has to be its very first word: write
`COORDLEDGER_OP=<operation id> cd web && ./deploy.sh`, not `cd web && COORDLEDGER_OP=<operation id> ./deploy.sh`. The
hook refuses a guarded command that sets it anywhere else. If a command matches guards of two kinds, split it. The operation covers
every command of its kind while it is started and inside its window.

## Other agents and scripts

`coordledger hook check --command "<command>"` gives the same answer to anything that can run a program: exit code 0 for
yes, 1 for no, and 2 for a wrong call. `--json` prints the decision with its reasons. In a wrapper, run the command only
after exit code 0.

## What it does not stop

This is a reminder that nobody skips by accident. It is not access control and not a sandbox.

- A pattern reads the text of the command. It does not see what a script, an alias, a variable or an encoded string does.
- Only tools that the `matcher` names are checked. An MCP server with its own way to run commands needs its own entry,
  and that works only if its tool takes the command as one text named `command`. The hook blocks every call of a tool
  that does not, so you notice it at once.
- It knows the way Bash and similar shells write a command. PowerShell has no `NAME=value` in front of a command, so a
  guarded command stays refused there.
- Whoever can change the ledger, the settings or the hook's program can switch it off, and an agent that may write files
  often can. In an organization, Claude Code's
  managed settings can hold the hook, so that project and user settings do not switch it off.
- The gate is asked once, before the command starts. A conflict that somebody adds later does not stop a running command.

## When something is wrong

| What you see | What to do |
| --- | --- |
| Every shell command is refused | The ledger's config cannot be read, or `--as` is not a participant. The message says which. The agent can still edit files; the shell comes back with a readable config |
| Nothing is ever refused | `coordledger hook check --command "..."` says whether a guard matches, and whether the config has any |
| `expected a PreToolUse event` | The hook is registered for another event |
| `holds no text named command` | The `matcher` names a tool that this hook cannot check. Take it out |
| It gets in the way too often | Narrow the pattern. To remove the hook, delete its entry from the settings; the guards may stay |
