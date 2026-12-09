#!/usr/bin/env python3
"""Proves the backup/restore design (VACUUM INTO + verify + safe restore) on real SQLite in WAL mode."""
import glob, hashlib, os, shutil, sqlite3, sys, tempfile, threading, time

fails = 0
def check(name, ok):
    global fails
    print(("PASS " if ok else "FAIL ") + name); fails += 0 if ok else 1

tmp = tempfile.mkdtemp()
db = os.path.join(tmp, "pos.db")

def open_db(path, **kw):
    c = sqlite3.connect(path, isolation_level=None, **kw)
    c.execute("PRAGMA foreign_keys=ON"); c.execute("PRAGMA busy_timeout=5000")
    return c

def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()

def seal(path):
    """Write the checksum sidecar next to a finished backup."""
    open(path + ".sha256", "w").write(sha(path))

def verify(path):
    if os.path.exists(path + ".sha256") and open(path + ".sha256").read().strip() != sha(path):
        return False
    try:
        c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        ok = c.execute("PRAGMA integrity_check").fetchone()[0] == "ok" \
             and c.execute("PRAGMA foreign_key_check").fetchall() == [] \
             and c.execute("SELECT count(*) FROM schema_migrations").fetchone()[0] > 0
        c.close(); return ok
    except sqlite3.DatabaseError:
        return False

# build an app database through the real migrations
w = open_db(db); w.execute("PRAGMA journal_mode=WAL"); w.execute("PRAGMA wal_autocheckpoint=0")  # keep data in the WAL
w.execute("CREATE TABLE schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT)")
for f in sorted(glob.glob("migrations/*.sql")):
    w.executescript(open(f).read()); w.execute("INSERT INTO schema_migrations (version) VALUES (?)", (os.path.basename(f),))
w.execute("INSERT INTO devices (id,name) VALUES ('d1','Kasir')")
for i in range(50):
    w.execute("INSERT INTO orders (id,queue_period,queue_number,device_id,idempotency_key) VALUES (?, 'p', ?, 'd1', ?)", (f"o{i}", i+1, f"k{i}"))
n_committed = w.execute("SELECT count(*) FROM orders").fetchone()[0]
check("setup: WAL file holds committed data", os.path.exists(db + "-wal") and os.path.getsize(db + "-wal") > 0)

# 1. why a raw copy is wrong
raw = os.path.join(tmp, "raw.db"); shutil.copy(db, raw)
try:
    raw_count = sqlite3.connect(raw).execute("SELECT count(*) FROM orders").fetchone()[0]
except sqlite3.DatabaseError:
    raw_count = -1
check("raw copy of the .db file alone LOSES committed data (why it is forbidden)", raw_count != n_committed)

# 2. uncommitted work from another connection must not leak into a backup
other = open_db(db); other.execute("BEGIN"); other.execute("INSERT INTO orders (id,queue_period,queue_number,device_id,idempotency_key) VALUES ('ghost','p',999,'d1','kghost')")
bk = os.path.join(tmp, "backup1.db")
reader = open_db(db); reader.execute("VACUUM INTO ?", (bk,)); seal(bk)
check("VACUUM INTO (bound parameter) creates a backup while the DB is active", os.path.exists(bk))
bc = sqlite3.connect(bk)
check("backup contains every committed row", bc.execute("SELECT count(*) FROM orders").fetchone()[0] == n_committed)
check("backup excludes uncommitted data", bc.execute("SELECT count(*) FROM orders WHERE id='ghost'").fetchone()[0] == 0)
check("backup is a standalone file (no -wal/-shm needed)", not os.path.exists(bk + "-wal"))
check("backup passes integrity + foreign key + migration checks", verify(bk))
src_objs = reader.execute("SELECT count(*) FROM sqlite_master WHERE type IN ('table','view','trigger','index')").fetchone()[0]
check("backup keeps all tables, views, triggers and indexes", bc.execute("SELECT count(*) FROM sqlite_master WHERE type IN ('table','view','trigger','index')").fetchone()[0] == src_objs)
try:
    reader.execute("VACUUM INTO ?", (bk,)); overwrote = True
except sqlite3.DatabaseError:
    overwrote = False
check("backup never overwrites an existing backup file", not overwrote)
other.execute("ROLLBACK"); bc.close()

# 3. consistent snapshots while another thread keeps writing
stop = False; errors = []
def writer():
    c = open_db(db); i = 1000
    while not stop:
        try:
            c.execute("BEGIN IMMEDIATE")
            c.execute("INSERT INTO orders (id,queue_period,queue_number,device_id,idempotency_key) VALUES (?, 'q', ?, 'd1', ?)", (f"w{i}", i, f"kw{i}"))
            c.execute("COMMIT"); i += 1
        except sqlite3.DatabaseError as e:
            errors.append(str(e)); 
            try: c.execute("ROLLBACK")
            except sqlite3.DatabaseError: pass
t = threading.Thread(target=writer); t.start()
counts, ok_all = [], True
for k in range(5):
    p = os.path.join(tmp, f"live{k}.db"); reader.execute("VACUUM INTO ?", (p,))
    ok_all &= verify(p); counts.append(sqlite3.connect(p).execute("SELECT count(*) FROM orders").fetchone()[0]); time.sleep(0.05)
stop = True; t.join()
check("5 backups taken during live writes all pass integrity/FK checks", ok_all)
check("snapshots never go backwards (consistent point-in-time)", counts == sorted(counts))
check("writer was not broken by backups", errors == [])

# 4. restore flow
safety_n = [0]
def restore(dbpath, backup, safety_dir):
    if not verify(backup): return "refused: invalid backup"
    safety_n[0] += 1; safety = os.path.join(safety_dir, f"safety{safety_n[0]}.db")
    open_db(dbpath).execute("VACUUM INTO ?", (safety,))          # consistent snapshot of the current DB
    tmpf = dbpath + ".restore.tmp"; shutil.copyfile(backup, tmpf)
    with open(tmpf, "rb") as f: os.fsync(f.fileno())
    for ext in ("-wal", "-shm"):
        if os.path.exists(dbpath + ext): os.remove(dbpath + ext)
    os.replace(tmpf, dbpath)
    if not verify(dbpath):
        shutil.copyfile(safety, dbpath); return "rolled back: restored DB failed verification"
    return "ok"

reader.close(); w.close(); other.close()
rdb = os.path.join(tmp, "live.db"); shutil.copy(bk, rdb)
c = open_db(rdb); c.execute("PRAGMA journal_mode=WAL")
c.execute("INSERT INTO orders (id,queue_period,queue_number,device_id,idempotency_key) VALUES ('later','p',500,'d1','klater')"); c.close()
os.makedirs(os.path.join(tmp, "safe")); 
res = restore(rdb, bk, os.path.join(tmp, "safe"))
check("restore from a valid backup succeeds", res == "ok")
c = sqlite3.connect(rdb)
check("restored DB equals the backup (post-backup row is gone)", c.execute("SELECT count(*) FROM orders").fetchone()[0] == n_committed
      and c.execute("SELECT count(*) FROM orders WHERE id='later'").fetchone()[0] == 0)
check("stale -wal/-shm are removed so old data cannot resurface", not os.path.exists(rdb + "-wal") and not os.path.exists(rdb + "-shm"))
sc = sqlite3.connect(os.path.join(tmp, "safe", "safety1.db"))
check("a safety snapshot of the pre-restore data was kept (contains the 'later' row)", sc.execute("SELECT count(*) FROM orders WHERE id='later'").fetchone()[0] == 1)
c.close(); sc.close()

bad = os.path.join(tmp, "bad.db"); shutil.copy(bk, bad); shutil.copy(bk + ".sha256", bad + ".sha256")
size = os.path.getsize(bad)
with open(bad, "r+b") as f:                      # destroy whole b-tree pages 3..6 (page size 4096)
    f.seek(2 * 4096); f.write(os.urandom(4 * 4096))
check("structurally corrupted backup (damaged pages) is detected", not verify(bad))

sneaky = os.path.join(tmp, "sneaky.db"); shutil.copy(bk, sneaky)
data = open(sneaky, "rb").read(); assert b"Kasir" in data
open(sneaky, "wb").write(data.replace(b"Kasir", b"Kasar", 1))      # silent change in a non-indexed column
only_structure = sqlite3.connect(sneaky).execute("PRAGMA integrity_check").fetchone()[0] == "ok"
shutil.copy(bk + ".sha256", sneaky + ".sha256")
check("a silent value change PASSES SQLite's integrity check (known limit)", only_structure)
check("...but the SHA-256 sidecar catches it", not verify(sneaky))
before = open(rdb, "rb").read()
check("restore from a corrupted backup is refused", restore(rdb, bad, os.path.join(tmp, "safe")).startswith("refused"))
check("refused restore leaves the live database byte-identical", open(rdb, "rb").read() == before)
trunc = os.path.join(tmp, "trunc.db"); open(trunc, "wb").write(open(bk, "rb").read()[:3000])
check("truncated backup is detected", not verify(trunc))
empty = os.path.join(tmp, "empty.db"); open(empty, "wb").close()
check("empty/non-SQLite file is rejected", not verify(empty))
shutil.rmtree(tmp)
sys.exit(1 if fails else 0)
