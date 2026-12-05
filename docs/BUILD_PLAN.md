# Implementation status and remaining roadmap

Status is based on develop commit 86bf5e8b5228f1183c6368945c049d188f3fe36f and successful [PR #3 CI](https://github.com/Shasidharyadav/Hisaab/actions/runs/47311313840). Implementation does not imply deployment or live verification.

| Component | Current status | Next gate |
|---|---|---|
| Mobile PWA, manual business UI | Implemented; mobile browser CI passed | Real Android/iOS install, mic and UX test |
| Local SQLite | Implemented, automatic schema, empty DB; unit/browser tested | No setup needed for local demo |
| Firestore | Implemented, emulator-tested atomicity and isolation | Provision real database, IAM, TTL, backup and live acceptance |
| Firebase auth + shop membership | Implemented; boundary tests use test provider | Enable Firebase, create users, provision membership, test real sessions |
| Gemini Live | SDK bridge delegates business requests to ADK coordinator | Confirm model entitlement/region and real end-to-end calls |
| Google ADK | Coordinator + nine AgentTool specialists, 23 shared tools | Test real model/tool calls and context behavior |
| Agent Runtime / Gemini Enterprise | Optional isolated managed planner adapter and deployment script added; not deployed/registered | Provision, verify managed planning and register with Enterprise |
| Approval, idempotency, reorder drafts | Implemented; local/emulator tested | Concurrency/load, user review and retry acceptance |
| Offline queue | Implemented local capture/replay, shell cache | Physical device network interruption and retention tests |
| Cloud Run | Docker container and config implemented; CI build passed | Deploy service with authorized identity and HTTPS |
| Observability | Recent measured telemetry and request IDs implemented | Live metrics, centralized monitoring, latency/cost analysis |
| Production operations | Release checklist documented | Login throttling, backups, alerts, role separation, load/security audit, dependency lock |
| Returns/reversals, reminders, external UPI/WhatsApp, automated procurement | Not implemented | Separate product decisions and reviewed integrations |

## P0 — unblock the real hackathon demo

1. Confirm authorized project, remaining credits, access and enabled APIs. Configure ADC/service identity and actual model IDs. Never ask teammates to paste secret keys into Git or chat.
2. Provision Firebase and Firestore. Provision a real test shop and user. Deploy Cloud Run after applying deployment safeguards.
3. Test multilingual native voice and ADK commands against real catalogue. Confirm no simulated responses or direct model commits. Capture real latency and failure evidence.
4. Implement/test managed ADK Agent Runtime and Gemini Enterprise registration if required by the event. The existing local ADK runner is not the managed deployment.
5. Run real-device demo, offline queue/reconnect, credit denial, explicit review, atomic commit and replay checks. Record actual cost and noise/code-switch results.

## P1 — production readiness

Complete the operational/security gates in DEPLOYMENT.md, including monitoring, edge login limits, quotas, backups, restore, data retention, authorization, dependency review and load testing. Improve bounded reads, session reconnection, telemetry and robust offline retry behavior.

## P2 — expansion

Additional typed tools, safer reversals, configurable domain adapters, richer conversational memory and external integrations only with explicit permission and approval. No payment/order/message execution is currently shipped. Keep the approved small-business use case central.

Agent Core V2 adds movement approval drafts, bounded persistent entity context, invoice image review, workflow traces, a read-only briefing and optional daily job. See AGENT_CORE_V2.md for implemented scope and live verification requirements.
