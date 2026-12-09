# Database Design (matches migrations 0001-0011; verified by scripts/test_migrations.py, 291 checks)
Conventions: UUID text ids, integer Rupiah, UTC ISO-8601 timestamps, `device_id` on every transaction, foreign keys on. Financial and history rows are never updated or deleted (triggers abort). Totals are views.

| Migration | Contents |
|-----------|----------|
| 0001 foundation | devices, settings, products (ownership OWN/THIRD_PARTY, nullable price, allows_toppings, tracks_stock), toppings, payment_methods, seed catalog |
| 0002 orders | queue_counters, orders (unique queue_period+queue_number, immutable), order_items (price/ownership snapshots, `line_adjustment` = manual price correction, qty 0 = removed), order_item_toppings (many per line), order_events (append-only) |
| 0003 payments | payments (append-only, idempotent), order totals and status as views |
| 0004 production | products.tracks_production, production_runs, production_allocations (ledger, bounds trigger), views item_production / order_production, `queries/production_fifo.sql` |
| 0005 production rules | RELEASED runs, no reduction below produced, READY only when all required portions produced, orders without production skip READY |
| 0006 expenses | expense_categories, expenses (OPERATIONAL / PERSONAL_WITHDRAWAL, reversal corrections), expense_photos, view expense_effective |
| 0007 notes/reminders | order_notes, order_photos (append-only, any order status), orders.ready_at, reminder settings validation, view order_reminders |
| 0008 stock | stock_batches (never merged), stock_batch_capital (revisions, UNKNOWN never 0), stock_movements (CONSUME/ADJUST, negative stock allowed), views batch_stock, topping_reservations, topping_availability |
| 0009 financial rules | order_discounts + applications (own only, capped, reversible), payments.received_by, refunds + refund_items, third_party_settlements + items (+ reversals, all-or-nothing), views order_item_amounts, order_money, order_summary, tp_obligations, settlement_amounts, cash_flow_entries, order_reminders |
| 0010 defaults | safe default settings (queue mode, time zone, reminders, backup), validation triggers, configurable online_customer_fields |
| 0011 stock handover | trigger blocking a second deduction of the same order line; `queries/stock_consume_fifo.sql` |

## Money model (one row per order in `order_money`)
- `gross_total` = sum of line amounts; line amount = qty x (unit price + toppings) + line adjustment; removed lines count 0.
- `own_gross` = own product lines + ALL toppings; `tp_gross` = neighbour product lines.
- `total` = gross - applied discounts - refunds. `paid` = payments (any recipient) - refunds. `balance` = total - paid. Status UNPAID / PARTIAL / PAID.
- `own_revenue` = own_gross - applied discounts - own refunds (0 if cancelled). Discounts never touch `tp_*`.
- Obligation (`tp_obligations`) = neighbour items - neighbour refunds - paid directly to the neighbour; settled amounts from non-reversed settlements; status UNPAID / PAID / NONE.
- `cash_flow_entries` = owner's actual money: payments received by the owner, refunds of those payments, expenses, withdrawals, neighbour settlements (each its own source, none mixed into profit).

## Still to design (not built)
Online orders (M10): decision recorded in IMPLEMENTATION-PLAN. Stock FIFO is done as SQL, not yet wired into a Go service. Technical log table. Backup history table.
