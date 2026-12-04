# Contributing

## Branch workflow

`main` = stable release; `develop` = integration; `feature/<name>` = scoped change. Start with git switch develop, git pull --ff-only, then git switch -c feature/<name>. Open PRs into develop, keep changes small, require passing CI and review. Do not push secrets or real customer/audio data. Do not merge main until release approval.

## Engineering standards

- Use typed API boundaries, integer paise, explicit quantity units and authoritative server data.
- Model tools are untrusted proposals: no direct commit, external payment or messaging tool.
- Keep local and Firestore adapters behaviorally aligned. Add tests for stale state, duplicate retry, credit limits, invalid inputs and cross-shop access on financial changes.
- Use isolated temporary databases for tests. Never seed runtime storage or use actual customer records for QA.
- Add setup, rationale and limits to the relevant docs when changing architecture. Mark claims implemented, locally tested, emulator-tested or live-verified.
- Include meaningful error messages and do not log secrets, tokens, passwords, raw audio or unnecessary PII.

## Pull request gate

Summarize the feature, why it is needed, tests and safety implications; link evidence. CI runs backend/API security, Playwright mobile flow, Firestore emulator and container jobs. Run affected tests locally; do not call skipped or fake-provider tests live verification. Follow the deployment gate before release.
