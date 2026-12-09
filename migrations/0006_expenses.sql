-- M8 expenses and personal withdrawals.
-- OPERATIONAL expenses reduce profit; PERSONAL_WITHDRAWAL reduces cash only (never profit).
-- Third-party settlements are NOT stored here (M7); they are never expenses.
-- Records are immutable. A mistake is corrected by a REVERSAL record (references the original)
-- followed by a new correct entry. Net effect = SUM(signed_amount) in expense_effective.

CREATE TABLE expense_categories (
  id         TEXT PRIMARY KEY,
  name       TEXT NOT NULL CHECK (length(trim(name)) > 0),
  active     INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
  sort_order INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE UNIQUE INDEX ux_expense_categories_name ON expense_categories (name COLLATE NOCASE);

CREATE TABLE expenses (
  id                  TEXT PRIMARY KEY,
  kind                TEXT NOT NULL CHECK (kind IN ('OPERATIONAL','PERSONAL_WITHDRAWAL')),
  entry_type          TEXT NOT NULL DEFAULT 'ORIGINAL' CHECK (entry_type IN ('ORIGINAL','REVERSAL')),
  reverses_expense_id TEXT REFERENCES expenses(id),
  amount              INTEGER NOT NULL CHECK (amount > 0),
  category_id         TEXT REFERENCES expense_categories(id),
  method_id           TEXT NOT NULL REFERENCES payment_methods(id),
  occurred_at         TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  note                TEXT,
  device_id           TEXT NOT NULL REFERENCES devices(id),
  idempotency_key     TEXT NOT NULL UNIQUE,
  created_at          TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  CHECK ((entry_type = 'ORIGINAL' AND reverses_expense_id IS NULL)
      OR (entry_type = 'REVERSAL' AND reverses_expense_id IS NOT NULL))
);
CREATE INDEX ix_expenses_occurred ON expenses (occurred_at);
CREATE INDEX ix_expenses_kind ON expenses (kind, occurred_at);
-- An original can be reversed at most once.
CREATE UNIQUE INDEX ux_expenses_one_reversal ON expenses (reverses_expense_id);

-- Optional photo evidence (files live on disk; this row is the metadata). Append-only.
CREATE TABLE expense_photos (
  id         TEXT PRIMARY KEY,
  expense_id TEXT NOT NULL REFERENCES expenses(id),
  file_path  TEXT NOT NULL CHECK (length(file_path) > 0),
  mime_type  TEXT,
  device_id  TEXT NOT NULL REFERENCES devices(id),
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX ix_expense_photos_expense ON expense_photos (expense_id);

CREATE TRIGGER trg_expenses_no_update BEFORE UPDATE ON expenses
BEGIN SELECT RAISE(ABORT, 'expenses are immutable; record a reversal and a new entry'); END;
CREATE TRIGGER trg_expenses_no_delete BEFORE DELETE ON expenses
BEGIN SELECT RAISE(ABORT, 'expenses are never deleted'); END;
CREATE TRIGGER trg_expense_photos_no_update BEFORE UPDATE ON expense_photos
BEGIN SELECT RAISE(ABORT, 'expense photos are append-only'); END;
CREATE TRIGGER trg_expense_photos_no_delete BEFORE DELETE ON expense_photos
BEGIN SELECT RAISE(ABORT, 'expense photos are append-only'); END;

-- A reversal must mirror its original exactly and cannot target another reversal.
CREATE TRIGGER trg_expenses_reversal_mirrors BEFORE INSERT ON expenses
WHEN NEW.entry_type = 'REVERSAL'
 AND EXISTS (SELECT 1 FROM expenses o WHERE o.id = NEW.reverses_expense_id
             AND (o.entry_type <> 'ORIGINAL' OR o.kind <> NEW.kind OR o.amount <> NEW.amount
                  OR o.method_id <> NEW.method_id OR COALESCE(o.category_id,'') <> COALESCE(NEW.category_id,'')))
BEGIN SELECT RAISE(ABORT, 'a reversal must mirror an original expense (kind, amount, method, category)'); END;

-- Signed view: originals count +amount, reversals -amount.
-- Profit uses only kind = OPERATIONAL. Cash out uses both kinds. Never mix them.
CREATE VIEW expense_effective AS
SELECT id, kind, entry_type, reverses_expense_id, category_id, method_id, occurred_at, device_id,
       CASE WHEN entry_type = 'REVERSAL' THEN -amount ELSE amount END AS signed_amount
FROM expenses;

-- Seed (provisional; editable). Names come from the examples in the project context.
INSERT INTO expense_categories (id, name, sort_order) VALUES
 (lower(hex(randomblob(4))||'-'||hex(randomblob(2))||'-4'||substr(hex(randomblob(2)),2)||'-'||substr('89ab',abs(random())%4+1,1)||substr(hex(randomblob(2)),2)||'-'||hex(randomblob(6))), 'Gas', 1),
 (lower(hex(randomblob(4))||'-'||hex(randomblob(2))||'-4'||substr(hex(randomblob(2)),2)||'-'||substr('89ab',abs(random())%4+1,1)||substr(hex(randomblob(2)),2)||'-'||hex(randomblob(6))), 'Electricity', 2),
 (lower(hex(randomblob(4))||'-'||hex(randomblob(2))||'-4'||substr(hex(randomblob(2)),2)||'-'||substr('89ab',abs(random())%4+1,1)||substr(hex(randomblob(2)),2)||'-'||hex(randomblob(6))), 'Transportation', 3),
 (lower(hex(randomblob(4))||'-'||hex(randomblob(2))||'-4'||substr(hex(randomblob(2)),2)||'-'||substr('89ab',abs(random())%4+1,1)||substr(hex(randomblob(2)),2)||'-'||hex(randomblob(6))), 'Other', 4);
