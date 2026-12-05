# V3 remaining work

Draft [PR #21](https://github.com/Shasidharyadav/Hisaab/pull/21) targets `develop` from `refactor/interactive-workflows`. The comparison baseline is `6dcd514aab5ce671bae252ed832bf1a95a32cf84`. The PR's Checks and Commits views identify the exact head, build and scan artifacts.

## P0 — Release acceptance

- **Implemented but awaiting live validation.** Run an authorized staging matrix against current Firebase roles and two isolated tenants. Exercise revoke/logout mid-turn, interruption before draft delivery, provider disconnect, concurrent approval with limited stock, and retry after losing a successful HTTP response. Require zero unauthorized commits, duplicate commits, and cross-tenant exposures in the matrix.
- **Identified but unresolved.** Obtain the production role policy sign-off. The existing product permits operators to approve their own sales, and reserves stock receipt and repayment approval for owners. Any additional owner-only approval policy needs matching product, API, and client requirements.
- **Implemented but awaiting live validation.** Map deployed image digests to their own dependency/OS scan reports and SBOMs. Review each open advisory and document accepted risk explicitly. Verify service identities, secrets, ingress, backups, and a restore-to-isolated-project drill before roll-out.

## P1 — Real merchant latency, multilingual quality and voice

- **Identified but unresolved.** Obtain a teammate's sanitized request ID, revision, channel, region, model and client timings for the reported slow requests. Benchmark the baseline and PR with matched staging configurations, sample sizes and four language groups. Use the same supported model IDs on both revisions wherever compatible, plus identical store fixtures, corpus and consented recordings. Attribute any model change separately. Record failures and timeouts in the denominator.
- **Implemented but awaiting live validation.** Request an authorized Vertex staging project with ADC, Gemini Flash, Gemini Live and optional Speech-to-Text entitlement. Collect at least 100 eligible English, Telugu, Hindi and code-switched recordings across noise conditions. Validate P95 targets of 3 s for lookups, 5 s for drafts and 10 s for complex analytics. Include clarification, tool accuracy, draft correctness, first audio, cancellation and billing reconciliation.
- **Identified but unresolved.** Capture real Flutter startup and memory, mobile and web time to first useful response, connectivity recovery, voice barge-in and background transitions on actual devices. Validate PWA offline audio retention and secure storage in the device matrix.
- **Identified but unresolved.** Measure response delays from context loads, provider network/retries and post-tool work before introducing further caching. Firestore first-run/warm latency, contention, billed reads, reconnect and higher concurrency remain unmeasured. Catalogue substring search still scans at most 1,000 documents of one type. SQLite all-time summaries still parse persisted sale and repayment rows.

## P2 — Operational follow-through

- **Identified but unresolved.** Distinguish device, gateway, provider and database timings in correlated logs. Add exact billed read/write counts where supported, voice turn model/tool budgets to dashboards and a per-operation cost reconciliation against billing export. Configure alerts only after observing staging distributions.
- **Identified but unresolved.** Review pagination beyond the current bounded latest-100 and 1,000-record catalogue policy. Revisit transactional totals contention only if staging measurements show sustained retries.
- **Implemented but awaiting live validation.** Cloudflare guidance is in the [edge runbook](CLOUDFLARE_EDGE_SECURITY.md). Apply it only in an authorized zone. Verify NDJSON streaming, WSS authorization and cancellation through the proxy, direct origin restrictions, and cache bypass.
- **Not applicable to this change.** New storage engines, distributed workers, Kubernetes and production resource provisioning. Existing integration remains deployable as a modular FastAPI application subject to the gates above.
