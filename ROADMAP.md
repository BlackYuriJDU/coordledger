# coordledger roadmap

<!-- status:start -->
## Current status

Last reviewed: 2026-12-17. This section lists the open issues and pull requests on that date, so you can see what is known, what is being worked on and where help is welcome. The issue tracker is always more current: [open issues](https://github.com/javadzareei/coordledger/issues), [good first issues](https://github.com/javadzareei/coordledger/issues?q=is%3Aopen+is%3Aissue+label%3A%22good+first+issue%22), [help wanted](https://github.com/javadzareei/coordledger/issues?q=is%3Aopen+is%3Aissue+label%3A%22help+wanted%22).

### In progress

Pull requests under review or being revised:

- [#20](https://github.com/javadzareei/coordledger/pull/20) Validate the calendar date in operation IDs
- [#23](https://github.com/javadzareei/coordledger/pull/23) Reconcile timed-out claim pushes before rollback (draft)
- [#33](https://github.com/javadzareei/coordledger/pull/33) Reject duplicate gate check names

### Known problems

Confirmed bugs. A fix is welcome for any of them; comment on the issue first so two people do not do the same work.

- [#7](https://github.com/javadzareei/coordledger/issues/7) check() silently AND-merges duplicate check names (good first issue) - pull request #33 open
- [#9](https://github.com/javadzareei/coordledger/issues/9) Operation id pattern accepts any 8 digits as a date (good first issue) - pull request #20 open
- [#30](https://github.com/javadzareei/coordledger/issues/30) Ledger records and coordledger.toml are always created with mode 0600

### Good first issues

Small, self-contained tasks with acceptance criteria, suitable for a first contribution.

- [#2](https://github.com/javadzareei/coordledger/issues/2) Add schema-to-validator conformance fixtures
- [#3](https://github.com/javadzareei/coordledger/issues/3) Provide a pre-release ledger CI template (documentation)
- [#4](https://github.com/javadzareei/coordledger/issues/4) Document and test the platform guarantees (help wanted)
- [#28](https://github.com/javadzareei/coordledger/issues/28) Move CI off GitHub Actions that target the deprecated Node.js 20 (help wanted)
- [#31](https://github.com/javadzareei/coordledger/issues/31) SECURITY.md says coordledger makes no network requests, but start --push runs git push (documentation)

### Other planned improvements

Accepted ideas and maintenance work that is not scheduled yet.

- [#22](https://github.com/javadzareei/coordledger/issues/22) Reconcile a timed-out claim push before rolling back - pull request #23 open
- [#32](https://github.com/javadzareei/coordledger/issues/32) Pin the PyPI publish action in release.yml to a commit SHA

<!-- status:end -->

## Good first issues

### Add schema-to-validator conformance fixtures

Run shared synthetic records through a JSON Schema checker and the Python validator in CI.
Document where the Python validator applies additional checks and keep runtime dependency-free.

### Provide a pre-release ledger CI template

Test a copyable workflow that installs a trusted wheel or an immutable source revision.
Keep the existing PyPI template for published releases.

### Document and test the platform guarantees

Exercise package installation, timezones, and file writes across supported operating systems.
Document where local coordination is supported and how unsupported operations report errors.

## Planned improvements

- Verify Git commit signatures for authorizations against an explicit allow-list.
- Detect overlapping windows across active shared operations.
- Make participant status and required approvals easier to inspect.
- Generate example path ownership rules from ledger configuration.
