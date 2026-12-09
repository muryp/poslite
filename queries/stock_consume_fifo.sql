-- Deduct stock FIFO for one item (product OR topping). Run inside the transaction that sets the
-- order to COMPLETED. Named parameters: :product_id or :topping_id (the other NULL), :qty (>0),
-- :order_item_id, :order_item_topping_id (either may be NULL), :device_id, :reason.
-- Oldest batch with stock first (received_at, batch_seq). If demand exceeds ALL batches, the shortfall
-- is recorded as a negative movement on the NEWEST batch (negative stock is allowed; never silently rejected).
-- If the item has no batch at all, 0 rows are inserted: the caller must detect that and warn the cashier.
WITH b AS (
  SELECT batch_id, received_at, batch_seq, MAX(on_hand, 0) AS avail
  FROM batch_stock
  WHERE (:product_id IS NOT NULL AND product_id = :product_id)
     OR (:topping_id IS NOT NULL AND topping_id = :topping_id)
),
q AS (
  SELECT batch_id, avail,
         COALESCE(SUM(avail) OVER (ORDER BY received_at, batch_seq ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0) AS before_qty
  FROM b
),
take AS (
  SELECT batch_id, MIN(avail, :qty - before_qty) AS t
  FROM q WHERE avail > 0 AND :qty - before_qty > 0
),
over AS (
  SELECT (SELECT batch_id FROM b ORDER BY received_at DESC, batch_seq DESC LIMIT 1) AS batch_id,
         :qty - COALESCE((SELECT SUM(t) FROM take), 0) AS t
)
INSERT INTO stock_movements (id, batch_id, movement_type, qty_delta, reason, order_item_id, order_item_topping_id, device_id)
SELECT lower(hex(randomblob(4))||'-'||hex(randomblob(2))||'-4'||substr(hex(randomblob(2)),2)||'-'||substr('89ab',abs(random())%4+1,1)||substr(hex(randomblob(2)),2)||'-'||hex(randomblob(6))),
       batch_id, 'CONSUME', -t, :reason, :order_item_id, :order_item_topping_id, :device_id
FROM take WHERE t > 0
UNION ALL
SELECT lower(hex(randomblob(4))||'-'||hex(randomblob(2))||'-4'||substr(hex(randomblob(2)),2)||'-'||substr('89ab',abs(random())%4+1,1)||substr(hex(randomblob(2)),2)||'-'||hex(randomblob(6))),
       batch_id, 'CONSUME', -t, :reason || ' (shortfall: negative stock)', :order_item_id, :order_item_topping_id, :device_id
FROM over WHERE t > 0 AND batch_id IS NOT NULL;
