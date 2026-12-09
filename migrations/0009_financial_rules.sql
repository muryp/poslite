-- Owner decisions (financial rules):
--  * Discounts are separate records, created before payment. At payment time the owner chooses
--    whether to APPLY an existing discount. A discount reduces OWN income only; it never changes
--    the neighbour's amount.
--  * The owner receives the money. A payment made DIRECTLY to the neighbour (received_by =
--    'THIRD_PARTY') counts toward what the customer has paid, but is NOT the owner's cash, sales
--    or obligation.
--  * Refund = a separate record linked to the original payment that reverses the corresponding
--    amount (own amount from own income; neighbour amount from the obligation). Nothing is deleted.
--  * Neighbour settlement = all-or-nothing per order obligation (no partial settlement), never an expense.
-- Assumption (flagged in DECISIONS): toppings always belong to the owner, even on a neighbour Serabi,
-- because the obligation equals the neighbour PRODUCT's selling price.

DROP VIEW order_reminders;
DROP VIEW order_summary;
DROP VIEW order_item_amounts;

-- ---------- per-line amounts split by ownership ----------
CREATE VIEW order_item_amounts AS
SELECT item_id, order_id, ownership_snapshot, base_amount, topping_amount,
       base_amount + topping_amount AS line_total,
       topping_amount + CASE WHEN ownership_snapshot = 'OWN' THEN base_amount ELSE 0 END AS own_amount,
       CASE WHEN ownership_snapshot = 'THIRD_PARTY' THEN base_amount ELSE 0 END AS third_party_amount
FROM (
  SELECT i.id AS item_id, i.order_id, i.ownership_snapshot,
         CASE WHEN i.qty = 0 THEN 0 ELSE i.qty * i.unit_price_snapshot + i.line_adjustment END AS base_amount,
         CASE WHEN i.qty = 0 THEN 0
              ELSE i.qty * COALESCE((SELECT SUM(t.price_snapshot) FROM order_item_toppings t WHERE t.order_item_id = i.id), 0)
         END AS topping_amount
  FROM order_items i
);

-- ---------- discounts ----------
CREATE TABLE order_discounts (
  id         TEXT PRIMARY KEY,
  order_id   TEXT NOT NULL REFERENCES orders(id),
  amount     INTEGER NOT NULL CHECK (amount > 0),     -- fixed Rupiah; the UI may compute it from a percentage
  note       TEXT,
  device_id  TEXT NOT NULL REFERENCES devices(id),
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX ix_order_discounts_order ON order_discounts (order_id);

CREATE TABLE order_discount_applications (
  id                      TEXT PRIMARY KEY,
  discount_id             TEXT NOT NULL REFERENCES order_discounts(id),
  entry_type              TEXT NOT NULL CHECK (entry_type IN ('ORIGINAL','REVERSAL')),
  reverses_application_id TEXT REFERENCES order_discount_applications(id),
  payment_id              TEXT REFERENCES payments(id),   -- payment during which it was chosen (optional)
  device_id               TEXT NOT NULL REFERENCES devices(id),
  idempotency_key         TEXT NOT NULL UNIQUE,
  applied_at              TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  CHECK ((entry_type = 'ORIGINAL' AND reverses_application_id IS NULL)
      OR (entry_type = 'REVERSAL' AND reverses_application_id IS NOT NULL))
);
CREATE UNIQUE INDEX ux_discount_one_application ON order_discount_applications (discount_id) WHERE entry_type = 'ORIGINAL';
CREATE UNIQUE INDEX ux_discount_one_reversal ON order_discount_applications (reverses_application_id);

-- ---------- who received a payment ----------
ALTER TABLE payments ADD COLUMN received_by TEXT NOT NULL DEFAULT 'OWN' CHECK (received_by IN ('OWN','THIRD_PARTY'));

-- ---------- refunds ----------
CREATE TABLE refunds (
  id              TEXT PRIMARY KEY,
  order_id        TEXT NOT NULL REFERENCES orders(id),
  payment_id      TEXT NOT NULL REFERENCES payments(id),   -- the original transaction being reversed
  method_id       TEXT NOT NULL REFERENCES payment_methods(id),
  refunded_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  note            TEXT,
  device_id       TEXT NOT NULL REFERENCES devices(id),
  idempotency_key TEXT NOT NULL UNIQUE,
  created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX ix_refunds_order ON refunds (order_id);
CREATE INDEX ix_refunds_payment ON refunds (payment_id);

-- The refunded amount is the sum of its items. Each item says whose money it is:
-- OWN (own income) or THIRD_PARTY (reduces the neighbour obligation). order_item_id NULL = an
-- unallocated refund, which is always OWN (the owner bears it; the neighbour is never charged by default).
CREATE TABLE refund_items (
  id            TEXT PRIMARY KEY,
  refund_id     TEXT NOT NULL REFERENCES refunds(id),
  order_item_id TEXT REFERENCES order_items(id),
  ownership     TEXT NOT NULL CHECK (ownership IN ('OWN','THIRD_PARTY')),
  amount        INTEGER NOT NULL CHECK (amount > 0),
  CHECK (order_item_id IS NOT NULL OR ownership = 'OWN')
);
CREATE INDEX ix_refund_items_refund ON refund_items (refund_id);
CREATE INDEX ix_refund_items_line ON refund_items (order_item_id);

-- ---------- neighbour settlements (all-or-nothing per order) ----------
CREATE TABLE third_party_settlements (
  id                     TEXT PRIMARY KEY,
  entry_type             TEXT NOT NULL DEFAULT 'ORIGINAL' CHECK (entry_type IN ('ORIGINAL','REVERSAL')),
  reverses_settlement_id TEXT REFERENCES third_party_settlements(id),
  method_id              TEXT NOT NULL REFERENCES payment_methods(id),
  settled_at             TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  note                   TEXT,
  device_id              TEXT NOT NULL REFERENCES devices(id),
  idempotency_key        TEXT NOT NULL UNIQUE,
  created_at             TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  CHECK ((entry_type = 'ORIGINAL' AND reverses_settlement_id IS NULL)
      OR (entry_type = 'REVERSAL' AND reverses_settlement_id IS NOT NULL))
);
CREATE UNIQUE INDEX ux_settlement_one_reversal ON third_party_settlements (reverses_settlement_id);

CREATE TABLE third_party_settlement_items (
  id            TEXT PRIMARY KEY,
  settlement_id TEXT NOT NULL REFERENCES third_party_settlements(id),
  order_id      TEXT NOT NULL REFERENCES orders(id),
  amount        INTEGER NOT NULL CHECK (amount > 0),
  UNIQUE (settlement_id, order_id)
);
CREATE INDEX ix_settlement_items_order ON third_party_settlement_items (order_id);

-- ---------- money views ----------
CREATE VIEW order_refund_totals AS
SELECT r.order_id,
       SUM(CASE WHEN ri.ownership = 'OWN' THEN ri.amount ELSE 0 END) AS own_refunded,
       SUM(CASE WHEN ri.ownership = 'THIRD_PARTY' THEN ri.amount ELSE 0 END) AS tp_refunded
FROM refunds r JOIN refund_items ri ON ri.refund_id = r.id
GROUP BY r.order_id;

CREATE VIEW order_discount_totals AS
SELECT d.order_id, SUM(d.amount) AS applied
FROM order_discounts d
JOIN order_discount_applications a ON a.discount_id = d.id AND a.entry_type = 'ORIGINAL'
WHERE NOT EXISTS (SELECT 1 FROM order_discount_applications r WHERE r.reverses_application_id = a.id)
GROUP BY d.order_id;

-- One row per order. Layer 1 = raw sums, layer 2 = totals, layer 3 = balance and status.
CREATE VIEW order_money AS
SELECT order_id, queue_period, queue_number, status,
       gross_total, own_gross, tp_gross, discount_applied, own_refunded, tp_refunded,
       own_revenue, tp_owed_gross, tp_direct_net, total, paid,
       total - paid AS balance,
       CASE WHEN paid <= 0 THEN 'UNPAID' WHEN paid >= total THEN 'PAID' ELSE 'PARTIAL' END AS payment_status
FROM (
  SELECT order_id, queue_period, queue_number, status,
         gross_total, own_gross, tp_gross, discount_applied, own_refunded, tp_refunded,
         CASE WHEN status = 'CANCELLED' THEN 0 ELSE own_gross - discount_applied - own_refunded END AS own_revenue,
         CASE WHEN status = 'CANCELLED' THEN 0 ELSE tp_gross - tp_refunded END AS tp_owed_gross,
         direct_to_neighbour - direct_refunded AS tp_direct_net,
         gross_total - discount_applied - own_refunded - tp_refunded AS total,
         payments_total - own_refunded - tp_refunded AS paid
  FROM (
    SELECT o.id AS order_id, o.queue_period, o.queue_number, o.status,
           COALESCE(g.gross, 0) AS gross_total, COALESCE(g.own_gross, 0) AS own_gross, COALESCE(g.tp_gross, 0) AS tp_gross,
           COALESCE(dt.applied, 0) AS discount_applied,
           COALESCE(rt.own_refunded, 0) AS own_refunded, COALESCE(rt.tp_refunded, 0) AS tp_refunded,
           COALESCE((SELECT SUM(p.amount) FROM payments p WHERE p.order_id = o.id), 0) AS payments_total,
           COALESCE((SELECT SUM(p.amount) FROM payments p WHERE p.order_id = o.id AND p.received_by = 'THIRD_PARTY'), 0) AS direct_to_neighbour,
           COALESCE((SELECT SUM(ri.amount) FROM refunds r JOIN refund_items ri ON ri.refund_id = r.id
                     JOIN payments p ON p.id = r.payment_id
                     WHERE r.order_id = o.id AND p.received_by = 'THIRD_PARTY'), 0) AS direct_refunded
    FROM orders o
    LEFT JOIN (SELECT order_id, SUM(line_total) AS gross, SUM(own_amount) AS own_gross, SUM(third_party_amount) AS tp_gross
               FROM order_item_amounts GROUP BY order_id) g ON g.order_id = o.id
    LEFT JOIN order_discount_totals dt ON dt.order_id = o.id
    LEFT JOIN order_refund_totals rt ON rt.order_id = o.id
  )
);

CREATE VIEW order_summary AS
SELECT order_id, queue_period, queue_number, status, total, paid, balance, payment_status FROM order_money;

-- Amount owed to the neighbour per order = neighbour items - refunded - paid directly by the customer.
-- Negative outstanding means the neighbour was paid more than now owed (shown, never auto-corrected).
CREATE VIEW tp_obligations AS
SELECT order_id, queue_period, queue_number, order_status, owed, settled, owed - settled AS outstanding,
       CASE WHEN owed - settled > 0 THEN 'UNPAID' WHEN owed > 0 OR settled > 0 THEN 'PAID' ELSE 'NONE' END AS status
FROM (
  SELECT m.order_id, m.queue_period, m.queue_number, m.status AS order_status,
         m.tp_owed_gross - m.tp_direct_net AS owed,
         COALESCE((SELECT SUM(i.amount) FROM third_party_settlement_items i
                   JOIN third_party_settlements s ON s.id = i.settlement_id
                   WHERE i.order_id = m.order_id
                     AND NOT EXISTS (SELECT 1 FROM third_party_settlements r WHERE r.reverses_settlement_id = s.id)), 0) AS settled
  FROM order_money m
)
WHERE owed > 0 OR settled > 0;

CREATE VIEW settlement_amounts AS
SELECT s.id, s.entry_type, s.method_id, s.settled_at, s.device_id,
       COALESCE((SELECT SUM(i.amount) FROM third_party_settlement_items i
                 WHERE i.settlement_id = COALESCE(s.reverses_settlement_id, s.id)), 0) AS amount
FROM third_party_settlements s;

-- Actual money in and out (cash flow). Direct-to-neighbour payments are NOT the owner's money.
-- Neighbour settlements and personal withdrawals are cash out but never operational expenses.
CREATE VIEW cash_flow_entries AS
SELECT 'PAYMENT' AS source, p.id AS ref_id, p.paid_at AS occurred_at, p.method_id, p.device_id, p.amount AS signed_amount
FROM payments p WHERE p.received_by = 'OWN'
UNION ALL
SELECT 'REFUND', r.id, r.refunded_at, r.method_id, r.device_id,
       -COALESCE((SELECT SUM(ri.amount) FROM refund_items ri WHERE ri.refund_id = r.id), 0)
FROM refunds r JOIN payments p ON p.id = r.payment_id WHERE p.received_by = 'OWN'
UNION ALL
SELECT CASE e.kind WHEN 'OPERATIONAL' THEN 'EXPENSE' ELSE 'WITHDRAWAL' END, e.id, e.occurred_at, e.method_id, e.device_id, -e.signed_amount
FROM expense_effective e
UNION ALL
SELECT 'THIRD_PARTY_SETTLEMENT', a.id, a.settled_at, a.method_id, a.device_id,
       CASE a.entry_type WHEN 'REVERSAL' THEN a.amount ELSE -a.amount END
FROM settlement_amounts a;

-- Same reminder view as before, now reading order_summary built on order_money.
CREATE VIEW order_reminders AS
SELECT 'UNCOLLECTED' AS reminder_type, o.id AS order_id, o.queue_period, o.queue_number, o.customer_name,
       CAST((julianday('now') - julianday(o.ready_at)) * 1440 AS INTEGER) AS age_minutes,
       th.v AS threshold_minutes, s.balance
FROM orders o
JOIN order_summary s ON s.order_id = o.id
JOIN (SELECT CAST(value AS INTEGER) AS v FROM settings WHERE key = 'reminder.uncollected_minutes') th
WHERE o.status = 'READY' AND o.ready_at IS NOT NULL
  AND (julianday('now') - julianday(o.ready_at)) * 1440 >= th.v
UNION ALL
SELECT 'UNPAID', o.id, o.queue_period, o.queue_number, o.customer_name,
       CAST((julianday('now') - julianday(o.created_at)) * 1440 AS INTEGER), th.v, s.balance
FROM orders o
JOIN order_summary s ON s.order_id = o.id
JOIN (SELECT CAST(value AS INTEGER) AS v FROM settings WHERE key = 'reminder.unpaid_minutes') th
WHERE o.status IN ('ONGOING','READY','COMPLETED') AND s.payment_status = 'UNPAID' AND s.total > 0
  AND (julianday('now') - julianday(o.created_at)) * 1440 >= th.v
UNION ALL
SELECT 'PARTIAL', o.id, o.queue_period, o.queue_number, o.customer_name,
       CAST((julianday('now') - julianday((SELECT MAX(p.paid_at) FROM payments p WHERE p.order_id = o.id))) * 1440 AS INTEGER),
       th.v, s.balance
FROM orders o
JOIN order_summary s ON s.order_id = o.id
JOIN (SELECT CAST(value AS INTEGER) AS v FROM settings WHERE key = 'reminder.partial_minutes') th
WHERE o.status IN ('ONGOING','READY','COMPLETED') AND s.payment_status = 'PARTIAL'
  AND (julianday('now') - julianday((SELECT MAX(p.paid_at) FROM payments p WHERE p.order_id = o.id))) * 1440 >= th.v;

-- ---------- guards ----------
-- append-only
CREATE TRIGGER trg_discounts_no_update BEFORE UPDATE ON order_discounts BEGIN SELECT RAISE(ABORT, 'discounts are immutable'); END;
CREATE TRIGGER trg_discounts_no_delete BEFORE DELETE ON order_discounts BEGIN SELECT RAISE(ABORT, 'discounts are never deleted'); END;
CREATE TRIGGER trg_disc_app_no_update BEFORE UPDATE ON order_discount_applications BEGIN SELECT RAISE(ABORT, 'discount applications are append-only'); END;
CREATE TRIGGER trg_disc_app_no_delete BEFORE DELETE ON order_discount_applications BEGIN SELECT RAISE(ABORT, 'discount applications are append-only'); END;
CREATE TRIGGER trg_refunds_no_update BEFORE UPDATE ON refunds BEGIN SELECT RAISE(ABORT, 'refunds are immutable'); END;
CREATE TRIGGER trg_refunds_no_delete BEFORE DELETE ON refunds BEGIN SELECT RAISE(ABORT, 'refunds are never deleted'); END;
CREATE TRIGGER trg_refund_items_no_update BEFORE UPDATE ON refund_items BEGIN SELECT RAISE(ABORT, 'refund items are immutable'); END;
CREATE TRIGGER trg_refund_items_no_delete BEFORE DELETE ON refund_items BEGIN SELECT RAISE(ABORT, 'refund items are never deleted'); END;
CREATE TRIGGER trg_settlements_no_update BEFORE UPDATE ON third_party_settlements BEGIN SELECT RAISE(ABORT, 'settlements are immutable; record a reversal'); END;
CREATE TRIGGER trg_settlements_no_delete BEFORE DELETE ON third_party_settlements BEGIN SELECT RAISE(ABORT, 'settlements are never deleted'); END;
CREATE TRIGGER trg_settlement_items_no_update BEFORE UPDATE ON third_party_settlement_items BEGIN SELECT RAISE(ABORT, 'settlement items are immutable'); END;
CREATE TRIGGER trg_settlement_items_no_delete BEFORE DELETE ON third_party_settlement_items BEGIN SELECT RAISE(ABORT, 'settlement items are never deleted'); END;

-- discounts: a reversal mirrors its original; an applied discount may never exceed own income
CREATE TRIGGER trg_disc_app_reversal_mirrors BEFORE INSERT ON order_discount_applications
WHEN NEW.entry_type = 'REVERSAL'
 AND NOT EXISTS (SELECT 1 FROM order_discount_applications o WHERE o.id = NEW.reverses_application_id
                 AND o.entry_type = 'ORIGINAL' AND o.discount_id = NEW.discount_id)
BEGIN SELECT RAISE(ABORT, 'a reversal must reverse the original application of the same discount'); END;

CREATE TRIGGER trg_disc_app_cap BEFORE INSERT ON order_discount_applications
WHEN NEW.entry_type = 'ORIGINAL'
 AND (SELECT d.amount FROM order_discounts d WHERE d.id = NEW.discount_id)
     + COALESCE((SELECT m.discount_applied FROM order_money m WHERE m.order_id = (SELECT order_id FROM order_discounts WHERE id = NEW.discount_id)), 0)
   > COALESCE((SELECT m.own_gross - m.own_refunded FROM order_money m WHERE m.order_id = (SELECT order_id FROM order_discounts WHERE id = NEW.discount_id)), 0)
BEGIN SELECT RAISE(ABORT, 'discount cannot exceed the owner''s own amount of the order'); END;

CREATE TRIGGER trg_order_items_discount_cap AFTER UPDATE ON order_items
WHEN COALESCE((SELECT m.discount_applied FROM order_money m WHERE m.order_id = NEW.order_id), 0)
   > COALESCE((SELECT m.own_gross - m.own_refunded FROM order_money m WHERE m.order_id = NEW.order_id), 0)
BEGIN SELECT RAISE(ABORT, 'reverse the applied discount before reducing own items below it'); END;

-- direct payments to the neighbour cannot exceed what the neighbour items are worth
CREATE TRIGGER trg_payments_direct_cap BEFORE INSERT ON payments
WHEN NEW.received_by = 'THIRD_PARTY'
 AND NEW.amount + COALESCE((SELECT m.tp_direct_net FROM order_money m WHERE m.order_id = NEW.order_id), 0)
   > COALESCE((SELECT m.tp_owed_gross FROM order_money m WHERE m.order_id = NEW.order_id), 0)
BEGIN SELECT RAISE(ABORT, 'payment made directly to the neighbour cannot exceed the neighbour items of the order'); END;

-- refunds
CREATE TRIGGER trg_refunds_same_order BEFORE INSERT ON refunds
WHEN (SELECT order_id FROM payments WHERE id = NEW.payment_id) <> NEW.order_id
BEGIN SELECT RAISE(ABORT, 'refund must belong to the same order as the original payment'); END;

CREATE TRIGGER trg_refund_items_checks BEFORE INSERT ON refund_items
WHEN NEW.order_item_id IS NOT NULL
 AND ((SELECT i.order_id FROM order_items i WHERE i.id = NEW.order_item_id) <> (SELECT r.order_id FROM refunds r WHERE r.id = NEW.refund_id)
   OR (NEW.ownership = 'THIRD_PARTY' AND (SELECT i.ownership_snapshot FROM order_items i WHERE i.id = NEW.order_item_id) <> 'THIRD_PARTY'))
BEGIN SELECT RAISE(ABORT, 'refund item must match its order and ownership'); END;

CREATE TRIGGER trg_refund_items_line_cap BEFORE INSERT ON refund_items
WHEN NEW.order_item_id IS NOT NULL
 AND NEW.amount + COALESCE((SELECT SUM(x.amount) FROM refund_items x WHERE x.order_item_id = NEW.order_item_id AND x.ownership = NEW.ownership), 0)
   > (SELECT CASE NEW.ownership WHEN 'OWN' THEN a.own_amount ELSE a.third_party_amount END FROM order_item_amounts a WHERE a.item_id = NEW.order_item_id)
BEGIN SELECT RAISE(ABORT, 'refund exceeds what was sold on this line'); END;

CREATE TRIGGER trg_refund_items_payment_cap BEFORE INSERT ON refund_items
WHEN NEW.amount + COALESCE((SELECT SUM(x.amount) FROM refund_items x JOIN refunds rx ON rx.id = x.refund_id
                            WHERE rx.payment_id = (SELECT payment_id FROM refunds WHERE id = NEW.refund_id)), 0)
   > (SELECT p.amount FROM payments p WHERE p.id = (SELECT payment_id FROM refunds WHERE id = NEW.refund_id))
BEGIN SELECT RAISE(ABORT, 'refund exceeds the original payment'); END;

-- settlements
CREATE TRIGGER trg_settlement_reversal_mirrors BEFORE INSERT ON third_party_settlements
WHEN NEW.entry_type = 'REVERSAL'
 AND NOT EXISTS (SELECT 1 FROM third_party_settlements o WHERE o.id = NEW.reverses_settlement_id
                 AND o.entry_type = 'ORIGINAL' AND o.method_id = NEW.method_id)
BEGIN SELECT RAISE(ABORT, 'a reversal must reverse an original settlement with the same method'); END;

CREATE TRIGGER trg_settlement_items_only_original BEFORE INSERT ON third_party_settlement_items
WHEN (SELECT entry_type FROM third_party_settlements WHERE id = NEW.settlement_id) <> 'ORIGINAL'
BEGIN SELECT RAISE(ABORT, 'a reversal carries no items'); END;

-- no partial settlement: an item must equal the order's full outstanding obligation
CREATE TRIGGER trg_settlement_items_full_amount BEFORE INSERT ON third_party_settlement_items
WHEN NEW.amount <> COALESCE((SELECT o.outstanding FROM tp_obligations o WHERE o.order_id = NEW.order_id), 0)
BEGIN SELECT RAISE(ABORT, 'settlement must equal the full outstanding obligation of the order'); END;
