# Independent Hisaab engineering review

ChatGPT, independently review Hisaab as a principal engineer. Repository:
https://github.com/Shasidharyadav/Hisaab. Integration target: `develop` at
`c609cf266bc7ac710060637bd1ee97226be9b1ef` when this assessment began.

Reproduce review on these exact implementation heads before reviewing a later
integration result:

- `feature/financial-safeguards` at
  `a4383c286de4a8abedbd7329d9f3b0ac4c9e6747`, [draft PR #19](https://github.com/Shasidharyadav/Hisaab/pull/19).
  The PR has a follow-up handoff document. The implementation canonicalizes
  record UUIDs, checks stock and balance versions during financial approval,
  retains committed replay, adds default local HTTP and WebSocket Host/Origin
  checks, and runs shared SQLite and Firestore regression tests. Follow-up changes map exhausted contention to HTTP 503 and test replay after an interrupted response.
- `feature/release-verification` at
  `7932f64f02387b3cdf636a2aed92d0f0b4c4b3f0`, [draft PR #18](https://github.com/Shasidharyadav/Hisaab/pull/18).
  It pins the Python image, GitHub Actions and scanner images, adds base/action
  updates, and scans each cloud, managed and local image with OSV. The follow-up
  generates each CycloneDX inventory with Syft separately from OSV.

Read AGENTS.md, the source, diffs and the reports yourself. Treat this handoff as
claims to verify. Inspect the baseline branch and both PR refs and check their
actual Actions results and artifacts. Hisaab's core workflow is multilingual
voice or text to a deterministic, reviewable merchant transaction. Gemini and
ADK may prepare drafts. Financial writes require explicit approval and preserve
integer money, atomicity, actor binding, tenant isolation and replay behavior.

Latest financial follow-up: 61 Python tests passed with 7 skips. The SQLite and Firestore emulator suite passed all 19 cases. Baseline: 52 Python tests passed with 2 skips. The financial PR
had 58 passed and 7 skipped without browser/emulator/ADK dependencies, plus 2
headless PWA browser tests. Isolated emulator/SQLite tests passed 16 on rerun;
the baseline standalone emulator passed 6. An earlier updated run had 15
passes and a Firestore lock exhaustion failure on an existing concurrency test.
CI passed unit/browser, emulator, managed SDK/schema and Compose smoke checks
for the implementation. Actionlint, JS syntax, localization generation and
Gitleaks over 74 commits passed. See [CI](https://github.com/Shasidharyadav/Hisaab/actions/runs/47369959996)
and [Security](https://github.com/Shasidharyadav/Hisaab/actions/runs/47369959852).

The first release audit built and scanned the three variants at
`7f697633254fe85f110a4e8f0935917e9ecbd9ab`. The Dart audit passed and
OSV reported 183 matches per variant across 79 unique advisories. One unique
critical-rated advisory, CVE-2019-1010022, affects two glibc packages. Debian
rates it unimportant and lists it as unfixed. The initial offline OSV SBOM step
failed on Debian metadata. The follow-up published all three Syft inventories
and reported the same vulnerability inventory. Independently check the artifacts
and read the JSON, including affected ranges, source/binary mapping and OSV/Debian
discrepancies. Current scan results establish neither advisory reachability nor
runtime package risk acceptance. [First audit](https://github.com/Shasidharyadav/Hisaab/actions/runs/47370309539)
[Follow-up audit](https://github.com/Shasidharyadav/Hisaab/actions/runs/47370891613)

Local full image scans and smoke execution were limited by Docker VFS disk
capacity after a verified-TLS local build. GitHub reports disabled Dependabot
alerts and returns 403 for code- and secret-scanning alerts. No authorized cloud
project, physical device acceptance or consented audio was available. No
production provisioning, deployment, benchmarks, billed-cost reconciliation
or production acceptance result was recorded. See
[engineering handoff](CODEX_ENGINEERING_HANDOFF.md) and
[container findings](CODEX_CONTAINER_FINDINGS.md) for evidence and exact checks.

Proceed in this order:

1. P0. Inspect transactional freshness, UUID canonicalization, approval replay,
   tenant and actor restrictions, revocation and the local ingress model.
   Independently verify mixed-version rollout, SQLite compatibility, Firestore
   contention and interrupted approvals. Determine the transition path for
   legacy owner-only movement endpoints without losing replay safety.
2. P1. Triage all three variant reports, confirm fixes/mitigations and measure
   equivalent scans on alternative supported images. Audit resolved Python and
   Flutter/native dependencies, lockfiles, action pins, licenses and provenance.
   Treat unresolved vulnerability and alert access as explicit release gates.
3. P1. Verify staging IAM, controlled ingress, Firebase, Firestore backups and
   restores, actual Gemini/ADK capabilities, provider quotas and privacy. Obtain
   authorization and credentials before connecting to any billable or live service.
4. P2. Improve provider cleanup and cancellation, tool read and model budgets,
   tracing, SLOs and bounded performance benchmarks after establishing a
   baseline. Independently verify AI output and trajectory safety. Run real
   speaker/audio trials only with consent and authorized credentials.
5. P3. Verify web and Flutter accessibility, localizations and physical device
   behavior before UX and developer-guide improvements. Preserve simple
   merchant workflows.

Report evidence and exact SHAs. Classify implementation, testing, verification,
deployment, blocked work and pending work distinctly. Work against develop
through scoped branches. Leave main and production untouched.
