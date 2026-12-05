# V3 interactive workflows

Hisaab turns a merchant's spoken or typed instruction into scoped business facts or one reviewable draft. The authenticated ledger API remains the only path that records a sale, repayment, or stock receipt.

## Execution paths

```mermaid
flowchart LR
    Web[Web and Flutter] --> Gateway[FastAPI session and role checks]
    Gateway -->|Fixed read-only shortcut| Report[Deterministic report]
    Gateway -->|Other typed requests| ADK[ADK and Gemini Flash]
    Gateway <-->|Audio and transcripts| Live[Gemini Live]
    Report --> Engine[Shared business functions]
    ADK --> Engine
    Live --> Engine
    Engine --> Data[Shop-scoped SQLite or Firestore]
    Engine --> Draft[Pending draft]
    Draft --> Web
    Web -->|Explicit approval and token| Commit[Authorized transaction API]
    Commit -->|Revalidate versions and business rules| Data
```

| Decision | Reason | Trade-off |
|---|---|---|
| One ADK reasoning layer for typed language | The application previously offered nine LLM specialists through a coordinator. Business domains still exist as ordinary tool groups. | A complex instruction may need additional turns inside the same model loop. The cap is four model invocations and eight tool invocations. |
| Gemini Live calls the same business functions directly | The previous Live adapter invoked the entire typed ADK path and waited inside the provider message reader. | Tool chaining and clarification quality need real-provider evaluation. The bridge allows eight tools per turn and 32 executions per session, rejects overlapping batches, and suppresses repeated tool IDs. |
| Exact read-only shortcut phrases | Six shipped English shortcut phrases map to deterministic business reports, with zero provider calls. | General language understanding, multilingual instructions and ambiguous requests still go through Gemini. |
| High-level business operations | A sale tool resolves names, normalizes units and prepares the authoritative draft in one invocation. Repayment and stock receipt have the same shape. | Each assisted sale accepts up to 20 lines. Manual sales retain the existing 100-line limit. The agent asks which independent transaction to review when a request includes several. |
| Store-scoped query primitives | Firestore uses its existing exact-name index, reads IDs directly, and batches authoritative sale records inside the transaction. SQLite keeps Unicode case-folded matching over one catalogue. | Substring matching still needs a bounded Firestore catalogue scan. Recent history is limited to the last 100 shop sales. |
| Bounded client refresh | Assistant results update the workflow view. Only mutations refresh the ledger on the hot path. | The full Activity refresh remains available for recent telemetry and other session state. |

The previous design can be reproduced at `6dcd514aab5ce671bae252ed832bf1a95a32cf84`. The optional managed planner configured by `HISAAB_RUNTIME_RESOURCE` continues to execute its validated dependency plan in the gateway for typed requests. It does not sit behind Live. Staging should establish the default ADK path first and evaluate managed mode separately.

## Financial and provider boundaries

- The gateway derives the shop, actor, and role from the verified session. Operator tools retain sale preparation and reads. Preparation and approval for stock receipts and repayments require owner permissions.
- Tools reject unresolved or ambiguous names and fractional base units. Validated decimal inputs become integer paise, grams, millilitres, or pieces. Store policy resolves prices, groups duplicate line items, computes totals, checks stock and credit, and revalidates record versions during approval.
- The model receives draft previews without confirmation tokens. A successful Live turn releases a draft to the active client. Interrupted or disconnected work drains any in-flight storage operation and attempts to cancel its unpublished draft. A draft whose cleanup fails still requires a token and expires after ten minutes.
- Document matching uses deterministic catalogue lookups against read-only extraction results. It does not initiate restocking or an additional embedding call. Provider errors leave manual entry available.
- Workflow/context and telemetry recording use separate best-effort writes. They carry bounded metadata. The UI presents a confirmed receipt even if its subsequent ledger refresh fails.

## Rollout and rollback

Use the PR head for staging. Exercise the [remaining acceptance checks](V3_REMAINING_WORK.md) and collect a paired benchmark against the baseline. No new Firestore composite index, schema migration, service or database is required. Existing indexed names and persisted draft versions are reused. Roll back to the previously reviewed image or revert the application commits, and let in-flight sessions reconnect. Compare ledger state before replaying any ambiguous client operation. Use the existing transaction reference to locate an approved sale.

## References

- [Google ADK function tools](https://google.github.io/adk-docs/tools-custom/function-tools/)
- [Gemini Live function calling and cancellation](https://ai.google.dev/gemini-api/docs/live-tools)
- [Firestore batch document reads](https://cloud.google.com/firestore/docs/reference/rest/v1/projects.databases.documents/batchGet)
