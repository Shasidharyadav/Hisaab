# Production security acceptance — operator runbook

No live cloud resources are provisioned by this document or CI. Do not publish a deployment that has not passed these checks. Use an isolated authorized project/shop and disposable test identities; do not use real merchant data.

## Repository and supply chain
- Require the CI, native builds, security checks and release audit jobs to pass before external release.
- Review accessible Git history for secrets with Gitleaks. Rotate any exposed credentials before publication; a clean scan does not guarantee absence.
- Review actual Python resolution, Flutter lockfile scan and built image audit. Resolve findings before public deployment. Retain the scan run IDs and resolved package manifests alongside the release commit. Review dependencies again when rebuilding; current ranges are not immutable locks.
- Restrict Actions permissions; review/pin action revisions and release image digest before production.

## Authorized cloud project
- Confirm project, budget alerts, project quotas and dedicated runtime service account. Use ADC, never uploaded keys.
- Configure Firebase Auth, Firestore rules, per-collection TTL, least-privilege IAM and audit logging. Review IAM grants for excessive roles, especially owner/editor.
- Configure HTTPS external load balancer, serverless NEG and Cloud Armor rate-based protection for sign-in routes. Restrict Cloud Run ingress to internal and Cloud Load Balancing; verify the default service URL cannot bypass the edge policy. Use an approved public origin for both clients; validate WebSocket connectivity. Keep distributed login limits as defense in depth.
- Confirm application origin, service identity, model access, reviewer-account isolation and budget/max-instance bounds before opening ingress.

## Authentication/authorization acceptance
With separate owner and operator test users and a second isolated shop, verify:
1. Invalid credentials and disabled/revoked accounts cannot authenticate. Repeated login attempts receive 429 for both web and native; wait for the configured window before valid sign-in tests.
2. Replaying a copied test session after successful logout receives 401. Recheck active voice authorization after revocation; allow the documented recheck interval.
3. Operators can read and create/confirm valid sales, but cannot modify catalogue, commit stock or repayment actions, or read owner diagnostics. Owner approvals remain actor-bound.
4. Wrong-shop IDs, expired/cancelled drafts and token reuse across actors fail without financial mutations. Repeat the same approved request to verify a single commit.
5. Test mobile offline logout separately: local deletion is not proof of server revocation. Use Firebase admin revocation for compromised accounts.

## Recovery
- Configure Firestore managed backups/PITR and define recovery objectives before using real records.
- Restore a backup to a separate isolated database/project; never overwrite the active database during a drill. Verify counts, totals, stock, balances, replay IDs and sampled immutable sales against a documented snapshot. Record actual restore duration and data loss window.
- Test a deployment rollback to a previously reviewed image and re-run the API/voice/transaction smoke tests.

## Load and penetration acceptance
- Obtain permission, use a dedicated staging deployment and cap concurrency, request counts and spend.
- Exercise valid sale previews/commits, retry/idempotency, invalid cross-tenant attempts, login limits and voice cancellation. Verify financial invariants, provider failures and bounded quotas.
- Measure latency/error distributions and cost from actual telemetry/billing; do not fabricate numbers. Perform authorized independent penetration review and triage before production.
- Record the release SHA, date, test identity aliases, observed results, evidence links and unresolved findings; never include passwords, tokens, real records or raw private audio.

Status: these are acceptance procedures, not evidence of cloud provisioning, backup restoration, penetration testing or performance certification.

## Base image selection (2026-12-04)

The previous OSV image audit reported 93 findings on unpatched Python slim, 63 after available Debian and pip updates (zero critical, zero fixes available at that scan), and 197 on a Distroless Python 3.13 candidate (four critical, 14 fixable). These are historical scanner findings, not unique CVE counts or proof of exploitability. The Distroless candidate was rejected. The release candidate returns to Python 3.12 slim-trixie, upgrades Debian packages during each fresh build, installs pinned ADK/GenAI dependencies into an isolated venv, removes pip and bundled installer wheels from runtime, and preserves the non-root localhost demo. The new image must be rescanned; do not infer its counts from prior scans. Keep the full scan as a blocking release check; do not suppress unfixed CVEs. Review remaining findings individually with upstream advisories and documented mitigation before authorizing a production release.

## Per-variant image evidence

The release audit builds and scans each amd64 variant independently: Cloud Run
default, managed runtime, and the local Compose image. Every image job records
the local image ID, architecture and size, and uploads its CycloneDX inventory
and full OSV JSON report. A scan failure remains a failed job and the other
variants continue. Review advisory IDs, affected versions, fix availability and
reachability against the exact variant before release.

The Dockerfile pins the published Python 3.12 slim-trixie multi-platform index.
Dependabot proposes Docker and GitHub Actions updates against `develop`. Verify
the digest and rerun all variant checks for every update. The build still
consumes current Debian security packages and ranged transitive Python
dependencies. The base pin alone provides a stable starting image. Full
dependency locks, signed provenance and arm64 scans remain release work.

For a Cloudflare-proxied staging hostname, use the [Cloudflare edge security runbook](CLOUDFLARE_EDGE_SECURITY.md).

## Debian advisory cross-check

On 2026-12-04, all 79 distinct source-package and CVE pairs from the
[three image reports](https://github.com/Shasidharyadav/Hisaab/actions/runs/47370891613)
were matched against Debian's trixie security tracker dataset. The tracker
reported 77 open and 2 undetermined. It listed no fixed trixie version for
those pairs. Debian assigned 26 `unimportant` and left 53 urgencies unassigned.
These are vendor classifications. Keep the OSV severity and blocking scan
results alongside them.
[Debian security tracker dataset](https://security-tracker.debian.org/tracker/data/json)

- `CVE-2019-1010022` in glibc is open with Debian urgency `unimportant`. The
  image scanner rates it critical. Keep both classifications and verify
  runtime applicability before release.
  [Debian advisory](https://security-tracker.debian.org/tracker/CVE-2019-1010022)
- `CVE-2025-8941` in pam and `CVE-2026-119586` in SQLite are undetermined for
  trixie. Treat applicability as unresolved and check updated vendor status
  before authorizing a release.
  [PAM advisory](https://security-tracker.debian.org/tracker/CVE-2025-8941)
  [SQLite advisory](https://security-tracker.debian.org/tracker/CVE-2026-119586)

A local comparison candidate used the official Python 3.12 Alpine index
`sha256:c5ba3deef00c7758561a0f03c26f44f10589263d40e732b8748e0d1f38f6dd89`.
The experiment retained the application build and replaced Debian patching
with `apk upgrade --no-cache`. The first build hit the managed proxy's TLS
trust settings. A temporary trusted CA mount resolved that issue. The retry
reached runtime assembly, but the Docker VFS storage filled during a COPY.
There is no completed candidate image, scan, size comparison, or cloud SDK
compatibility result. Repeat the same experiment on a runner with sufficient
disk before considering a base change.
