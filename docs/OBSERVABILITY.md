# Production observability foundation

Always-on content-free structured application JSON logs, API request IDs, WebSocket durations and closure outcomes, streamed-response lifetimes, business operation outcomes, provider and tool spans, observed latency and reported usage. Cloud Trace is opt-in (5% head sampling by default, bounded batch export). No prompt, transcript, audio, image, business record, confirmation token, authorization header, raw URL parameters, or exception text is captured by the explicit instrumentation. Avoid enabling automatic GenAI/HTTP payload capture. Cloud Run infrastructure request logs have their own fields; configure log access and exclusions separately. Existing audit/telemetry data remain tenant scoped. The diagnostics UI is owner scoped and displays recent samples, not fleet-wide SLOs. Idempotent commit calls can repeat, so approval call counts are not a unique transaction denominator.

## Provision
1. Review the project's billing, retention and IAM. Enable logging.googleapis.com, monitoring.googleapis.com, cloudtrace.googleapis.com. Grant runtime service identity roles/cloudtrace.agent only if trace export is enabled. Operators need separately scoped Monitoring/Logging configuration access.
2. Deploy the backend with HISAAB_OBSERVABILITY_TRACE=1 and HISAAB_TRACE_SAMPLE_RATE=0.05 (for isolated QA, temporarily 1). Do not expose logs or trace console access to shop users.
3. Generate configuration without calling any API:
   `python -m scripts.render_observability_config --service YOUR_CLOUD_RUN_SERVICE --project YOUR_PROJECT --output /tmp/hisaab-monitoring`
   Add --notification-channel projects/PROJECT/notificationChannels/NUMERIC_ID after verifying the recipient. Policies are disabled unless a channel is supplied.
4. Review generated metric JSON; create each metric using `gcloud logging metrics create METRIC_NAME --config-from-file=PATH --project=PROJECT`. Use describe/update rather than create on subsequent deployments. Create dashboard using `gcloud monitoring dashboards create --config-from-file=dashboard.json --project=PROJECT`. Create reviewed alerts using Monitoring alert-policy CLI/API. Resource creation is intentionally not automatic. Charts show per-revision series and P50/P95/P99 per series; don't average percentiles.
5. Verify real request logs, trace correlation and actual delivered test alert. Validate that failure handling never causes a duplicate financial commit. Review initial pilot thresholds after traffic measurement. Cloud Error Reporting can consume compatible stack traces, but we deliberately suppress exception details in the custom telemetry; do not claim full grouping or crash reporting.

## SLO and cost
Proposed pilot objective: 99.5% API availability for eligible requests, excluding intended validation/auth rejections; define window and denominator after real traffic exists. Start with Cloud Run request count/latency and log-based 5xx metrics. No SLO is provisioned yet. Measure voice end-to-first-audio separately from end-to-draft, and distinguish server timing from client/device timing. Model usage fields are provider-reported, not billing totals. Configure Cloud Billing export to BigQuery and reconcile actual SKU costs for the pilot window with unique committed transaction IDs before computing unit economics. Don't divide by draft or retry counts. No live metrics or costs are fabricated.

## Remaining
Actual IAM/Cloud Trace delivery, dashboard and alert creation, notification delivery, load and sampling verification, uptime checks, SLO and burn-rate policy, client/browser error and performance tracking, Crashlytics and Firebase Performance with registered app IDs and signed builds, privacy review, billed cost reconciliation and real multilingual audio benchmarks. No cloud provisioning was performed by this PR.

## Voice latency breakdown

The provider log for each completed voice turn includes a socket `request_id` and a socket-local `turn_index`. The tenant diagnostics view summarizes recent completed server samples. Cancelled turns log separately, including client disconnects after work starts.

| Server stage | Field |
|---|---|
| Gateway receives end-of-audio to first tool request from Gemini | `server_end_to_first_tool_ms` |
| Load the authenticated user's context | `server_context_load_ms` |
| Execute and await the scoped business tools, including storage | `server_tool_work_ms` |
| End-of-audio to first audio received from Gemini | `server_end_to_first_audio_ms` |
| End-of-audio to sending the read-only preview | `server_end_to_preview_ms` |
| Sale ready to provider turn completion, including Gemini's follow-up | `server_draft_ready_to_turn_complete_ms` |
| Provider turn completion to releasing approval | `server_turn_complete_to_draft_ms` |
| End-of-audio to releasing approval | `server_end_to_draft_ms` |

Stages missing an endpoint are omitted from distributions. For example, Gemini can request a tool before the gateway receives the Stop marker. Do not sum stage percentiles. The individual intervals may overlap. The first audio packet may contain introductory speech.

Client events `voice_preview_rendered` and `voice_draft_rendered` use the same request and turn correlation. `client_duration_ms` measures from Stop to the render callback on the client. The event's server `elapsed_ms` includes delivery, rendering and the acknowledgement round trip. These samples are client-reported and can be absent when the screen is hidden or the connection closes. Logs contain timings and counts only. Catalogue index lookup attempts and cache hits count store method calls and reuse within the authenticated turn. They do not represent billed Firestore reads.

### Staging comparison

In an authorized staging shop, compare `64c8cec3ccc71f0fbb24f8064228e78fc63c2d14` with the candidate using the same provider, region, device, network and test catalogue. Replay paired, consented stock lookups and sale instructions. Keep connected sessions separate from new connections. Record P50, P95, failures and the number of successful samples for each workload. On the baseline, measure Stop to a visible draft on the device and use the existing `server_end_to_draft_ms` aggregate. The candidate provides component timings and client rendering acknowledgements. Track when the first useful stock answer is heard separately from the first audio packet. On the same turn, compare cumulative client times to preview and to approval-ready.

Use the planned P95 targets of 3 seconds to a useful stock answer and 5 seconds to an approval-ready sale. Check interruption, corrected items or quantities, credit or stock rejection, and final quantities spoken just before Stop. Verify that price, stock or credit changes invalidate stale approvals. Record the catalogue lookup and cache counts against the same repeated-name cases. Evaluate a cross-turn cache only if traces identify repeated reads as a bottleneck. Live timing requires an authorized Vertex project and was not measured in local regression tests.

### Voice reliability limits

The gateway bounds each response to 20 seconds after Stop, independently of the five-minute socket lifetime. Duplicate Stop controls cannot reset the deadline. Timeout and disconnect paths stop provider output, drain in-flight storage work and invalidate unpublished drafts. The UI can cancel a pending voice request by closing the socket; a new request reconnects. Timeout events use a distinct `timeout` status; review them separately from completed latency distributions. This is a recovery ceiling, not the merchant-facing 3/5-second performance target. Exact-name caches remain turn-scoped; repeated stock/balance lookups fetch current records, and sale preparation/approval continue to revalidate authoritative data.
