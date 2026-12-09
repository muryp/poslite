-- M11 notes, photos, reminders.
-- Notes/photos can be added at any time (even to COMPLETED or CANCELLED orders) and NEVER change
-- order values. Reminders are a read-only VIEW: they never cancel or modify orders.
-- Reminder thresholds are settings. If a threshold is not set, that reminder type is OFF
-- (the owner has not specified default values, so none are invented).

CREATE TABLE order_notes (
  id         TEXT PRIMARY KEY,
  order_id   TEXT NOT NULL REFERENCES orders(id),
  body       TEXT NOT NULL CHECK (length(trim(body)) > 0),
  device_id  TEXT NOT NULL REFERENCES devices(id),
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX ix_order_notes_order ON order_notes (order_id, created_at);

CREATE TABLE order_photos (
  id         TEXT PRIMARY KEY,
  order_id   TEXT NOT NULL REFERENCES orders(id),
  file_path  TEXT NOT NULL CHECK (length(file_path) > 0),
  mime_type  TEXT,
  caption    TEXT,
  device_id  TEXT NOT NULL REFERENCES devices(id),
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX ix_order_photos_order ON order_photos (order_id, created_at);

-- Notes/photos are evidence: append-only (deleting/editing is not specified, so not allowed).
CREATE TRIGGER trg_order_notes_no_update BEFORE UPDATE ON order_notes
BEGIN SELECT RAISE(ABORT, 'order notes are append-only'); END;
CREATE TRIGGER trg_order_notes_no_delete BEFORE DELETE ON order_notes
BEGIN SELECT RAISE(ABORT, 'order notes are append-only'); END;
CREATE TRIGGER trg_order_photos_no_update BEFORE UPDATE ON order_photos
BEGIN SELECT RAISE(ABORT, 'order photos are append-only'); END;
CREATE TRIGGER trg_order_photos_no_delete BEFORE DELETE ON order_photos
BEGIN SELECT RAISE(ABORT, 'order photos are append-only'); END;

-- When did the order become READY? Needed for "not collected" reminders.
ALTER TABLE orders ADD COLUMN ready_at TEXT;
CREATE TRIGGER trg_orders_ready_at_set AFTER UPDATE OF status ON orders
WHEN NEW.status = 'READY' AND OLD.status <> 'READY'
BEGIN UPDATE orders SET ready_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id = NEW.id; END;
CREATE TRIGGER trg_orders_ready_at_clear AFTER UPDATE OF status ON orders
WHEN NEW.status <> 'READY' AND OLD.status = 'READY'
BEGIN UPDATE orders SET ready_at = NULL WHERE id = NEW.id; END;

-- Reminder thresholds must be positive whole minutes.
--   reminder.uncollected_minutes  READY but not handed over for this long
--   reminder.unpaid_minutes       nothing paid, counted from order creation
--   reminder.partial_minutes      partly paid, counted from the LAST payment
CREATE TRIGGER trg_settings_reminder_valid_ins BEFORE INSERT ON settings
WHEN NEW.key LIKE 'reminder.%' AND (NEW.value = '' OR NEW.value GLOB '*[^0-9]*' OR CAST(NEW.value AS INTEGER) <= 0)
BEGIN SELECT RAISE(ABORT, 'reminder thresholds must be positive whole minutes'); END;
CREATE TRIGGER trg_settings_reminder_valid_upd BEFORE UPDATE ON settings
WHEN NEW.key LIKE 'reminder.%' AND (NEW.value = '' OR NEW.value GLOB '*[^0-9]*' OR CAST(NEW.value AS INTEGER) <= 0)
BEGIN SELECT RAISE(ABORT, 'reminder thresholds must be positive whole minutes'); END;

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
