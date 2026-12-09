# Implementation Plan
Each milestone is done only when: confirmed behavior matches, backend validation exists, DB state verified by tests (not UI), errors handled, tests pass, no regressions, docs updated.

## M0 — Project scaffold (not blocked)
Go module, Svelte+Vite+TS+Tailwind app, Biome config, embed build, migration runner, health endpoint, test harness with temp SQLite DB. Pin versions after verifying them with network access.
Accept: `go test ./...` and frontend build/lint pass; single binary serves the SPA and `/api/health`.

## M1 — Foundation data (not blocked)
Devices, settings, products (ownership, tracks_stock), toppings, payment methods (configurable), seed catalog from section 8.
Accept: catalog is editable via API with no hardcoded products; prices changeable; ownership stored on product; seed matches the owner's list.

## M2 — Technical design sign-off (not blocked)
Finalize status transitions, transaction boundaries, API contracts for M3–M5 and M8. Mark U1–U8 gaps explicitly.
Accept: docs updated; unresolved items listed per table in DATABASE-DESIGN.md.

## M3 — Orders and queue (needs Q-QUEUE, Q-TOPPING answers)
Create/edit orders, price/discount snapshots, multiple active orders, queue numbers, cancel all, partial reduction, reset, history events, idempotent creation. Ownership snapshot per item; discount on mixed orders not allocated (U1): store the discount, do not compute ownership effect.
Accept: queue number never reused across cancel and concurrent creation from two devices; reset keeps number; empty order rejected; product price change does not alter existing orders.

## M4 — Payments (not blocked for single-order total; U2 only affects ownership split)
Single/split/partial/unpaid/additional payments, derived status, append-only, idempotency, cash change calculator.
Accept: duplicate payment request creates one row; status derives correctly; delivery allowed when unpaid.

## M5 — Production queue (queue side not blocked; stock link blocked by U8)
Per-order Serabi portion tracking, FIFO allocation with recorded allocations, single/bulk/direct edit, READY transition, manual handover.
Accept: the 5/3/4 with 6 produced example yields 5/1/0 and remaining 0/2/4; direct edit never double counts; toppings excluded from portions.

## M6 — Stock and batches (ledger not blocked; production-to-batch link needs U8)
Batches never merged, FIFO default plus manual selection, unknown capital with history, topping stock and reservations, negative stock with warning and recorded movement, shared warung/online stock.
Accept: reservation then consumption deducts once; reset/cancel release reservations; capital fill-in later does not create a batch.

## M7 — Third-party obligations (needs U1, U2)
Obligations, UNPAID/PAID, settlement records, excluded from own revenue and from expenses.
Accept: mixed-order example (5 own + 3 third-party, Rp56,000) gives own revenue 35,000, obligation 21,000.

## M8 — Expenses and withdrawals (not blocked)
Operational expenses, personal withdrawals, third-party payment entry point, optional photo.
Accept: withdrawals and settlements do not reduce net profit; cash flow reflects them.

## M9 — Dashboard and reports (profit depends on U8)
Dashboard and reports per section 20–21, filters by date and device, Excel and PDF export. Gross profit marked incomplete where capital is unknown.
Accept: figures match direct DB queries in tests.

## M10 — Online orders (needs U5 for required fields)
Separate workflow, shared stock/prices, payments, cancel, refund-capable structure (refund logic waits U3/U4), delivery cost and courier fee separate.

## M11 — Reminders, notes, photos (not blocked)
In-app reminders with configurable thresholds; notes/photos any time without changing values.

## M12 — Backup and restore (schedules/retention/encryption need U10; mechanism not blocked)
Manual and local backup, safe SQLite snapshot, integrity check, restore with confirmation and safety copy, Google Drive upload with retry (configurable).
Accept: restore of a backup taken during writes yields a consistent DB.

## M13 — Validation and hardening
Full list from context Part XVI Phase 8, including concurrent multi-device writes and mixed-ownership invariants.

## Frontend
Cashier UI is built alongside M3–M5 (custom numeric keypad, large touch targets); theme not approved, so use a neutral placeholder palette.

---
## STATUS (updated after the owner's financial decisions)
Verification so far: `scripts/test_migrations.py` 291 checks, `scripts/test_backup.py` 23, `scripts/test_retention.py` 13, all passing on SQLite 3.45. Every "schema" item below is tested against a real database. **No Go code has been compiled and the frontend has not started** (the authoring sandbox has no Go or npm).

| Milestone | Schema / rules | Go service | UI |
|-----------|---------------|------------|----|
| M0 scaffold | n/a | written, not compiled (server also serves the web app) | `web/` project created (package.json, Vite, Svelte 5, TypeScript, Tailwind 4, Biome); `api.ts` client RUN and tested with Node; `.svelte` files NOT compiled |
| M1 catalog, devices, payment methods | VERIFIED | written, not compiled | first screen written: connection status, device name, products, toppings, payment methods, numeric keypad + cash change calculator; not compiled |
| M3 orders and queue | VERIFIED (queue periods, immutability, snapshots, many toppings) | not written | not started |
| M4 payments | VERIFIED (append-only, split/partial, idempotent, derived status) | not written | not started |
| M5 production | VERIFIED (FIFO, release, READY rules, neighbour Serabi) | not written | not started |
| M6 stock | VERIFIED (batches, capital history, reservations, FIFO deduction at handover, shortfall, double-deduction guard) | not written | not started |
| M7 discounts, direct payments, refunds, neighbour obligations and settlements | VERIFIED (owner decisions R36-R38) | not written | not started |
| M8 expenses and withdrawals | VERIFIED | not written | not started |
| M9 reports and dashboard | views exist (order_money, cash_flow_entries, tp_obligations, expense_effective); report queries, profit with consumed capital, Excel/PDF export not written | not written | not started |
| M10 online orders | configurable customer fields VERIFIED; order tables NOT built | not written | not started |
| M11 notes, photos, reminders | VERIFIED | not written | not started |
| M12 backup/restore | design VERIFIED; retention policy VERIFIED | `internal/backup` written, not compiled; Google Drive and scheduler not written | not started |
| M13 validation | partly covered by the SQL suites (queue, FIFO, stock, payments, ownership, backup) | pending | pending |

### M10 design decision (made now, no question needed)
Online orders will REUSE the same orders, order_items, payments, refunds, discounts and obligation tables so every financial rule applies unchanged. The `orders` table gets a `channel` column (WARUNG / ONLINE) and online orders have no queue number, no production-queue entry and no ready/queue display. This needs one careful SQLite table rebuild of `orders` (queue columns become nullable for ONLINE only), plus `delivery_cost` and `courier_fee` as separate integer columns and customer values stored per configured field. Not started.

### Go backlog (schema exists and is tested; Go not written because there is no Go toolchain here)
Order service incl. queue period selection from `queue.period_mode` and `business.timezone`; payment endpoints and cash-change calculator; production service (run + FIFO query, release workflow, READY transitions); stock handover (COMPLETED transition + `stock_consume_fifo.sql` in one transaction, warn when 0 rows); discount, refund and settlement endpoints; expense endpoints and photo upload; notes/photos; reminder list; report endpoints; backup scheduler and retention call; restore endpoint with explicit confirmation.

### To verify on a machine with Go and npm
`go mod tidy && go vet ./... && go test ./...`, then the three Python suites. Pin Go, TypeScript 7+ and Biome versions.
