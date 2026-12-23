# coordledger roadmap

<!-- status:start -->
## Current status

Last reviewed: 2026-12-23. This section lists the open issues and pull requests on that date, so you can see what is known, what is being worked on and where help is welcome. The issue tracker is always more current: [open issues](https://github.com/javadzareei/coordledger/issues), [good first issues](https://github.com/javadzareei/coordledger/issues?q=is%3Aopen+is%3Aissue+label%3A%22good+first+issue%22), [help wanted](https://github.com/javadzareei/coordledger/issues?q=is%3Aopen+is%3Aissue+label%3A%22help+wanted%22).

### In progress

Pull requests under review or being revised:

- [#50](https://github.com/javadzareei/coordledger/pull/50) ci: move GitHub Actions off deprecated Node.js 20

### Good first issues

Small, self-contained tasks with acceptance criteria, suitable for a first contribution.

- [#3](https://github.com/javadzareei/coordledger/issues/3) Provide a pre-release ledger CI template (documentation)
- [#28](https://github.com/javadzareei/coordledger/issues/28) Move CI off GitHub Actions that target the deprecated Node.js 20 (help wanted) - pull request #50 open
- [#31](https://github.com/javadzareei/coordledger/issues/31) SECURITY.md says coordledger makes no network requests, but start --push runs git push (documentation)

### Help wanted

Larger tasks where outside help is especially welcome.

- [#4](https://github.com/javadzareei/coordledger/issues/4) Document and test the platform guarantees

### Other planned improvements

Accepted ideas and maintenance work that is not scheduled yet.

- [#51](https://github.com/javadzareei/coordledger/issues/51) List announced operation windows and flag overlaps before announcing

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
