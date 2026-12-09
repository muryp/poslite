-- M4 payments. Payments are append-only; a later payment is a new row.
-- Order totals and payment status are DERIVED (views), never stored, so they cannot drift.
-- NOT decided here: split of payments/discounts between own and third-party (U1, U2),
-- refunds/reversals (U3, U4), retained change (U6). No columns or logic exist for them.

CREATE TABLE payments (
  id              TEXT PRIMARY KEY,
  order_id        TEXT NOT NULL REFERENCES orders(id),
  method_id       TEXT NOT NULL REFERENCES payment_methods(id),
  amount          INTEGER NOT NULL CHECK (amount > 0),
  paid_at         TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  device_id       TEXT NOT NULL REFERENCES devices(id),
  idempotency_key TEXT NOT NULL UNIQUE,
  created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX ix_payments_order ON payments (order_id);
CREATE INDEX ix_payments_paid_at ON payments (paid_at);

CREATE TRIGGER trg_payments_no_update BEFORE UPDATE ON payments
BEGIN SELECT RAISE(ABORT, 'payments are immutable; record a new payment'); END;
CREATE TRIGGER trg_payments_no_delete BEFORE DELETE ON payments
BEGIN SELECT RAISE(ABORT, 'payments are never deleted'); END;

-- Gross amount per line: portions * (base price + all topping prices) + adjustment.
-- Removed lines (qty = 0) contribute nothing, including their adjustment.
CREATE VIEW order_item_amounts AS
SELECT i.id AS item_id,
       i.order_id,
       i.ownership_snapshot,
       CASE WHEN i.qty = 0 THEN 0
            ELSE i.qty * (i.unit_price_snapshot
                          + COALESCE((SELECT SUM(t.price_snapshot) FROM order_item_toppings t WHERE t.order_item_id = i.id), 0))
                 + i.line_adjustment
       END AS line_total
FROM order_items i;

CREATE VIEW order_summary AS
SELECT o.id AS order_id,
       o.queue_period,
       o.queue_number,
       o.status,
       COALESCE((SELECT SUM(a.line_total) FROM order_item_amounts a WHERE a.order_id = o.id), 0) AS total,
       COALESCE((SELECT SUM(p.amount) FROM payments p WHERE p.order_id = o.id), 0) AS paid,
       COALESCE((SELECT SUM(a.line_total) FROM order_item_amounts a WHERE a.order_id = o.id), 0)
         - COALESCE((SELECT SUM(p.amount) FROM payments p WHERE p.order_id = o.id), 0) AS balance,
       CASE
         WHEN COALESCE((SELECT SUM(p.amount) FROM payments p WHERE p.order_id = o.id), 0) = 0 THEN 'UNPAID'
         WHEN COALESCE((SELECT SUM(p.amount) FROM payments p WHERE p.order_id = o.id), 0)
              >= COALESCE((SELECT SUM(a.line_total) FROM order_item_amounts a WHERE a.order_id = o.id), 0) THEN 'PAID'
         ELSE 'PARTIAL'
       END AS payment_status
FROM orders o;
