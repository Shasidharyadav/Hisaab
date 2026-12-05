# 90-second demo storyboard

Use an isolated synthetic QA shop. Before recording, create Rice at ₹60/kg (5 kg in stock, low-stock threshold 1 kg) and customer QA Buyer with ₹0 outstanding and a ₹1,000 credit limit. Start with zero recorded sales. These are planned demo fixtures, not pre-seeded production data. Confirm the configured voice provider works before filming; if it does not, show the typed/manual fallback honestly and label it. Do not show credentials, tokens, private identifiers or real customer records.

| Time | Screen and action | Narration |
|---|---|---|
| 0:00–0:10 | Home: show stock, sales and customer credit | A kirana owner should not have to switch between billing, stock and credit ledgers while serving a customer. |
| 0:10–0:23 | Voice screen; say “QA Buyer, two kilos of Rice, one hundred rupees cash, the rest on credit.” | Hisaab turns speech into a business instruction. Gemini Live calls the shared business functions directly, without nested ADK agents. |
| 0:23–0:43 | Show transcript and reviewable draft; verify Rice 2 kg, total ₹120, cash ₹100, credit ₹20, new balance ₹20 | The backend resolves the actual catalogue and calculates the bill from its records. The assistant proposes; it cannot record the sale. |
| 0:43–0:57 | Explicitly approve once; show the receipt and transaction reference | I check the quantities and payment split, then authorize this exact draft. |
| 0:57–1:10 | Show one sale, Rice stock 3 kg, customer balance ₹20; show receipt again if needed | A single governed transaction records the sale and updates inventory and credit together. Tests verify that retrying the same authorized draft returns the existing receipt. |
| 1:10–1:22 | Type “Summarize my recorded sales and cash collections.” Show recorded sales ₹120 and cash ₹100 | This supported report shortcut runs without a model. Other typed language requests use one bounded ADK agent by default. |
| 1:22–1:30 | End card: Hisaab — Speak. Reason. Execute. | Voice and typed assistance, authoritative business records, and human-controlled execution. |

Record real outcomes only. Do not imply the timeline is a measured response-time benchmark or demonstrate retrying by creating a new sale. If a live step fails, label it or re-record after fixing it; do not fabricate a result. Verify the hosted recording in a signed-out browser. Demo video URL and official cover/team-name confirmation remain pending.
