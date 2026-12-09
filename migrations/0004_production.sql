-- M5 production queue (queue side only). NOT linked to stock batches: that link is U8 (undecided).
-- Which products are produced is data: products.tracks_production (not hardcoded to a name).

ALTER TABLE products ADD COLUMN tracks_production INTEGER NOT NULL DEFAULT 0 CHECK (tracks_production IN (0, 1));
UPDATE products SET tracks_production = 1 WHERE name = 'Serabi' AND ownership = 'OWN';  -- provisional seed, see DECISIONS

-- One row per production action ("N portions finished"). Append-only.
CREATE TABLE production_runs (
  id         TEXT PRIMARY KEY,
  qty        INTEGER NOT NULL CHECK (qty > 0),
  note       TEXT,
  device_id  TEXT NOT NULL REFERENCES devices(id),
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

-- Ledger of portions completed per order line. produced(line) = SUM(qty_delta).
-- FIFO_AUTO rows come from a run; MANUAL_EDIT rows are direct corrections (signed delta).
-- Append-only: history of exactly what was completed, so nothing is ever counted twice.
CREATE TABLE production_allocations (
  id            TEXT PRIMARY KEY,
  run_id        TEXT REFERENCES production_runs(id),
  order_item_id TEXT NOT NULL REFERENCES order_items(id),
  qty_delta     INTEGER NOT NULL CHECK (qty_delta <> 0),
  source        TEXT NOT NULL CHECK (source IN ('FIFO_AUTO','MANUAL_EDIT')),
  device_id     TEXT NOT NULL REFERENCES devices(id),
  created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  CHECK ((source = 'FIFO_AUTO' AND run_id IS NOT NULL AND qty_delta > 0) OR source = 'MANUAL_EDIT')
);
CREATE INDEX ix_prod_alloc_item ON production_allocations (order_item_id);

-- Invariant: 0 <= produced <= line qty after every insert.
CREATE TRIGGER trg_prod_alloc_bounds BEFORE INSERT ON production_allocations
WHEN (SELECT COALESCE(SUM(qty_delta), 0) FROM production_allocations WHERE order_item_id = NEW.order_item_id) + NEW.qty_delta < 0
  OR (SELECT COALESCE(SUM(qty_delta), 0) FROM production_allocations WHERE order_item_id = NEW.order_item_id) + NEW.qty_delta
     > (SELECT qty FROM order_items WHERE id = NEW.order_item_id)
BEGIN SELECT RAISE(ABORT, 'produced quantity must stay between 0 and the ordered quantity'); END;

CREATE TRIGGER trg_prod_alloc_no_update BEFORE UPDATE ON production_allocations
BEGIN SELECT RAISE(ABORT, 'production history is append-only'); END;
CREATE TRIGGER trg_prod_alloc_no_delete BEFORE DELETE ON production_allocations
BEGIN SELECT RAISE(ABORT, 'production history is append-only'); END;
CREATE TRIGGER trg_prod_runs_no_update BEFORE UPDATE ON production_runs
BEGIN SELECT RAISE(ABORT, 'production history is append-only'); END;
CREATE TRIGGER trg_prod_runs_no_delete BEFORE DELETE ON production_runs
BEGIN SELECT RAISE(ABORT, 'production history is append-only'); END;

-- Per line: ordered, completed, remaining. Only products with tracks_production = 1.
-- Toppings are never part of portion counts.
CREATE VIEW item_production AS
SELECT i.id AS item_id, i.order_id, i.qty,
       COALESCE((SELECT SUM(a.qty_delta) FROM production_allocations a WHERE a.order_item_id = i.id), 0) AS produced,
       MAX(i.qty - COALESCE((SELECT SUM(a.qty_delta) FROM production_allocations a WHERE a.order_item_id = i.id), 0), 0) AS remaining
FROM order_items i JOIN products p ON p.id = i.product_id
WHERE p.tracks_production = 1 AND i.qty > 0;

CREATE VIEW order_production AS
SELECT order_id, SUM(qty) AS required, SUM(produced) AS produced, SUM(remaining) AS remaining,
       CASE WHEN SUM(remaining) = 0 THEN 1 ELSE 0 END AS all_produced
FROM item_production GROUP BY order_id;
