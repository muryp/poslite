-- Safe defaults (owner: "use safe defaults, do not invent requirements"). All are settings the owner can change.
-- queue.period_mode  DAILY  = a new queue period (numbering restarts at 1) each local calendar day
--                    MANUAL = the owner starts a new period; numbers never repeat inside a period
-- reminders          minutes; nothing is ever changed automatically by a reminder
-- backup.*           grandfather-father-son style retention; see docs/DECISIONS.md section Q

INSERT INTO settings (key, value) VALUES
 ('business.timezone',            'Asia/Jakarta'),
 ('queue.period_mode',            'DAILY'),
 ('reminder.uncollected_minutes', '60'),
 ('reminder.unpaid_minutes',      '120'),
 ('reminder.partial_minutes',     '120'),
 ('backup.auto_enabled',          '1'),
 ('backup.auto_time',             '23:00'),
 ('backup.retention_daily',       '14'),
 ('backup.retention_weekly',      '8'),
 ('backup.retention_monthly',     '12'),
 ('backup.min_keep',              '3'),
 ('backup.drive_enabled',         '0');

-- Validation for the new setting keys (insert and update).
CREATE TRIGGER trg_settings_backup_numbers_ins BEFORE INSERT ON settings
WHEN NEW.key IN ('backup.retention_daily','backup.retention_weekly','backup.retention_monthly','backup.min_keep')
 AND (NEW.value = '' OR NEW.value GLOB '*[^0-9]*' OR CAST(NEW.value AS INTEGER) <= 0)
BEGIN SELECT RAISE(ABORT, 'backup retention values must be positive whole numbers'); END;
CREATE TRIGGER trg_settings_backup_numbers_upd BEFORE UPDATE ON settings
WHEN NEW.key IN ('backup.retention_daily','backup.retention_weekly','backup.retention_monthly','backup.min_keep')
 AND (NEW.value = '' OR NEW.value GLOB '*[^0-9]*' OR CAST(NEW.value AS INTEGER) <= 0)
BEGIN SELECT RAISE(ABORT, 'backup retention values must be positive whole numbers'); END;

CREATE TRIGGER trg_settings_flags_ins BEFORE INSERT ON settings
WHEN NEW.key IN ('backup.auto_enabled','backup.drive_enabled') AND NEW.value NOT IN ('0','1')
BEGIN SELECT RAISE(ABORT, 'flag settings must be 0 or 1'); END;
CREATE TRIGGER trg_settings_flags_upd BEFORE UPDATE ON settings
WHEN NEW.key IN ('backup.auto_enabled','backup.drive_enabled') AND NEW.value NOT IN ('0','1')
BEGIN SELECT RAISE(ABORT, 'flag settings must be 0 or 1'); END;

CREATE TRIGGER trg_settings_time_ins BEFORE INSERT ON settings
WHEN NEW.key = 'backup.auto_time' AND (NEW.value NOT GLOB '[0-2][0-9]:[0-5][0-9]' OR CAST(substr(NEW.value,1,2) AS INTEGER) > 23)
BEGIN SELECT RAISE(ABORT, 'backup.auto_time must be HH:MM (00:00-23:59)'); END;
CREATE TRIGGER trg_settings_time_upd BEFORE UPDATE ON settings
WHEN NEW.key = 'backup.auto_time' AND (NEW.value NOT GLOB '[0-2][0-9]:[0-5][0-9]' OR CAST(substr(NEW.value,1,2) AS INTEGER) > 23)
BEGIN SELECT RAISE(ABORT, 'backup.auto_time must be HH:MM (00:00-23:59)'); END;

CREATE TRIGGER trg_settings_queue_mode_ins BEFORE INSERT ON settings
WHEN NEW.key = 'queue.period_mode' AND NEW.value NOT IN ('DAILY','MANUAL')
BEGIN SELECT RAISE(ABORT, 'queue.period_mode must be DAILY or MANUAL'); END;
CREATE TRIGGER trg_settings_queue_mode_upd BEFORE UPDATE ON settings
WHEN NEW.key = 'queue.period_mode' AND NEW.value NOT IN ('DAILY','MANUAL')
BEGIN SELECT RAISE(ABORT, 'queue.period_mode must be DAILY or MANUAL'); END;

-- Online customer fields are CONFIGURABLE (owner decision). Nothing is forced:
-- the three seeded fields are optional and can be renamed, disabled, made required, or replaced.
CREATE TABLE online_customer_fields (
  id         TEXT PRIMARY KEY,
  field_key  TEXT NOT NULL CHECK (field_key GLOB '[a-z]*' AND field_key NOT GLOB '*[^a-z0-9_]*'),
  label      TEXT NOT NULL CHECK (length(trim(label)) > 0),
  field_type TEXT NOT NULL DEFAULT 'TEXT' CHECK (field_type IN ('TEXT','PHONE','MULTILINE')),
  required   INTEGER NOT NULL DEFAULT 0 CHECK (required IN (0, 1)),
  active     INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
  sort_order INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE UNIQUE INDEX ux_online_customer_fields_key ON online_customer_fields (field_key);

INSERT INTO online_customer_fields (id, field_key, label, field_type, required, sort_order) VALUES
 (lower(hex(randomblob(4))||'-'||hex(randomblob(2))||'-4'||substr(hex(randomblob(2)),2)||'-'||substr('89ab',abs(random())%4+1,1)||substr(hex(randomblob(2)),2)||'-'||hex(randomblob(6))), 'name',     'Name',            'TEXT',      0, 1),
 (lower(hex(randomblob(4))||'-'||hex(randomblob(2))||'-4'||substr(hex(randomblob(2)),2)||'-'||substr('89ab',abs(random())%4+1,1)||substr(hex(randomblob(2)),2)||'-'||hex(randomblob(6))), 'whatsapp', 'WhatsApp number', 'PHONE',     0, 2),
 (lower(hex(randomblob(4))||'-'||hex(randomblob(2))||'-4'||substr(hex(randomblob(2)),2)||'-'||substr('89ab',abs(random())%4+1,1)||substr(hex(randomblob(2)),2)||'-'||hex(randomblob(6))), 'address',  'Address',         'MULTILINE', 0, 3);
