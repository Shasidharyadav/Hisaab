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
reached runtime assembly, where local Docker VFS storage filled during a COPY.
The hosted comparison below completed all six builds.

### Reachability review for critical- and high-rated Debian findings

The release entrypoint is Python running as UID 65532. Compose drops all
capabilities, disallows privilege escalation through exec, and uses a read-only
root filesystem. Treat production controls separately. The CycloneDX reports
show installed libraries and files. Application source review establishes the
supported call paths below. Native dependency transitive calls require further
verification. [Trixie runtime inventories](https://github.com/Shasidharyadav/Hisaab/actions/runs/47370891613)

| Affected area | Evidence and disposition |
|---|---|
| glibc thread mitigations and dynamic loading | Python uses glibc. CVE-2019-1010022 describes a mitigation bypass that requires a separate memory corruption issue. CVE-2019-1010023 concerns the dynamic loader handling untrusted native code. The app uses installed extensions and has no native-plugin upload path. Keep runtime files and extension inputs under release control. The impact of a native dependency defect remains open. |
| glibc regex and gettext | The scanner also flags CVE-2018-20796, CVE-2019-9192 and CVE-2026-84243. The API uses Python regex for fixed validation patterns and ships its own language packs. Source review found no application call passing a merchant regex to glibc POSIX regex or setting the process locale from a merchant preference. Native SDK paths remain unverified. Preserve the process environment boundary. |
| SQLite zipfile, FTS5 and changesets | SQLite is installed in all images and used by the local store. The production server uses Firestore. The application's local schema uses ordinary tables, its SQL statements bind merchant parameters, and source review found no FTS5 tables, extension loading or changeset application. Keep the database directory controlled and accept only trusted backup sources. The scan entries still apply at the package level. |
| SQLite recovery shell, CVE-2026-119586 | The SBOMs include `libsqlite3-0` and do not list the `sqlite3` CLI package or `/usr/bin/sqlite3`. The advisory describes the shell's recovery command. The API does not offer recovery or accept database-file uploads. Verify any separate operator recovery tool and its input controls before using it on imported data. Debian marks the advisory undetermined. |
| util-linux, PAM, ACL and attribute tools | The application entrypoint does not invoke mounts, namespace entry, PAM login or filesystem administration. Firebase handles application sign-in. The advisory prerequisites concern local access, privileged helpers or path handling. Retain non-root and capability restrictions, verify the production runtime policy separately, and remove these components only after dependency and image smoke checks confirm that removal is safe. |
| ncurses and Perl | The ncurses `infocmp` file appears in all three images. The app runs no terminal inspection or Perl archive/document tooling. These advisory paths were not observed at the API boundary. Restrict operational shell access and assess removal alongside system package dependencies. |
| libstdc++ | Cloud native SDK dependencies may use this runtime library. Python source review cannot resolve the affected C++ call sites. Verify native dependency linkage and vendor patch status before risk disposition. Keep this category open. |

The application analysis does not establish absence of exploitable paths.
The release decision still requires updated upstream status, reachability review
where the image loads native code, and explicit disposition of the findings.

### Hosted Debian and Alpine comparison

The comparison used fresh Linux amd64 GitHub runners and the same Hisaab build
recipe, with Debian and Alpine package patch steps appropriate to each base.
Both upstream Python 3.12 base indexes were digest-pinned. Pip installation logs
show the same resolved package version sets for each matched pair in this run
(28 local, 83 cloud, 102 managed). Platform-specific wheel contents can differ
even with matching package versions. [Comparison artifacts and jobs](https://github.com/Shasidharyadav/Hisaab/actions/runs/47375336084)

| Variant | Trixie size / build | Alpine size / build | Alpine size reduction | OSV package–advisory matches (Trixie / Alpine) |
|---|---:|---:|---:|---:|
| Local | 65,537,871 bytes / 20 s | 40,223,913 bytes / 20 s | 38.6% | 183 / 0 |
| Cloud | 103,658,236 bytes / 43 s | 79,587,779 bytes / 40 s | 23.2% | 183 / 0 |
| Managed | 132,826,455 bytes / 54 s | 108,755,189 bytes / 73 s | 18.1% | 183 / 0 |

Sizes are Docker's reported image bytes. Times measure one uncached build per
runner, including dependency downloads. These timings do not measure startup,
runtime performance or production latency. All six images passed the non-root
HTTP and SQLite smoke checks. Cloud and managed variants also passed the
matching Firebase, Firestore, GenAI and ADK import checks. Both managed images
exposed the expected Vertex AI client entrypoint. These tests use disposable
local storage and no cloud credentials.

A second run with `--all-packages` confirmed scanner coverage. OSV detected 87
Debian OS package entries in each Trixie image and 38 Alpine OS package entries
in each Alpine image, plus 28, 83, and 102 PyPI packages in the local, cloud,
and managed variants respectively for both distributions. The rerun matched the
first run's findings. Each Debian image reported 183 matches across 79 distinct
advisories. OSV reported no matches in the three Alpine images in either run.
These results cover the detected packages in these exact amd64 images.
[Package inventory and audit artifacts](https://github.com/Shasidharyadav/Hisaab/actions/runs/47375828856)

**Base decision.** Keep the audited Debian base for now and keep the release
gate blocking. Alpine 3.24 main is supported through 2028-06-01. Its community
repository is outside the release's declared support scope. Of the 38
Alpine scanner entries per image, 36 appear in the official main index, one
is the generated `.python-rundeps` virtual package, and `libnsl 2.0.1-r2`
appears in community. This support gap applies to all three Alpine comparison
images. Docker Hub did not resolve an official `python:3.12-alpine3.25` tag
at the time of the check. Python 3.12 is in security support through October
2028. Re-evaluate on a supported Python image with full dependency coverage.
Repeat amd64 and arm64 scans, emulator and representative app tests, and live
SDK verification before adopting the candidate. Compare managed-runtime build
time in repeated runs if it affects the release pipeline.
[Alpine release support](https://alpinelinux.org/releases/)
[Alpine libnsl](https://pkgs.alpinelinux.org/package/v3.24/community/x86_64/libnsl)
[Python lifecycle](https://devguide.python.org/versions/)

## Alpine follow-up

Use the pinned Python 3.12 Alpine base selected after all three amd64 comparison variants passed full OSV scans and runtime smoke checks (run 47376551467). Earlier Debian scan results are historical. The actual candidate builds are audited separately for each variant with complete package inventories and CycloneDX SBOMs. A failed scan or empty OS/Python inventory blocks acceptance. The manual comparison workflow retains the rejected Debian comparator and does not suppress findings. ARM64 and live provider acceptance remain unverified; the pinned base is not a complete dependency lock. No production deployment is authorized by a green scan alone.
