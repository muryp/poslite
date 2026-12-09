-- M3 order schema. Queue numbers are unique per queue_period (restartable), never reused
-- inside a period, never changed. Orders and their history are never deleted.

CREATE TABLE queue_counters (
  queue_period TEXT PRIMARY KEY,
  last_number  INTEGER NOT NULL CHECK (last_number >= 0)
);

CREATE TABLE orders (
  id              TEXT PRIMARY KEY,
  queue_period    TEXT NOT NULL,
  queue_number    INTEGER NOT NULL CHECK (queue_number > 0),
  customer_name   TEXT,
  status          TEXT NOT NULL DEFAULT 'ONGOING' CHECK (status IN ('ONGOING','READY','COMPLETED','CANCELLED')),
  device_id       TEXT NOT NULL REFERENCES devices(id),
  idempotency_key TEXT NOT NULL UNIQUE,
  created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  UNIQUE (queue_period, queue_number)
);
CREATE INDEX ix_orders_status ON orders (status, created_at);

-- One line = one product configuration. Portions with the same topping set share a line;
-- portions with different toppings use different lines. qty = 0 means the line was removed
-- (kept for history). Prices are snapshots; later catalog changes never alter them.
-- line_adjustment: signed Rupiah (negative = discount, positive = price correction).
-- How adjustments split between own/third-party items is UNDECIDED (U1) and not computed here.
CREATE TABLE order_items (
  id                    TEXT PRIMARY KEY,
  order_id              TEXT NOT NULL REFERENCES orders(id),
  product_id            TEXT NOT NULL REFERENCES products(id),
  product_name_snapshot TEXT NOT NULL,
  ownership_snapshot    TEXT NOT NULL CHECK (ownership_snapshot IN ('OWN','THIRD_PARTY')),
  qty                   INTEGER NOT NULL CHECK (qty >= 0),
  unit_price_snapshot   INTEGER NOT NULL CHECK (unit_price_snapshot >= 0),
  line_adjustment       INTEGER NOT NULL DEFAULT 0,
  adjustment_note       TEXT,
  created_at            TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  updated_at            TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX ix_order_items_order ON order_items (order_id);

-- Zero, one or many toppings per line (confirmed: a Serabi may carry several toppings).
CREATE TABLE order_item_toppings (
  id                    TEXT PRIMARY KEY,
  order_item_id         TEXT NOT NULL REFERENCES order_items(id),
  topping_id            TEXT NOT NULL REFERENCES toppings(id),
  topping_name_snapshot TEXT NOT NULL,
  price_snapshot        INTEGER NOT NULL CHECK (price_snapshot >= 0),
  UNIQUE (order_item_id, topping_id)
);

-- Append-only history: create, edit, reduce, reset, cancel, status changes.
CREATE TABLE order_events (
  id         TEXT PRIMARY KEY,
  order_id   TEXT NOT NULL REFERENCES orders(id),
  event_type TEXT NOT NULL CHECK (event_type IN ('CREATED','EDITED','REDUCED','RESET','CANCELLED','STATUS_CHANGED')),
  detail     TEXT,
  device_id  TEXT NOT NULL REFERENCES devices(id),
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX ix_order_events_order ON order_events (order_id, created_at);

-- Immutability guards.
CREATE TRIGGER trg_orders_no_delete BEFORE DELETE ON orders
BEGIN SELECT RAISE(ABORT, 'orders are never deleted; cancel instead'); END;

CREATE TRIGGER trg_orders_queue_immutable BEFORE UPDATE OF queue_period, queue_number ON orders
BEGIN SELECT RAISE(ABORT, 'queue number is permanent'); END;

CREATE TRIGGER trg_order_items_no_delete BEFORE DELETE ON order_items
BEGIN SELECT RAISE(ABORT, 'order items are never deleted; set qty to 0'); END;

CREATE TRIGGER trg_order_events_no_update BEFORE UPDATE ON order_events
BEGIN SELECT RAISE(ABORT, 'order history is append-only'); END;

CREATE TRIGGER trg_order_events_no_delete BEFORE DELETE ON order_events
BEGIN SELECT RAISE(ABORT, 'order history is append-only'); END;
