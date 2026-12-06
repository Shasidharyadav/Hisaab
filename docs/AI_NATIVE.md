# AI-native product design

## Problem and first customer

A small-business counter is a conversational environment, not a form-filling environment. Switching among billing, stock and credit records increases friction. Hisaab's initial user is a shopkeeper who wants to speak naturally in Telugu, Hindi, English or a mixture. The core product is a governed voice-to-business-workflow experience, not merely transcription attached to a billing screen.

The approved use case remains small-business operations. Reusable policy and storage boundaries provide a foundation for other domains; a generic cross-industry tool registry or multi-agent platform is a future extension, not a current capability.

## Why this is AI-native

The user supplies an outcome rather than choosing a sequence of fields. The model interprets the instruction, resolves entities through real business tools, asks for clarification when needed and proposes structured actions. A separate policy engine checks stock, money and credit, and the user approves the resulting draft. Manual forms remain an accessible fallback and use the same financial engine.

| Layer | Model responsibility | Deterministic responsibility |
|---|---|---|
| Understanding | Interpret speech/text and mixed-language instructions | Enforce allowed message sizes and input formats |
| Grounding | Request actual product/customer records | Return only records in authenticated shop |
| Planning | Choose and sequence available tools | Validate IDs, units, cash and credit |
| Review | Explain result and clarification needs | Calculate authoritative totals and issue approval token |
| Execution | No commit capability | Revalidate and atomically commit after explicit UI approval |
| Follow-up | Explain stock alerts | Persist reorder-review drafts; never order automatically |

Gemini Live handles audio and calls scoped business functions directly. Typed commands use one bounded ADK reasoning layer or an exact read-only shortcut. Both execution paths share the business policy and persisted entity references. Tool results reach the model through `hisaab_agent/model_view.py`: money as rupee text (₹40.00) and stock as labelled quantities, never raw paise; the draft sent to the review card stays in paise. Remembered references carry the customer and product names, are revalidated by ID on each request, and survive a discarded draft. "Undo Ravi's last sale" only finds the sale (`find_last_sale`); the app opens the Undo dialog and the owner confirms. The optional managed planner remains a separate text configuration. See [V3 architecture](V3_ARCHITECTURE.md).

## Current tool catalogue

See [Agent Core V2](AGENT_CORE_V2.md) for all 23 tools, the coordinator, movement draft approval, document review and persistent context. Model tools prepare but never commit. Returns, expense tracking, reminders and external payment or supplier integrations remain out of scope.

## Representative demo (illustrative instructions, not preloaded data)

Create your own product and customer records. For a controlled evaluation shop, manually add a product priced at ₹60/kg, and a customer with an approved credit limit. Try a spoken instruction such as “Two kilos of rice for this customer, ₹100 cash and the rest on credit.” Use the customer's actual name. Expected bill is ₹120, cash ₹100 and credit ₹20, if stock and credit permit. If the credit limit is insufficient, the UI must block confirmation. Correct the instruction or prepare a revised draft; commit only after review. A low-stock event creates a reorder suggestion, not an actual supplier order.

This scenario is a reproducible test input; no values are hardcoded or pre-seeded in the running application. Language accuracy is a target requiring recorded tests.

## Expansion principles

1. Add typed tools only when their actions and authorization are defined.
2. Ground every consequential operation in current tenant data.
3. Keep model reasoning separate from financial authority.
4. Require approval for consequential writes, use idempotent execution and retain an audit record.
5. Measure actual task success, latency, failures and cost; do not substitute a model response for evidence.
