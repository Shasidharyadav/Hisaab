# Contributing

## Branch workflow

`main` = stable release; `develop` = integration; `feature/<name>` = scoped change. Start with git switch develop, git pull --ff-only, then git switch -c feature/<name>. Open PRs into develop, keep changes small, and obtain explicit approval from @Shasidharyadav before merging contributor changes. The owner may merge a valid green PR without a second approval via the review-only ruleset bypass; the PR route and CI requirements still apply. Scoped maintenance branches (feat/, fix/, bugfix/, hotfix/, docs/, chore/, test/, refactor/, perf/, ci/, security/) also target develop. Release PRs must originate from this repository's develop branch and target main. Do not push directly to either protected branch, force-push, delete either branch, dismiss the owner's review, or merge without required CI and resolved review threads. Do not push secrets or real customer/audio data. See [branch protection setup](docs/BRANCH_PROTECTION.md) for the GitHub rules that enforce this policy.

## Engineering standards

- Use typed API boundaries, integer paise, explicit quantity units and authoritative server data.
- Model tools are untrusted proposals: no direct commit, external payment or messaging tool.
- Keep local and Firestore adapters behaviorally aligned. Add tests for stale state, duplicate retry, credit limits, invalid inputs and cross-shop access on financial changes.
- Use isolated temporary databases for tests. Never seed runtime storage or use actual customer records for QA.
- Add setup, rationale and limits to the relevant docs when changing architecture. Mark claims implemented, locally tested, emulator-tested or live-verified.
- Include meaningful error messages and do not log secrets, tokens, passwords, raw audio or unnecessary PII.

## Pull request gate

Summarize the feature, why it is needed, tests and safety implications; link evidence. CI runs backend/API security, Playwright mobile flow, Firestore emulator and container jobs. Run affected tests locally; do not call skipped or fake-provider tests live verification. Follow the deployment gate before release.
