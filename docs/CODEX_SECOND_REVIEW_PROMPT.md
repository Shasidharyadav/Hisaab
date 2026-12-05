# Independent Hisaab V3 engineering review

ChatGPT, independently review Hisaab as a principal engineer. The repository is
https://github.com/Shasidharyadav/Hisaab. Inspect draft [PR #21](https://github.com/Shasidharyadav/Hisaab/pull/21)
from `refactor/interactive-workflows` into `develop`. Start with exact baseline
`6dcd514aab5ce671bae252ed832bf1a95a32cf84` and exact V3 review anchor
`93af9d63d9b14dfd511b199521e9a6d171bf29f2`. Then fetch the current PR head and
record its exact SHA. Inspect the post-anchor NDJSON cleanup and benchmark
changes as part of the same review.

Read AGENTS.md and the four documents prefixed V3 in docs. Independently trace
the code and verify build and scan artifacts for the actual commits. Hisaab
takes voice or text instructions and produces factual business information or
a reviewable draft. Explicit session-scoped approval is required for financial
commits. Preserve tenancy, actor binding, idempotency, integer money and
version revalidation.

Review the removal of downstream ADK calls from Live, the typed agent cap and
function schemas, read-only shortcuts, name and quantity handling, targeted and
transactional batch reads, draft disposal, owner-only movement tools, and
web/native dashboard behavior. Check that no model receives a commit
capability or an approval token. Review the optional managed route separately.

Reproduce tests and evidence. Local Python with Chromium, SQLite benchmark
runs at one and four workers, manifest preflight, localization generation,
syntax and diff checks were executed. The local browser-inclusive suite had
79 passes and 7 skips. Provider SDK and emulator
coverage came from GitHub Actions. Verify
[CI](https://github.com/Shasidharyadav/Hisaab/actions/runs/47497051616),
[dependency and secret checks](https://github.com/Shasidharyadav/Hisaab/actions/runs/47497051657)
and [release scans](https://github.com/Shasidharyadav/Hisaab/actions/runs/47497051615)
for the review anchor, and the latest checks linked from the PR. Download the
image JSON and SBOMs before drawing an advisory conclusion. Read the test
results for the Android and iOS actions independently.

The reported 30–60 second responses and 5–8 model executions lack correlated
traces. There were no authorized live provider runs, cloud cost measurements,
consented audio recordings, Cloudflare zone checks or production deployments.
The SQLite numbers measure component latency. Confirm or correct the
conclusions from observed evidence.

Proceed in this order.

1. Validate tenant and role gates, concurrent approvals, lost responses, and
   interrupted or unpublished drafts. Verify that tests exercise the affected
   behavior.
2. In an authorized staging project, compare identical authenticated
   multilingual typed and Live requests between revisions. Measure model turns,
   provider wait, Firestore reads, latency percentiles, failure rates, and
   reconciled costs. Include 100 consented trials where available.
3. Review Cloud Run and Cloudflare ingress, mobile device behavior, supply-chain
   artifacts, backups, and release prerequisites.
4. Document unresolved security, correctness or performance findings by
   severity. Show the tested commit SHAs and links. Do not merge or deploy
   without explicit authorization.
