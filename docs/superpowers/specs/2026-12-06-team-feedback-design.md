# Team testing feedback — design (2026-12-06)

Source: QA findings from Preetham's team (incl. Shashi's two bug reports). Approved by Preetham
on 2026-12-06 ("yes go with A, start all three agents").

## Intent
Make the shop owner trust the app: the assistant's numbers must match the screen, follow-up requests
must remember "the same customer / product", and the owner must be able to fix catalogue and customer
mistakes without help. Hackathon demo quality, but every change is tested.

## Root causes found in code (f5eacee)
- **₹40 shown as ₹4,000 (Shashi #1, team #7):** tools give Gemini raw paise (`balance: 4000`,
  `credit_limit: 800`, `total`, `price`, ...) with no unit; the model reads them as rupees. The review
  card formats paise correctly, so only chat is wrong.
- **Forgets the customer/product (Shashi #2):** memory between requests stores only IDs
  (`last_customer_id`, `last_product_ids`); the model's tools are by-name and none maps an ID back to a
  name.
- **Back button closes the tab (#6):** `navigate()` uses `history.replaceState`, so there is no entry
  to go back to.
- **Duplicate customers (#1):** exact duplicates are already refused (unique folded name); the real
  cases are near-duplicates (Ramesh / Rameshh). Nothing checks similarity.
- Product edit, threshold edit, customer edit/delete, admin password reset: not implemented.

## Approaches for pack sizes (toothpaste 15 g vs 100 g)
- **A — chosen:** each size is its own product with unit `packet` (or `box`/`pcs`) and an optional
  `pack_size` text ("100 g"). Searching "toothpaste" matches both and the existing ambiguity rule makes
  the assistant ask which size. Small change, no migration.
- B — rejected for today (roadmap): parent product with variants; needs a new data model, migration
  and a new sale flow.

## Decisions
1. **Units:** display units `kg, g, l, ml, pcs, packet, box` stored as `display_unit`, plus optional
   `pack_size` (≤20 chars). Stock stays integer g/ml/unit; weight priced per kg, volume per litre,
   counted goods per item (existing `basis` arithmetic unchanged). Old products default to
   kg / l / pcs. Shared helper `app/units.py` (done, tested).
2. **Product edit:** owner edits name, price, display unit (same base family only), pack size and
   low-stock threshold. Stock changes only through Receive stock.
3. **Low-stock alerts:** after a sale is recorded, a toast for each product that is at/below its
   threshold, a count badge on the Stock tab, and a low-stock card on Home. Uses the edited threshold.
4. **Customer edit/delete:** edit name, phone (optional) and credit limit. Delete only when balance is
   ₹0; past sales keep the name they were recorded with.
5. **Similar names:** form and assistant both check `app/names.py` (done, tested). The assistant never
   creates a customer whose name is similar to an existing one without asking "same person or new?";
   the form asks "Add anyway?".
6. **Money in chat:** every amount the model sees is a rupee string ("₹40.00"); raw paise never reach
   the model. Regression test compares chat-visible amounts with the review card for one draft.
7. **Memory by name:** remembered references carry names (customer name, product names + unit) and are
   revalidated by ID on load. Discarding a draft cancels its approval but keeps the references. Tested
   for follow-up after discard and after an explicit customer switch.
8. **Voice/text undo:** "undo Ravi's last sale" finds the sale and opens the existing Undo dialog; the
   owner still confirms. The AI never voids a sale itself.
9. **Unit questions:** when adding a product the assistant uses the new units; for packaged goods it
   asks "packet, box or kg?" if unclear. The new product appears with an Edit button to correct it.
10. **Admin password reset:** admin sets a new password per user; that user's sessions are revoked.
11. **Back button:** in-app back between tabs, closes an open sheet/dialog first; on Home, the first
    back shows "Press back again to exit".

## Non-goals
Variants model (B), self sign-up, React rewrite, deleting products.

## Left to the builders
Copy/wording, exact layout of edit sheets, toast styling — follow existing patterns in `static/`.
