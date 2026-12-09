-- M5 owner decisions:
--  (1) neighbour Serabi must also be produced before the order is READY (product flag, no schema change)
--  (2) reducing/cancelling a line below what is already produced RELEASES the portions; they are
--      re-allocated FIFO to other orders, any leftover stays as surplus (stock link = U8)
--  (3) orders with no production lines skip READY and go ONGOING -> COMPLETED

ALTER TABLE production_runs ADD COLUMN kind TEXT NOT NULL DEFAULT 'PRODUCED' CHECK (kind IN ('PRODUCED','RELEASED'));
ALTER TABLE production_allocations ADD COLUMN reason TEXT;   -- e.g. 'RELEASE' for released portions

-- A line can never be reduced below what is already produced: release first, then reduce.
CREATE TRIGGER trg_order_items_qty_not_below_produced BEFORE UPDATE OF qty ON order_items
WHEN (SELECT COALESCE(SUM(qty_delta), 0) FROM production_allocations WHERE order_item_id = NEW.id) > NEW.qty
BEGIN SELECT RAISE(ABORT, 'release produced portions before reducing this line'); END;

-- READY only when the order has production lines and all of them are fully produced.
CREATE TRIGGER trg_orders_ready_needs_production BEFORE UPDATE OF status ON orders
WHEN NEW.status = 'READY'
 AND NOT EXISTS (SELECT 1 FROM order_production WHERE order_id = NEW.id AND all_produced = 1)
BEGIN SELECT RAISE(ABORT, 'READY requires all required portions produced; orders without production skip READY'); END;

-- Orders that have production lines must pass through READY; others may complete directly.
CREATE TRIGGER trg_orders_complete_rule BEFORE UPDATE OF status ON orders
WHEN NEW.status = 'COMPLETED' AND OLD.status = 'ONGOING'
 AND EXISTS (SELECT 1 FROM order_production WHERE order_id = NEW.id)
BEGIN SELECT RAISE(ABORT, 'orders with production lines must be READY before COMPLETED'); END;
