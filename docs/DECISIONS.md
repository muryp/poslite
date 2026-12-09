# Decisions
Priority: owner decisions (section B) > safe defaults (C) > flagged assumptions (D) > technical decisions (A). Anything in C or D can be changed by the owner at any time without redesign.

## A. Technical decisions (no business effect)
- Single Go binary serving an embedded Svelte+Vite SPA; `modernc.org/sqlite` (pure Go); numbered `.sql` migrations; `net/http` JSON API; UUID v4 ids; integer Rupiah; WAL + foreign keys + busy timeout.
- Idempotency keys on order, payment, refund, expense, settlement and discount-application creation.
- Financial and history tables are append-only (DB triggers). Corrections are REVERSAL records that mirror the original (expenses, discount applications, settlements) or linked refunds. Totals, balances, reservations, reminders, obligations and cash flow are SQL views derived from those records, so they cannot drift.
- Business time zone and day boundary are settings (`business.timezone`, default Asia/Jakarta; tzdata is embedded).
- Photos are files on disk with metadata rows; included in backups.
- Version checks needing network (Go, TypeScript 7+, Biome) are still pending.

## B. Owner decisions
1. Discounts: separate records, created before payment; chosen at payment; own calculations only; never change the neighbour's amount.
2. Money ownership: the owner receives the money; a payment made directly to the neighbour is excluded from the owner's sales and finances.
3. Refunds: reverse the corresponding amount of the original transaction as a separate linked record; originals untouched; refunded income is deducted.
4. Backup retention: safe default.
5. Online customer fields: configurable.
6. Earlier answers: queue number may restart; one Serabi may carry several toppings; neighbour Serabi must be produced before READY; reducing or cancelling after production releases the portions (to other orders FIFO, otherwise stock); orders with nothing to produce skip READY.
7. General: use safe defaults, do not ask about obvious things, do not invent requirements.

## C. Safe defaults chosen (change any of them in settings or tell me)
| Topic | Default | Where |
|-------|---------|-------|
| Queue numbering | New queue period every local calendar day, numbers restart at 1, never reused inside a period; `MANUAL` mode lets the owner start a new period | `queue.period_mode` |
| Reminders | uncollected after 60 min, unpaid after 120, partly paid after 120 (from last payment); view only, never changes an order | `reminder.*` |
| Backup | automatic nightly 23:00; keep newest 3 + newest of each of last 14 days, 8 ISO weeks, 12 months; local, unencrypted; Google Drive off; a safety snapshot is always taken before restore; old backups are never deleted if the newest fails verification | `backup.*` |
| Backup encryption | none by default (single-owner device). Recommended before enabling Google Drive: add a passphrase option (not built) | U10 |
| Technical logs | audit and financial records never pruned; technical logs keep 90 days when they exist | U9 |
| Payment methods | Cash, QRIS, Bank transfer, Other (configurable) | U7 |
| Change not taken | calculation only, no accounting event | U6 |
| Stock vs production | finishing production only earmarks portions; stock deducted ONCE when the order is handed over (COMPLETED); DB guard blocks deducting a line twice | U8 |
| Stock shortfall | stock is deducted oldest batch first; demand beyond all batches is recorded as negative stock on the newest batch, never rejected | queries/stock_consume_fifo.sql |
| Refund and stock | refunds do not change stock automatically; use an explicit stock adjustment | U4 |
| Reminder/backup values | validated by DB triggers (positive whole numbers, HH:MM, flags 0/1) | migration 0010 |
| Seed catalog | Serabi, Samier, Aqua, Tape all OWN; only Serabi has price (Rp7,000) and toppings; others NULL price = not set, never 0; neighbour Serabi is NOT seeded (create it with ownership THIRD_PARTY and "needs production" on) | migration 0001/0004 |

## D. Assumptions I made while applying your decisions (please read; each is easy to change)
1. **Toppings always belong to the owner**, even on a neighbour Serabi, because the obligation equals the neighbour PRODUCT's selling price and toppings have their own price and own stock. Example: 2 neighbour Serabi with Nangka = Rp16,000 from the customer, Rp14,000 owed to the neighbour, Rp2,000 owner income.
2. **Income and obligation are recognised at sale, not when the customer pays.** So an unpaid order for neighbour items still shows an obligation. Cancelled orders have zero income and zero obligation. This is why no allocation of partial payments is needed.
3. **Direct payment to the neighbour** counts toward what the customer has paid, is excluded from owner cash, and removes the same amount from the obligation. It cannot exceed the neighbour items of the order.
4. **Discount** is a fixed Rupiah amount (UI may compute it from a percentage). It cannot exceed the owner's own amount on the order, and own items cannot be reduced below an applied discount until the discount is reversed. A discount applies once; a wrong application is reversed, not edited.
5. **Refund model:** a refund is linked to the original payment and made of items. An item tied to an order line follows that line's ownership (own = deducted from own income; neighbour = deducted from the obligation). An item with no line is always the owner's. Refunds cannot exceed the line or the payment. A refund lowers the order total and the amount paid together, so the balance does not change. Cancelled-order refunds affect cash only. Refunding a payment made directly to the neighbour is not owner cash.
6. **Price correction on a neighbour line** (line adjustment) changes that line's selling price and therefore the obligation, consistent with "obligation = selling price".
7. **Neighbour settlement** is all-or-nothing per order (no partial settlement, as the context requires), can cover many orders in one closing-time payment, is a cash-out that is never an operational expense, and is corrected by a reversal.
8. **A sale with no stock batch at all** inserts nothing; the service must warn the cashier to record stock first. A cheap fix (an automatic "unrecorded stock" batch) needs a schema change and is not done.
9. **Overpayment** is not blocked; the balance shows negative. A mistaken payment still has no correction record (a refund requires items; a pure money-back correction was not specified).

## E. Not decided and not needed yet
Exact rounding of consumed capital to whole Rupiah (under Rp1 per unit); whether reminders can be dismissed; which TypeScript/Biome versions to pin.

## F. Open items that depend on tooling, not on you
Go and npm are unavailable in the authoring sandbox, so no Go code is compiled and the frontend is not started (see IMPLEMENTATION-PLAN).
