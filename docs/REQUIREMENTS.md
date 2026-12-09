# Requirements Register
Source: docs/PROJECT-CONTEXT.md. Section numbers refer to it. Status: C = CONFIRMED, T = TECHNICAL RECOMMENDATION, U = UNDECIDED, X = OUT OF SCOPE.

## CONFIRMED
| ID | Requirement | Ref |
|----|-------------|-----|
| R01 | Products/toppings/prices are configurable records. Initial: Serabi (Rp7,000), Samier, Aqua, Tape; toppings Nangka/Nanas/Cendol/Roti tawar/Alpukat +1,000, Tape ketan +2,000. Tape sellable alone or as topping. | 8 |
| R02 | Each product has ownership OWN or THIRD_PARTY, set on the product. Cashier is never asked. | 9 |
| R03 | Mixed own/third-party items stay in ONE order. Own revenue excludes third-party amounts. Third-party amounts are obligations, not expenses. Obligation = third-party selling price, no commission. Status UNPAID/PAID, history kept. | 9.1, 9.2 |
| R04 | Cashier flow: create order, pick products, toppings for Serabi, optional discount/price correction, adjust quantities, multiple simultaneous active orders, optional customer name. | 10 |
| R05 | Queue numbers auto-generated, permanent, never reused or changed, not freed by cancel, displayed in queue order. | 11 |
| R06 | Cancel All, Partial Reduction, Reset (pre-payment only; keeps queue number, releases topping reservations, logged). Empty order cannot stay active. Cancelled orders stay in history. | 12 |
| R07 | Lifecycle ONGOING/READY/COMPLETED/CANCELLED, separate from payment status. READY when all Serabi portions produced; stays until manually handed over; delivery allowed while unpaid/partial. | 13 |
| R08 | Production allocated FIFO by order creation order; allocation recorded; no double counting; production page supports single, bulk, direct edit, shows remaining and completed. Toppings not counted as portions. | 14 |
| R09 | Stock tracking optional per product. Each stock addition/production input = new batch, never merged. Default FIFO consumption, manual batch choice allowed. Warung and online share stock. | 15, 15.1 |
| R10 | Batch capital: total + quantity → unit capital; capital may be UNKNOWN (never zero), editable later without new batch, with history. | 15.2 |
| R11 | Topping stock independent when enabled; reserved at order creation, adjusted/released on edit/cancel; actual consumption correctable; reservation and consumption never double-deducted. | 15.3 |
| R12 | Insufficient stock: warn, allow, permit negative stock, record movement. Never silently reject. | 15.4 |
| R13 | Online orders: separate workflow, one order per customer, no warung queue number, not in warung production queue, same catalog/prices/shared batches/FIFO, payments, cancel, refund. Delivery cost and courier fee are separate values. | 16 |
| R14 | Payments: single, split, partial, unpaid, later additions. Status UNPAID/PARTIAL/PAID derived. Each payment keeps amount, method, timestamp, order, device; never overwritten. Methods configurable. | 17 |
| R15 | Cash change calculation. | 17.1 |
| R16 | Discounts and manual price corrections supported; applied prices are snapshots. | 17.2 |
| R17 | Originals never deleted; refunds are separate linked transactions. | 17.3 |
| R18 | Expenses: operational (amount, category, datetime, note, method, optional photo); personal withdrawals (cash only effect, not profit); third-party payments (settle obligations, not expense). | 18 |
| R19 | Gross revenue (own, after discounts), gross profit (minus consumed capital), net profit (minus operational expenses). Cash flow separate. | 19 |
| R20 | Dashboard items as listed in section 20. | 20 |
| R21 | Reports daily/weekly/monthly/custom; filter by date and device; export Excel and PDF. | 21 |
| R22 | Order notes and multiple photos with timestamps, addable any time, never alter order values. | 22 |
| R23 | In-app reminders (uncollected, unpaid, partial), configurable thresholds, never auto-change orders. | 23 |
| R24 | Single owner account; no roles, employees, or shifts. | 24 |
| R25 | Devices: stable ID, editable name, active flag; transactions and stock history keep originating device. | 25 |
| R26 | Standalone and local-server modes; no internet required; no offline write queue or sync. | 26 |
| R27 | Backup: automatic, manual, local, Google Drive (retry), configurable retention, restore. Safe SQLite backup, never raw copy ignoring WAL. | 27 |
| R28 | Restore: validate, explicit confirm, protect existing DB, restore, verify. | 28 |
| R29 | Mobile-first, touch-friendly, custom numeric keypad for cashier numeric input (no Android keyboard), physical keyboard still works. Theme not approved. | 29 |
| R31 | Queue numbers may restart (owner confirmed). Uniqueness is per queue period; within a period a number is never reused or changed. The exact restart trigger is pending (see DECISIONS Q-RESTART). | 11, owner answer |
| R32 | One Serabi line may carry multiple toppings (owner confirmed). | 10, owner answer |
| R33 | Neighbour (THIRD_PARTY) Serabi portions go through the same production queue and must be produced before the order is READY. Reason from owner: if they are not ready, own Serabi would be used. | owner answer |
| R34 | When a line is reduced or an order cancelled after portions were produced, the produced portions are released: they can serve other orders (FIFO) or remain in stock. | owner answer |
| R35 | Orders with nothing to produce skip READY: they are reduced from stock and/or completed directly. | owner answer |
| R36 | Discounts are separate records created before payment. At payment the owner chooses whether to apply an existing discount. A discount is included in the OWN calculations only and never changes the neighbour's amounts. The final amount is calculated after that choice. | owner decision |
| R37 | The owner receives the money. A payment made directly to the neighbour is not part of the owner's sales, cash or obligation; only the owner's money is in the owner's calculations. | owner decision |
| R38 | A refund reverses the corresponding amount of the original transaction (money received then refunded is deducted from recorded income). It is a separate record linked to the original; originals are never deleted or rewritten. | owner decision |
| R39 | Online customer fields are configurable, not a fixed set. | owner decision |
| R40 | Backup retention: no owner requirement, a safe default policy applies (see DECISIONS). | owner decision |
| R30 | Financial records immutable; corrections via reversal/adjustment records. Technical logs may have retention; audit history stays. | 30 |

## TECHNICAL RECOMMENDATIONS (no business effect)
UUID keys · integer Rupiah · foreign keys on · WAL · DB transactions · idempotency keys on order/payment creation · backend validation · created/updated timestamps · explicit DB constraints. (Section 31; further choices in DECISIONS.md.)

## FORMERLY UNDECIDED: status after the owner's decisions
| ID | Topic | Status |
|----|-------|--------|
| U1 | Discount allocation | DECIDED (R36): own side only. |
| U2 | Partial payment allocation | RESOLVED by R36/R37 plus safe default: own income and the neighbour obligation are recognised at sale, so no payment split is needed; cash is tracked separately. |
| U3 | Refund on mixed orders | DECIDED (R38); line-based ownership, see DECISIONS. |
| U4 | Stock return on refund | SAFE DEFAULT: refunds never change stock automatically; stock is corrected by an explicit adjustment. |
| U5 | Online customer fields | DECIDED (R39): configurable. |
| U6 | Change not taken | SAFE DEFAULT: change is a calculation only. A payment records the amount applied to the order; no change/retained-change accounting event exists. |
| U7 | Payment methods | SAFE DEFAULT: Cash, QRIS, Bank transfer, Other, fully configurable. |
| U8 | Production vs stock | SAFE DEFAULT: production only earmarks; stock is deducted once at handover. |
| U9 | Technical log retention | SAFE DEFAULT: audit/financial tables are never pruned; technical logs (none exist yet) will keep 90 days. |
| U10 | Backup schedule, retention, encryption | SAFE DEFAULT: nightly 23:00, 14 daily / 8 weekly / 12 monthly, keep at least 3; local backups not encrypted, Google Drive off. |

## OUT OF SCOPE
Full ERP, complex accounting, employees, RBAC, shifts, recipes/ingredients, commission consignment, separate third-party cashier flow or orders, offline sync, microservices, unrequested integrations/automation.
