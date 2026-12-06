# Hisaab Agent Core V2

This document describes the historical V2 baseline at `6dcd514`. See [V3 architecture](V3_ARCHITECTURE.md) for the interactive execution path and limits.

## Architecture
Gemini Live is a native audio interface whose business function `run_business_workflow` calls the same coordinator used by text. The default coordinator is a genuine Google ADK Agent with nine AgentTool specialists: Sales, Inventory, Credit, Finance, Procurement, Customer, Document, Insights and Proactive. The coordinator chooses direct tools for simple requests and delegates complex tasks selectively. A shared request-scoped registry owns 23 business tools, one pending draft, a 24-tool budget, a shared 12-model-call budget and a trace. This is not nine independent calls for every instruction.

```mermaid
flowchart TD
 U[Voice / text] --> L[Gemini Live or typed command]
 L --> O[ADK coordinator]
 O --> S[Nine AgentTool specialists]
 O --> T[Shared 23-tool registry]
 S --> T
 T --> R[Deterministic read or reviewable draft]
 R --> H[Owner approval]
 H --> E[Atomic SQLite or Firestore transaction]
 T --> W[Workflow trace and scoped context]
```

## Tool catalogue
| Domain | Tools |
|---|---|
| Sales | prepare_sale, get_recent_sales |
| Inventory | search_products, get_product, check_stock, prepare_restock, get_low_stock |
| Credit | check_credit, prepare_repayment, get_credit_exposure |
| Finance | get_summary, get_cash_position, get_recent_movements |
| Procurement | get_reorder_suggestions, get_reorder_history |
| Customer | search_customers, get_customer, get_customer_history, get_usual_items, get_context |
| Document | review_invoice_lines |
| Insights | get_top_products |
| Proactive | get_business_alerts |

Owner-only record creation: add_customer_by_name and add_product_by_name (interactive typed and voice tools) create a customer or product immediately. A new product always starts with zero stock; a stated opening stock becomes a stock-receipt draft (the same path as prepare_restock_by_name, returned as `restock_draft` and surfaced as the request's single draft) that the owner approves in the app. The price is required, so the model asks when the owner did not state it. They move no money or stock value through a sale, are unavailable in read-only workflows and to non-owner roles, and report duplicates as errors. The model may create a customer it was clearly asked to bill, but must ask before creating a product during a sale. Undoing a sale is a UI-only owner action, never a model tool.

These tools read actual scoped records. No model tool commits financial data. Reorder suggestions do not contact suppliers. Revenue is not profit, cash inflow is not bank balance, and customer history is bounded to recent sales. The document image endpoint uses the Gemini multimodal SDK with a structured schema, then the same catalogue matching tool; extraction is review-only and never automatically updates stock.

## Memory and approval
Store only bounded last validated entity references (customer/product IDs) per actor/shop for seven days, with an owner clear action. No raw transcripts or approval tokens are stored in agent context or workflow traces. ADK Runner sessions themselves are per invocation; this is not full conversational recall. New sale, restock and repayment proposals use server approval tokens, ten-minute validity, current-state revalidation, atomic mutations and idempotent IDs. A newer proposal within one workflow invalidates the older one. Separate financial actions require separate approvals.

The workflow record tracks tool name, domain, status, elapsed time, model-call agent names/count and draft reference. These are actual executed tool observations, not fabricated reasoning or private chain of thought.

## Managed Agent Runtime
Default mode uses the nine-specialist coordinator on the app server. Optional HISAAB_RUNTIME_RESOURCE activates a different, deployable ADK planning route: an isolated managed planner receives the request and allowed-tool contract, returns a JSON dependency plan, and the authenticated gateway validates and executes it locally. The managed planner has no database handle, no commit tool and no approval token. The graph rejects cycles, unknown tools, undeclared references, ambiguity, multiple proposals and any proposal that is not last. Bounded plans have at most eight steps. Optional managed mode returns structured observations, not a fabricated answer. It is not yet a deployed copy of the nine-specialist ADK graph.

Install requirements-runtime.txt or build Docker with INSTALL_MANAGED_RUNTIME=1. With authorized ADC, a staging bucket and confirmed model access, review the official [Agent Runtime ADK quickstart](https://docs.cloud.google.com/gemini-enterprise-agent-platform/build/runtime/quickstart-adk), then run:
```sh
python scripts/deploy_agent_runtime.py --staging-bucket gs://YOUR_BUCKET --deploy
```
Set HISAAB_RUNTIME_RESOURCE to the returned full reasoningEngines resource and optionally HISAAB_RUNTIME_PROJECT. Keep IAM least-privilege. Deployment creates billable resources; this repo/CI does not deploy them. Verify live managed event format, integration and Enterprise registration before claiming managed operation. The user request is sent to the configured managed service; review managed session retention/privacy.

## Proactive intelligence
GET /api/agent/alerts computes current low stock and near-limit credit from actual records. POST /api/agent/briefing uses the read-only coordinator to produce a reviewable owner briefing. Latest briefing persists. For daily generation, deploy a Cloud Run Job running `python -m scripts.run_proactive --shop-id SHOP_UUID` using the dedicated trusted identity and schedule it with Cloud Scheduler. The job checks the shop exists, claims one UTC day atomically and consumes a shop AI quota. Failed claims require operator investigation; it does not retry automatically that day. No supplier orders, messages or money movements are triggered. Scheduler and job have not been provisioned.

## Mobile
Voice screen reviews sales/stock/repayment drafts and invoice images. Activity displays real domain/tool traces, current business risk, generated briefings and a clear-memory action. No fake trace events are seeded.

## Verification gates
Local tests exercise deterministic tools, graph validation, invalid actions, approval, replay, history, context, limits and file boundaries. Firestore emulator tests check isolation, approval, daily claim and persistence. CI constructs the actual ADK SDK graph and generates declarations without calling a provider. Real model behavior, Live-to-ADK latency, language/noise results, managed runtime event format, document extraction accuracy and scheduled cloud operation still require project credentials and live tests. Invoice extraction is limited to JPEG/PNG/WebP up to 2 MiB, not PDF. No actual payments, reminders, returns, supplier ordering, expense/profit tracking or fully autonomous financial writes are shipped.
