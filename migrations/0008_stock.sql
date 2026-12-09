-- M6a stock batches, capital, movements, topping reservations.
-- NOT included (needs owner decision): FIFO consumption algorithm, what happens when consumption
-- exceeds all batches (negative stock bookkeeping), link to production (U8), refund returns (U4).
-- Stock is tracked only for items with tracks_stock = 1. Negative stock is ALLOWED: no on-hand check.

CREATE TABLE stock_batches (
  id          TEXT PRIMARY KEY,
  product_id  TEXT REFERENCES products(id),
  topping_id  TEXT REFERENCES toppings(id),
  batch_seq   INTEGER NOT NULL CHECK (batch_seq > 0),      -- Batch 001, 002 ... per item
  quantity_in INTEGER NOT NULL CHECK (quantity_in > 0),
  received_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  note        TEXT,
  device_id   TEXT NOT NULL REFERENCES devices(id),
  created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  CHECK ((product_id IS NOT NULL AND topping_id IS NULL) OR (product_id IS NULL AND topping_id IS NOT NULL)),
  UNIQUE (product_id, batch_seq),
  UNIQUE (topping_id, batch_seq)
);
CREATE INDEX ix_stock_batches_item ON stock_batches (product_id, topping_id, received_at);

-- Every addition is a NEW batch; batches are never merged, edited or deleted.
CREATE TRIGGER trg_stock_batches_no_update BEFORE UPDATE ON stock_batches
BEGIN SELECT RAISE(ABORT, 'stock batches are immutable; capital changes go to stock_batch_capital'); END;
CREATE TRIGGER trg_stock_batches_no_delete BEFORE DELETE ON stock_batches
BEGIN SELECT RAISE(ABORT, 'stock batches are never deleted'); END;
CREATE TRIGGER trg_stock_batches_tracked BEFORE INSERT ON stock_batches
WHEN (NEW.product_id IS NOT NULL AND (SELECT tracks_stock FROM products WHERE id = NEW.product_id) = 0)
  OR (NEW.topping_id IS NOT NULL AND (SELECT tracks_stock FROM toppings WHERE id = NEW.topping_id) = 0)
BEGIN SELECT RAISE(ABORT, 'stock tracking is not enabled for this item'); END;

-- Capital history. Current capital = row with the highest rev. UNKNOWN is never zero.
CREATE TABLE stock_batch_capital (
  id            TEXT PRIMARY KEY,
  batch_id      TEXT NOT NULL REFERENCES stock_batches(id),
  rev           INTEGER NOT NULL CHECK (rev > 0),
  status        TEXT NOT NULL CHECK (status IN ('KNOWN','UNKNOWN')),
  total_capital INTEGER,
  note          TEXT,
  device_id     TEXT NOT NULL REFERENCES devices(id),
  created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  UNIQUE (batch_id, rev),
  CHECK ((status = 'KNOWN' AND total_capital IS NOT NULL AND total_capital >= 0)
      OR (status = 'UNKNOWN' AND total_capital IS NULL))
);
CREATE TRIGGER trg_batch_capital_rev BEFORE INSERT ON stock_batch_capital
WHEN NEW.rev <> (SELECT COALESCE(MAX(rev), 0) + 1 FROM stock_batch_capital WHERE batch_id = NEW.batch_id)
BEGIN SELECT RAISE(ABORT, 'capital revisions must be sequential'); END;
CREATE TRIGGER trg_batch_capital_no_update BEFORE UPDATE ON stock_batch_capital
BEGIN SELECT RAISE(ABORT, 'capital history is append-only'); END;
CREATE TRIGGER trg_batch_capital_no_delete BEFORE DELETE ON stock_batch_capital
BEGIN SELECT RAISE(ABORT, 'capital history is append-only'); END;

-- Movement ledger. CONSUME is negative, ADJUST is any non-zero correction.
-- Linking a CONSUME to an order topping line is how reservations are settled WITHOUT a second deduction.
CREATE TABLE stock_movements (
  id                    TEXT PRIMARY KEY,
  batch_id              TEXT NOT NULL REFERENCES stock_batches(id),
  movement_type         TEXT NOT NULL CHECK (movement_type IN ('CONSUME','ADJUST')),
  qty_delta             INTEGER NOT NULL,
  reason                TEXT,
  order_item_id         TEXT REFERENCES order_items(id),
  order_item_topping_id TEXT REFERENCES order_item_toppings(id),
  device_id             TEXT NOT NULL REFERENCES devices(id),
  idempotency_key       TEXT UNIQUE,
  created_at            TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  CHECK ((movement_type = 'CONSUME' AND qty_delta < 0) OR (movement_type = 'ADJUST' AND qty_delta <> 0))
);
CREATE INDEX ix_stock_movements_batch ON stock_movements (batch_id, created_at);
CREATE INDEX ix_stock_movements_topping_line ON stock_movements (order_item_topping_id);
CREATE TRIGGER trg_stock_movements_no_update BEFORE UPDATE ON stock_movements
BEGIN SELECT RAISE(ABORT, 'stock movements are append-only'); END;
CREATE TRIGGER trg_stock_movements_no_delete BEFORE DELETE ON stock_movements
BEGIN SELECT RAISE(ABORT, 'stock movements are append-only'); END;

-- Per batch: remaining quantity (may be negative) and current capital. Unit capital is NULL when unknown.
CREATE VIEW batch_stock AS
SELECT b.id AS batch_id, b.product_id, b.topping_id, b.batch_seq, b.received_at, b.quantity_in,
       b.quantity_in + COALESCE((SELECT SUM(m.qty_delta) FROM stock_movements m WHERE m.batch_id = b.id), 0) AS on_hand,
       COALESCE(c.status, 'UNKNOWN') AS capital_status,
       c.total_capital AS total_capital,
       CASE WHEN c.status = 'KNOWN' THEN c.total_capital * 1.0 / b.quantity_in END AS unit_capital
FROM stock_batches b
LEFT JOIN stock_batch_capital c
  ON c.batch_id = b.id AND c.rev = (SELECT MAX(rev) FROM stock_batch_capital WHERE batch_id = b.id);

-- Topping reservations are DERIVED, so they cannot drift and cancelling/reducing releases them automatically.
-- Reserved per order topping line = max(portions in line - already consumed for that line, 0),
-- counted only for non-cancelled orders and non-removed lines. Reservation never deducts on-hand stock.
CREATE VIEW topping_reservations AS
SELECT t.topping_id,
       SUM(MAX(i.qty - COALESCE((SELECT -SUM(m.qty_delta) FROM stock_movements m
                                 WHERE m.order_item_topping_id = t.id AND m.movement_type = 'CONSUME'), 0), 0)) AS reserved
FROM order_item_toppings t
JOIN order_items i ON i.id = t.order_item_id
JOIN orders o ON o.id = i.order_id
WHERE o.status <> 'CANCELLED' AND i.qty > 0
GROUP BY t.topping_id;

CREATE VIEW topping_availability AS
SELECT tp.id AS topping_id,
       COALESCE((SELECT SUM(bs.on_hand) FROM batch_stock bs WHERE bs.topping_id = tp.id), 0) AS on_hand,
       COALESCE((SELECT r.reserved FROM topping_reservations r WHERE r.topping_id = tp.id), 0) AS reserved,
       COALESCE((SELECT SUM(bs.on_hand) FROM batch_stock bs WHERE bs.topping_id = tp.id), 0)
         - COALESCE((SELECT r.reserved FROM topping_reservations r WHERE r.topping_id = tp.id), 0) AS available
FROM toppings tp WHERE tp.tracks_stock = 1;
