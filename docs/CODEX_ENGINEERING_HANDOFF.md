# Hisaab engineering handoff

## Current review · V3 interactive workflows

[Draft PR #21](https://github.com/Shasidharyadav/Hisaab/pull/21) targets
`develop` from `refactor/interactive-workflows`. Its baseline is
`6dcd514aab5ce671bae252ed832bf1a95a32cf84`, which includes the merged Alpine
runtime in #18, financial safeguards in #19 and unit/UI changes in #20. The
core V3 refactor is `8811f04ae22e5024f4a5253cbffde47e2b3ebc76`, the web/native
refresh change is `b1d24f59dbf9252d6d9270f48c94fe9bd075acbf`, and the first
complete audit and backend follow-up commit is
`93af9d63d9b14dfd511b199521e9a6d171bf29f2`. Use the PR head for the subsequent
stream cleanup and verification changes.

- **IMPLEMENTED.** Direct Live business functions, typed ADK limits, scoped
  reads, transactional Firestore batch reads, role-aware tools, approval and
  stream cleanup, and selective client refreshes. [V3 architecture](V3_ARCHITECTURE.md)
- **TESTED.** Local Python, Chromium, serial and concurrent SQLite benchmark
  runs, and the text evaluation manifest preflight. The combined local suite
  finished with 79 passed and 7 skipped. [Performance](V3_PERFORMANCE_REPORT.md)
- **VERIFIED.** CI on `93af9d6` passed tests, Firestore emulator, real SDK
  construction, Compose smoke, security checks and release scan jobs. The
  earlier `b1d24f5` scan artifacts reported zero OSV matches in the three image
  variants. Check the latest image-specific reports for the final head.
  [CI](https://github.com/Shasidharyadav/Hisaab/actions/runs/47497051616) ·
  [Security](https://github.com/Shasidharyadav/Hisaab/actions/runs/47497051657) ·
  [Release audit](https://github.com/Shasidharyadav/Hisaab/actions/runs/47497051615)
- **DEPLOYED.** No deployment was performed.
- **BLOCKED.** Live Vertex and Firebase staging verification, consented audio
  trials, reconciled cloud billing and Cloudflare zone verification require
  staging access. [Remaining work](V3_REMAINING_WORK.md)
- **NOT IMPLEMENTED.** New infrastructure and any change to the ordinary sale
  role policy. Production acceptance is pending staging verification. [Audit findings](V3_ENGINEERING_AUDIT.md)

## Previous assessment

Assessment snapshot: 2026-12-04 UTC. Repository: https://github.com/Shasidharyadav/Hisaab.
The integration baseline is `develop` at `c609cf266bc7ac710060637bd1ee97226be9b1ef`.
Historical Codex assessment follows. Status update: PR #19 was merged into develop and PR #20 subsequently merged quantity and UI changes. PR #18 is being completed on top of develop at `9ebcb9259474a1717f80ce52e220f9cd9ba140aa`; #16 and #17 remain superseded. The former Debian findings are historical. See the current release audit, not these historical counts, for final candidate acceptance.

| Scope | Branch | Exact implementation commit | Pull request |
|---|---|---|---|
| Financial transactions and local security | `feature/financial-safeguards` | `a4383c286de4a8abedbd7329d9f3b0ac4c9e6747` | [#19](https://github.com/Shasidharyadav/Hisaab/pull/19) |
| Release and supply chain | `feature/release-verification` | `7932f64f02387b3cdf636a2aed92d0f0b4c4b3f0` | [#18](https://github.com/Shasidharyadav/Hisaab/pull/18) |

Use the implementation SHAs for runtime and build review. The financial draft
PR also carries a documentation-only handoff update. The initial
release audit ran on #17 commit `7f697633254fe85f110a4e8f0935917e9ecbd9ab`.
The release verification branch changes build and CI inputs. The first PR
changes runtime code, tests and the emulator test selection.

## IMPLEMENTED

- **P0, contention and interrupted responses.** Translate exhausted Firestore
  contention to a redacted HTTP 503. The application makes no extra transaction
  attempt after the SDK finishes. Tests simulate a lost response after a sale
  or restock commit and verify that the same approval returns one receipt and
  changes stock once. The REST contract describes explicit replay.

- **P0, financial policy.** Canonicalize record UUIDs before aggregating sale
  lines and calculating quantity, stock and rounded paise. Versions captured
  inside the preparation transaction are checked inside the commit transaction.
  The same scheme protects repayment and restock approvals. Changes that later
  return to earlier values invalidate old drafts. Existing committed results
  still replay with the original approval checks. Tenant and actor binding
  remain enforced by Firestore. The tools still only prepare drafts.
- **P0, local trust boundary.** Check loopback Host for local HTTP and WebSocket
  requests and check the corresponding browser Origin for mutations and
  WebSockets, including direct Python startup. The launcher defaults to loopback
  in direct local mode. Compose uses its configured origin and loopback port
  mapping. Browser security tests exercise both launch modes.
- **P1, audit evidence.** Pin the Python multi-platform base index and existing
  Actions and scanner versions. Add scheduled Docker and Actions update
  proposals targeting develop. Audit the default cloud image, managed image
  and local image separately. Preserve findings as failures and upload variant
  identity, CycloneDX inventory, and full OSV results. The original scan
  generated valid vulnerability JSON, but OSV's offline SBOM mode failed on
  Debian metadata. The follow-up uses a pinned Syft image with networking
  disabled for inventory and keeps OSV for advisory matching.

| Files | Scope |
|---|---|
| `app/core.py`, `app/firestore_store.py` | Versioned review, shared identity canonicalization, atomic stale rejection |
| `app/security.py`, `app/main.py`, `app/serve.py` | Local ingress and bind settings |
| `tests/test_transaction_invariants.py` | Shared SQLite and emulator checks for alias aggregation, stock exhaustion, integer half-up rounding, stock and balance changes, concurrent retry and legacy receipts |
| `tests/test_security.py`, `tests/test_observability.py`, `tests/test_translations.py` | Gateway regressions and realistic local test hosts |
| `docs/DECISIONS.md`, `.github/workflows/ci.yml` | Rollout and rollback notes, emulator regression selection |
| `Dockerfile`, `.github/dependabot.yml`, workflows `ci`, `security`, `native`, `native-preview`, `release-audit` | Immutable inputs and supply-chain verification |
| `docs/RELEASE_SECURITY_CHECKLIST.md` | Image verification and outstanding controls |
| `docs/CODEX_ENGINEERING_HANDOFF.md`, `docs/CODEX_SECOND_REVIEW_PROMPT.md`, `docs/CODEX_CONTAINER_FINDINGS.md` | Evidence, continuation, independent review and advisory register |

Firestore uses each transactional snapshot's update timestamp. SQLite uses
additive revision tables and stock/balance triggers, preserving older tables
and positional inserts. Cash-only sales avoid an unnecessary customer balance
write. Pending approvals prepared before the upgrade require fresh review.
Drain old application revisions on rollout. Existing receipts remain replayable.
Rolling back to pre-upgrade code restores the earlier value-only check.
The SQLite metadata adds local writes and retains expired draft metadata until
a separate retention policy is implemented.

The base digest pins the starting point for both build stages. APT patches and
ranged Python dependencies still vary with time. This preserves patch intake
while leaving reproducible resolution incomplete. Maintain the separate
inventory and vulnerability checks. An image inventory does not establish
reachability or constitute signed provenance.

## TESTED and VERIFIED

| Check | Observed result |
|---|---|
| #19 follow-up Python without browser, emulator or ADK SDK | 61 passed, 7 skipped |
| #19 Firestore emulator and SQLite | 19 passed, including direct and SDK-wrapped contention, unrelated error preservation and shared financial invariants |
| Baseline Python excluding Playwright, Firestore emulator and ADK SDK | 52 passed, 2 skipped |
| #16 Python with the same exclusions | 58 passed, 7 skipped, including 5 parametrized emulator cases |
| #16 mobile web/PWA tests | 2 passed with headless system Chromium 156 and Playwright; the runner selection used a temporary plugin outside Git |
| #16 standalone Firestore 1.22.0 and SQLite | 16 passed on rerun. One earlier run had 15 pass and the existing concurrent Firestore test exhausted its five lock attempts. An initial disk-full attempt prevented creation of temporary test directories. The baseline emulator suite passed all 6 tests in a separate run. The transient abort remains a contention signal. |
| Lint and generated content | `git diff --check`, Actionlint 1.7.10, `node --check static/app.js`, and localization consistency check passed |
| History secret scan | Gitleaks 8.24.3 with full redaction and `--all`: 74 commits, no leaks reported. GitHub alert access is discussed below. |
| Baseline GitHub checks | [CI](https://github.com/Shasidharyadav/Hisaab/actions/runs/47367163971) and [Security](https://github.com/Shasidharyadav/Hisaab/actions/runs/47367163804) passed |
| #16 original implementation GitHub checks | [CI](https://github.com/Shasidharyadav/Hisaab/actions/runs/47369959996) passed unit, browser, emulator, managed SDK import/schema, Compose health, Host boundary and persistent demo checks. [Security](https://github.com/Shasidharyadav/Hisaab/actions/runs/47369959852) passed. [Native](https://github.com/Shasidharyadav/Hisaab/actions/runs/47369959827) passed Android and iOS builds. |
| #17 first release audit | [Audit and artifacts](https://github.com/Shasidharyadav/Hisaab/actions/runs/47370309539). Dart resolution audit passed. All three images built and passed smoke imports. Each vulnerability scan exited 1. The initial offline SBOM step failed separately on all variants. |
| #17 follow-up workflows | [CI](https://github.com/Shasidharyadav/Hisaab/actions/runs/47370891609), [Security](https://github.com/Shasidharyadav/Hisaab/actions/runs/47370891608) and [Flutter UI preview](https://github.com/Shasidharyadav/Hisaab/actions/runs/47370891619) passed. [Release audit](https://github.com/Shasidharyadav/Hisaab/actions/runs/47370891613) published three verified CycloneDX artifacts. OSV findings were identical to the first run and failed all three scan jobs. [Native](https://github.com/Shasidharyadav/Hisaab/actions/runs/47370891603) was queued at the evidence snapshot. |

Verified local emulator artifact SHA-256
`9b6498b7f62714d67f48f59b3818883cd682dbcd46b9f59511de81c97bb5166c`.
A normal local Compose build hit the managed Cloud proxy's CA trust in Docker.
A transient BuildKit CA mount restored verified PyPI TLS. The local image
built after recovering disk space. The local container smoke and archive
scanner later ran out of VFS disk space when creating a container. GitHub CI
provided Compose, image and scan evidence. No comparison of alternative
images, cold-start time, build time or production p50/p95/p99 was measured.

## Security findings by severity

Severity here prioritizes engineering review. Container rows retain scanner
severity independently. This is a source, test and artifact assessment guided by
OWASP ASVS, Web/API Top 10 and mobile guidance. A complete ASVS/MASVS
control-by-control verification and live penetration assessment remain open.

| Severity | Finding and status | Remaining action |
|---|---|---|
| Critical, scanner rating | OSV flags `CVE-2019-1010022` CVSS 9.8 on `libc6` and `libc-bin` in every image. Debian marks it unfixed for trixie with urgency unimportant. | Verify advisory applicability with the exact runtime and complete risk disposition. Keep the gate blocking. |
| High | Equivalent product IDs could be treated as separate draft lines before the Firestore adapter normalized them, undermining combined stock and ledger checks. **Fixed and tested.** | Stage concurrent purchase verification against authorized Firestore. |
| High | Value-only stale checks let a prior draft remain valid after intervening stock or credit transactions restored the values. **Fixed and tested.** | Roll out with all earlier revisions drained, and verify legacy receipt replay. |
| High, exposure-dependent | Direct local startup lacked the configured Compose Host/Origin checks. **Fixed and tested.** | Keep local mode on loopback and verify the deployment ingress independently. |
| High, open | Legacy owner-only movement routes accept an approval boolean and replay ID rather than the expiring movement draft protocol. Local legacy replay IDs are checked as UUIDs but stored as supplied. | Confirm there are no active external callers before retiring the direct mutation contract. Preserve historical receipts. |
| High, open | Cloud controls and live tenant isolation have no acceptance evidence in an authorized project. | Stage Firebase auth, revocation, owner/operator and cross-shop boundaries. Validate IAM, ingress, quotas, backups, restore, shutdown and rollback. |
| Medium, open | Finance API reports exhausted Firestore contention explicitly. Existing shared per-shop totals and login quota records may still contend under load. | Measure lock and RPC latency. Measure both fresh and replay requests under contention. Preserve single-commit and ambiguous-response retry semantics. |
| Medium, open | Agent tools repeatedly load broad shop snapshots, and several Gemini clients lack explicit lifecycle cleanup. Model turns can return considerable business context. | Measure read amplification first. Add purpose-specific, bounded reads, enforce output/token ceilings, and close provider clients on normal, failure and cancellation paths. |
| Medium, open | The local store retains expired drafts, telemetry and workflow history. Browser audio expiry depends on client cleanup. | Define retention and reconciliation, test deletion and recovery, and validate device retention behavior. |
| Medium, open | Application request bodies are size-bounded. Slow inbound reads need an explicit edge/application deadline review. Public localization endpoints and AI credentials/quotas require production acceptance. | Validate denial-of-service protection at the edge and provider budgets with bounded staging tests. |
| Medium, open | Dependencies remain partially ranged. Flutter lacks a checked-in application lock, generated native projects have separate transitive build inputs, and variant SBOMs lack signed release provenance. | Freeze compatible dependency sets, document license policy and compare amd64/arm64 images. Verify the approval rule actually gates release. |
| Lower, open | The startup health endpoint is liveness-only. Production tracing, SLOs, alerts and cost reconciliation are not configured in this environment. | Implement readiness for real dependencies and verify alert delivery, tracing and production cost attribution. |

The 2026-12-04 audit found 183 package/advisory matches per image across 79
unique advisory IDs, identical at the Debian package/version level. Each image
had 2 critical-rated matches for one unique advisory, 72 high, 89 medium,
14 low and 6 unscored matches. The reports listed no Debian 13 fixed versions
for the matched entries. The detailed register preserves every advisory,
affected binaries, scores, sources and exposure limits. Independent
advisory-specific reachability remains open. [Vulnerability register](CODEX_CONTAINER_FINDINGS.md)

GitHub reported Dependabot alerts disabled. Code-scanning and secret-scanning
alert endpoints returned 403 to the integration, so their findings remain
unknown. Local history and CI security results are separate evidence.

## BLOCKED, NOT IMPLEMENTED and DEPLOYED

**BLOCKED**. Production acceptance requires an authorized staging project,
billing approval, project service identities and IAM, Firestore/Firebase
configuration, provider model entitlement, opt-in representative audio, and
physical Android/iOS devices with approved app configuration. These were
unavailable. External penetration testing, live-load tests and real-provider
voice trials were not executed. Use the existing synthetic, emulator and
real-provider evaluation categories and retain each independently.

**NOT IMPLEMENTED**. Whole-repository refactor, service decomposition,
production infrastructure automation, major Gemini/ADK behavior upgrades,
mobile UI changes, provider-cost controls beyond existing quotas, end-to-end
tracing delivery, formal SLOs, reproducible package integrity locks, signed
build provenance, comparable image-candidate scans and complete production
performance/evaluation coverage remain open. The existing product workflow
continues to use reviewable business drafts.

**DEPLOYED**. No deployment, billing resource, policy change on main, or
production data mutation was performed. Production release is blocked by
container findings, unresolved per-advisory analysis, cloud acceptance and
platform/device validation.

## Continuation

1. P0. Recheck approve/cancel behavior with version metadata across a mixed
   release, historical receipt replay, mobile interrupted approvals and
   exhausted Firestore contention. Decide how to retire legacy direct movement
   routes after examining clients and historical replay records.
2. P1. Review the fresh variants' artifacts, corroborate advisories and select a
   supported image using equivalent scan flags, SDK imports, size, build time,
   non-root startup and both amd64/arm64 builds. Lock dependencies and
   require reviewed signed build metadata. Resolve the alert API access gaps.
3. P1. With authorization, stage the cloud ingress, service identity, backup,
   restore, rollback, Firebase session and tenant checks. Review official
   regional Gemini and ADK support for the exact models before changing their IDs.
4. P1/P2. Bound provider clients, tool context, request and cancellation
   lifecycles. Review arguments, indirect instructions, session memory,
   privacy and audio retention with targeted regression tests. Add measured
   storage, API, WebSocket and device benchmarks before optimizing.
5. P2/P3. Complete browser and native accessibility, locale and device
   acceptance. Run at least 100 representative consented voice trials when
   credentials and recordings exist, and reconcile billed cost against safely
   completed workflows. Apply release operations, SLO and developer-guide updates
   using verified results.

## Follow-up integration: Alpine candidate

The three Alpine comparison jobs passed on amd64 using full OSV package inventories (local, cloud and managed); see [comparison evidence](https://github.com/Shasidharyadav/Hisaab/actions/runs/47376551467). The actual Dockerfile now uses the tested pinned Alpine base; the release audit still blocks on any findings and verifies nonempty OS and Python inventories. The historical Debian comparison is available manually, with failures preserved. The latest develop financial regression selection is retained. Fresh integrated CI and image/SBOM results are required before merge. ARM64, full dependency locks and authorized cloud acceptance remain outstanding. No live deployment or Cloudflare policy changes were made.
