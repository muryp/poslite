-- FIFO allocation of one production run. Single source of truth: the Go service must execute
-- exactly this statement inside the same transaction that inserted the production_runs row.
-- Named parameters: :run_id (existing run), :run_qty (that run's qty), :device_id.
-- Order of service = order creation (created_at, then queue_number, which is monotonic in a period).
-- Only ONGOING orders and only lines that still have remaining portions are considered.
-- Portions beyond total outstanding demand are not allocated (surplus; meaning is U8).
WITH outstanding AS (
  SELECT i.id AS item_id,
         i.qty - COALESCE((SELECT SUM(a.qty_delta) FROM production_allocations a WHERE a.order_item_id = i.id), 0) AS remaining,
         o.created_at AS o_created, o.queue_number AS o_queue, i.created_at AS i_created
  FROM order_items i
  JOIN orders o ON o.id = i.order_id
  JOIN products p ON p.id = i.product_id
  WHERE o.status = 'ONGOING' AND p.tracks_production = 1 AND i.qty > 0
),
queued AS (
  SELECT item_id, remaining,
         COALESCE(SUM(remaining) OVER (ORDER BY o_created, o_queue, i_created, item_id
                                       ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0) AS before_qty
  FROM outstanding WHERE remaining > 0
)
INSERT INTO production_allocations (id, run_id, order_item_id, qty_delta, source, device_id)
SELECT lower(hex(randomblob(4))||'-'||hex(randomblob(2))||'-4'||substr(hex(randomblob(2)),2)||'-'||substr('89ab',abs(random())%4+1,1)||substr(hex(randomblob(2)),2)||'-'||hex(randomblob(6))),
       :run_id, item_id, MIN(remaining, :run_qty - before_qty), 'FIFO_AUTO', :device_id
FROM queued
WHERE :run_qty - before_qty > 0;
