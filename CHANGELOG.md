# coordledger changelog

## Unreleased

## 0.6.0 (2026-12-24)

You can now see planned windows and clashes before anybody announces, and find and cancel a claim whose holder is gone. **Update every participant and the version your CI installs before the first `start` with 0.6.0:** it writes a new field, `holder`, into the operation, and 0.5.0 and older refuse such a ledger. They stop with `unexpected field(s): holder`, `validate` ends with exit code 1 and the gate says NO to every operation until they are updated. Their hook then also refuses the guarded commands of an operation that is already running, so update while nothing runs. The field stays in the record after `done`, so a ledger that 0.6.0 has started an operation in cannot go back to 0.5.0. Approvals, exit codes and the gate's rules stay the same.

- `coordledger windows` lists the planned windows by start time and marks what the gate would not run together: windows of different owners that overlap when one of the two operations is shared, and operations of which one names the other in `conflicts_with`. It reads only, and has `--from`, `--to`, `--include-terminal` and `--json`.
- `announce` warns on `stderr` about the same overlaps and conflicts, and about a `conflicts_with` ID that is not in the ledger. It still writes the operation.
- `start` records who holds the claim: the participant, the host name and boot ID of the machine and, if you name it with `--holder-pid` or `COORDLEDGER_HOLDER_PID`, the process that does the work. `pending` and `review` print it. The record goes into Git with the ledger, so everybody who can read the ledger sees the host name.
- `coordledger stale` says for each active claim whether its holder is gone, and `release-stale` lets the owner cancel such a claim and writes who did it and why into `evidence/`. A claim whose named process still runs on the same machine, and in the same container, is never stale. In every other case only age counts: six hours without a sign of life, and never before the planned window has ended. Such a holder may still run on another machine or in another container, so look there before you release its claim. See [Abandoned claims](https://github.com/javadzareei/coordledger#abandoned-claims).
- The README shows a recording of the quick start.

## 0.5.0 (2026-12-23)

Claude Code can now ask the gate by itself before a risky command, and an operation that runs longer than planned keeps blocking. Before you upgrade, close operations that have ended: a record that somebody forgot to close now blocks the others' overlapping work if either of the two operations is shared. Before you add the first `[[guard]]` to a ledger, update every participant, because 0.4.0 and older stop with `unknown configuration key(s): guard`.

- `coordledger hook claude-code` and `coordledger hook check` refuse shell commands that match a `[[guard]]` in the ledger's config, unless their operation is started and the command names it with `COORDLEDGER_OP=<operation id>` as its first word. [docs/HOOKS.md](docs/HOOKS.md) has the settings to copy and says what a hook cannot stop. Ledgers without guards are not affected.
- An operation that is still `started` or `in_progress` after its planned window keeps blocking the others' overlapping work if either of the two operations is shared, in the gate and in `validate`, until its owner sets it to `done`, `failed` or `cancelled`. Before, the gate let another participant start while it was still running. `validate` can report two active operations that it accepted before.

## 0.4.0 (2026-12-22)

The gate says NO in more cases where it could not check something. If Git refuses your ledger's clone, for example because another account owns it, add the clone to `safe.directory` before you upgrade. Keep the ledger in a work tree or outside Git, not in a bare repository.

- Security: when Git refuses the ledger's clone, does not answer, cannot read the commit that `HEAD` names or finds no work tree, the gate fails `sync_healthy` with the reason. Before, the heartbeat's commit was not checked in these cases. `heartbeat` stops instead of leaving the commit out. The user's `safe.directory` setting is honoured.
- Security: Git may not use any transport while coordledger reads the history. Before, a partial clone could make it fetch, which starts the program that the clone's own Git settings name.
- Security: a `--config` that replaces a prerequisite of `true` with `1`, or `false` with `0`, is refused as weaker. Python treats the two as equal, the gate does not.
- Operation IDs must contain a real calendar date, so an ID such as `agent-b-20260431-demo` is refused. A ledger that already holds such an ID will now fail the check.

## 0.3.0 (2026-12-22)

The gate says NO in one more case, and a claim that could not be pushed never touches other work. An operation that overlapped an active one used to pass the gate although `validate` reported it.

- The gate blocks a shared operation while another participant's operation is active in an overlapping window, matching what `validate` reports.
- `start` never removes another commit when a claim push is refused. If the branch moved during the push, history is left alone and the refusal names the claim commit and how to undo it.
- Reconcile a timed-out claim push against the exact remote branch before rolling back. If it cannot be verified, refuse execution and retain the local claim with its SHA for operator recovery ([#22](https://github.com/javadzareei/coordledger/issues/22)).
- New files written by coordledger, including `coordledger.toml` and records, now use the process umask instead of always being 0600: 0644 with umask 022 and 0600 with umask 077.
- The PyPI page links to the changelog.
- CI pins every GitHub Action to a commit, checks out without saved credentials, lints the workflows with zizmor and reports test coverage.

## 0.2.1 (2026-12-18)

Documentation and test release. The code is the same as in 0.2.0.

- New tests cover the error cases and ignore rules of `gate.load_acks`, and the refusal and not-found paths of `gate.load_operation`.
- The README links to open good first issues and help wanted issues. CONTRIBUTING.md and GOVERNANCE.md describe how contributions are recognized: releases credit every pull request author through GitHub's generated release notes, and CONTRIBUTORS.md lists contributors.
- A weekly Dependabot check keeps the GitHub Actions in the workflows up to date.

## 0.2.0 (2026-12-18)

- Security (GHSA-87r7-pjw4-9fg8, low): an explicit `--config` that allows operation kinds or lists participants that the ledger's own config does not is now refused, like any other change that could relax the gate. Before, `start --config` could start an operation of a kind the ledger forbids, or one whose required acknowledgment came from a participant the ledger does not know.
- An explicit `--config` that names a different `default_participant` than the ledger config is now refused, like any other change that could relax the gate.
- Duplicate gate check names now raise an error instead of silently merging their results.
- In a Git repository with no commits yet, a heartbeat that records a commit now fails `sync_healthy`, because no commit can be in an empty history. Before, the check was skipped there.
- New opt-in `claim_push = true` ledger setting (and `start --push`, `init --claim-push`): `start` commits the `started` record and pushes it to `claim_remote` (default `origin`). The remote decides who claimed first across clones: a rejected, unreachable or unfinished push means NO and the local claim is rolled back (new check `claim_pushed`). Off by default, so ledgers without a remote are unchanged. Suggested by a reader of the launch article.
- `gate` and `start` now refuse while another participant's `shared` operation is `started` or `in_progress` in an overlapping planned window, even when nobody declared a conflict (new check `no_shared_overlap`). Suggested by a reader of the launch article.
- `gate --synced-at` can no longer override a heartbeat that reports a failed sync; it still replaces a missing one.
- `heartbeat` records the ledger clone's Git `HEAD` as `commit` when `--commit` is not given. The gate checks a heartbeat's commit against the clone's history and fails closed when the clone does not have it (Git work trees only).
- `validate` reports two active operations by different owners that declare a conflict or share an overlapping window, which can happen when two clones each start one before pushing. The `start` lock is local to one machine, as the README says.
- A stray file under `ops/` (non-JSON file, extra subdirectory) no longer makes every gate say NO; the gate lists it under `warnings`, and `validate` still fails on it. Broken or invalid operation records still block.
- Writes now flush the directory after the atomic rename, so a new record survives a crash.
- A test keeps the bundled JSON Schemas in step with the validator; the README says they are for other tools.
- The README opening now calls coordledger a shared checklist for cooperating agents, not access control.
- `announce --overwrite` is stricter about replacing a record that fails validation; when it refuses, fix or remove the file by hand.
- Writes open each parent directory without following symlinks (POSIX), so a directory swapped for a symlink after the path checks is refused.
- `write_evidence` in the Python API now requires a participant (argument, `COORDLEDGER_AS` or `default_participant`), as the CLI already did.
- Acknowledgments and authorizations record `plan_digest_version`; a record with an unsupported version is refused, so a future change to the digest's canonical form cannot pass as a match. Records without the field are read as version 1.
- The README, PROTOCOL and SECURITY.md say that `gate` and the other read commands take no lock, and that heartbeats are self-asserted.

## 0.1.2 (2026-12-16)

Stricter status rules and gate checks. Ledgers that relied on the old, looser behaviour may need small changes.

- `set-status in_progress` now requires an operation that was claimed with `start`, and `announce` can no longer create an operation that is already `started` or `in_progress`.
- A `done`, `cancelled` or `failed` operation can no longer be moved back to another status or overwritten with `announce --overwrite`; announce a new operation instead.
- `gate` now says NO for an operation that is already `in_progress` (it already did for `started`).
- A heartbeat must record `sync_ok: true` to count as a healthy sync; a missing value now fails the gate.
- An explicit `--config` can no longer drop or relax rules from the ledger's own config (required authorizations, participants, `max_sync_age_s`, `ack_policy`, prerequisites).
- `gate --no-require-auth` now reports the skipped authorization under `waivers` (JSON) and prints it.
- Pin the GitHub Actions validation template to the published 0.1.2 release.

## 0.1.1 (2026-12-15)

Documentation release. The code is unchanged from 0.1.0.

- Rewrite the top of the README: a short example of the gate saying no, badges, and the install line.
- Use absolute links in the README so they work on PyPI.
- Pin the GitHub Actions validation template to the published 0.1.1 release.
- Add Related tools and Contributing sections to the README.

## 0.1.0 (2026-12-06)

- Record operations, approvals, heartbeats, and recovery evidence in a Git ledger.
- Validate record structure, required peer approvals, plan digests, timing, and declared conflicts.
- Check and claim an operation under one local POSIX lock.
- Ship JSON Schemas, an example ledger, and a GitHub Actions validation template.
