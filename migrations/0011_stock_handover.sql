-- Owner decision (Q-STOCK-FLOW, safe default "B"): finishing production only earmarks portions;
-- stock is reduced ONCE, when the order is handed over (COMPLETED), by queries/stock_consume_fifo.sql.
-- This guard makes a double deduction of the same order line impossible at database level.
CREATE TRIGGER trg_stock_movements_line_cap BEFORE INSERT ON stock_movements
WHEN NEW.order_item_id IS NOT NULL AND NEW.movement_type = 'CONSUME'
 AND COALESCE((SELECT -SUM(m.qty_delta) FROM stock_movements m WHERE m.order_item_id = NEW.order_item_id AND m.movement_type = 'CONSUME'), 0)
     - NEW.qty_delta
   > (SELECT qty FROM order_items WHERE id = NEW.order_item_id)
BEGIN SELECT RAISE(ABORT, 'this order line has already been deducted from stock'); END;
