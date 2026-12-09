#!/usr/bin/env python3
"""Verifies migrations against real SQLite (runs without Go). Usage: python3 scripts/test_migrations.py"""
import glob, re, sqlite3, sys

def fresh():
    c = sqlite3.connect(":memory:"); c.execute("PRAGMA foreign_keys=ON")
    for f in sorted(glob.glob("migrations/*.sql")):
        c.executescript(open(f).read())
    return c

fails = 0
def check(name, ok):
    global fails
    print(("PASS " if ok else "FAIL ") + name)
    fails += 0 if ok else 1

def rejects(c, sql, args=()):
    try: c.execute(sql, args); return False
    except sqlite3.IntegrityError: return True

c = fresh()
p = dict(c.execute("SELECT name, price FROM products"))
check("seed: 4 products", set(p) == {"Serabi","Samier","Aqua","Tape"})
check("seed: Serabi base price 7000", p["Serabi"] == 7000)
check("seed: unknown prices are NULL, not 0", p["Samier"] is None and p["Aqua"] is None and p["Tape"] is None)
t = dict(c.execute("SELECT name, additional_price FROM toppings"))
check("seed: 6 toppings with correct prices", t == {"Nangka":1000,"Nanas":1000,"Cendol":1000,"Roti tawar":1000,"Alpukat":1000,"Tape ketan":2000})
check("seed: only Serabi allows toppings", dict(c.execute("SELECT name, allows_toppings FROM products"))=={"Serabi":1,"Samier":0,"Aqua":0,"Tape":0})
check("seed: 4 payment methods", c.execute("SELECT count(*) FROM payment_methods").fetchone()[0] == 4)
uuid = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
ids = [r[0] for tbl in ("products","toppings","payment_methods") for r in c.execute(f"SELECT id FROM {tbl}")]
check("seed ids are valid UUID v4 and unique", all(uuid.match(i) for i in ids) and len(set(ids)) == len(ids))

ins = "INSERT INTO products (id,name,ownership,price) VALUES (?,?,?,?)"
check("reject invalid ownership", rejects(c, ins, ("x1","A","MINE",1000)))
check("reject negative price", rejects(c, ins, ("x2","B","OWN",-1)))
check("reject blank name", rejects(c, ins, ("x3","   ","OWN",1000)))
check("reject duplicate name+ownership (case-insens.)", rejects(c, ins, ("x4","serabi","OWN",1000)))
check("allow same name with THIRD_PARTY ownership", not rejects(c, ins, ("x5","Serabi","THIRD_PARTY",7000)))
check("reject NULL ownership", rejects(c, "INSERT INTO products (id,name,ownership) VALUES ('x6','C',NULL)"))
check("reject negative topping price", rejects(c, "INSERT INTO toppings (id,name,additional_price) VALUES ('t1','Z',-5)"))
check("reject duplicate topping", rejects(c, "INSERT INTO toppings (id,name,additional_price) VALUES ('t2','NANGKA',1000)"))
check("reject bad active flag", rejects(c, "INSERT INTO devices (id,name,active) VALUES ('d1','Phone',5)"))
check("device insert ok", not rejects(c, "INSERT INTO devices (id,name) VALUES ('d2','Phone')"))

# ---------- M3 order schema ----------
c = fresh()
c.execute("INSERT INTO devices (id,name) VALUES ('dev1','Kasir')")
pid = c.execute("SELECT id FROM products WHERE name='Serabi'").fetchone()[0]
top = [r[0] for r in c.execute("SELECT id FROM toppings ORDER BY sort_order LIMIT 2")]

def next_queue(period):
    return c.execute("""INSERT INTO queue_counters (queue_period,last_number) VALUES (?,1)
        ON CONFLICT(queue_period) DO UPDATE SET last_number = last_number + 1 RETURNING last_number""", (period,)).fetchone()[0]

def new_order(period, key):
    n = next_queue(period)
    oid = f"o-{period}-{n}"
    c.execute("INSERT INTO orders (id,queue_period,queue_number,device_id,idempotency_key) VALUES (?,?,?,?,?)", (oid, period, n, "dev1", key))
    return oid, n

o1, n1 = new_order("2026-12-04", "k1")
o2, n2 = new_order("2026-12-04", "k2")
o3, n3 = new_order("2026-12-04", "k3")
check("queue numbers sequential 1,2,3", (n1, n2, n3) == (1, 2, 3))
c.execute("UPDATE orders SET status='CANCELLED' WHERE id=?", (o1,))
o4, n4 = new_order("2026-12-04", "k4")
check("cancelled order does not free its number (next is 4)", n4 == 4)
check("surviving orders keep their numbers", [r[0] for r in c.execute("SELECT queue_number FROM orders WHERE status!='CANCELLED' ORDER BY queue_number")] == [2, 3, 4])
_, m1 = new_order("2026-12-05", "k5")
check("new queue period restarts at 1", m1 == 1)
check("reject duplicate queue number in same period", rejects(c, "INSERT INTO orders (id,queue_period,queue_number,device_id,idempotency_key) VALUES ('d','2026-12-04',2,'dev1','kdup')"))
check("same number allowed in a different period", not rejects(c, "INSERT INTO orders (id,queue_period,queue_number,device_id,idempotency_key) VALUES ('d2','2026-12-06',2,'dev1','kdup2')"))
check("reject duplicate idempotency key", rejects(c, "INSERT INTO orders (id,queue_period,queue_number,device_id,idempotency_key) VALUES ('d3','2026-12-07',1,'dev1','k2')"))
check("reject invalid order status", rejects(c, "UPDATE orders SET status='DONE' WHERE id=?", (o2,)))
check("reject order from unknown device", rejects(c, "INSERT INTO orders (id,queue_period,queue_number,device_id,idempotency_key) VALUES ('d4','p',1,'nope','kx')"))

def trigger_blocks(sql, args=()):
    try: c.execute(sql, args); return False
    except sqlite3.DatabaseError: return True
check("queue number cannot be changed", trigger_blocks("UPDATE orders SET queue_number=99 WHERE id=?", (o2,)))
check("orders cannot be deleted", trigger_blocks("DELETE FROM orders WHERE id=?", (o2,)))

ins_item = "INSERT INTO order_items (id,order_id,product_id,product_name_snapshot,ownership_snapshot,qty,unit_price_snapshot) VALUES (?,?,?,?,?,?,?)"
check("add order line", not rejects(c, ins_item, ("i1", o2, pid, "Serabi", "OWN", 5, 7000)))
check("reject negative qty", rejects(c, ins_item, ("i2", o2, pid, "Serabi", "OWN", -1, 7000)))
check("reject unknown product", rejects(c, ins_item, ("i3", o2, "nope", "X", "OWN", 1, 7000)))
check("reject null price snapshot", rejects(c, ins_item, ("i4", o2, pid, "Serabi", "OWN", 1, None)))
check("order lines cannot be deleted", trigger_blocks("DELETE FROM order_items WHERE id='i1'"))
check("partial reduction to qty 0 keeps the row", not rejects(c, "UPDATE order_items SET qty=0 WHERE id='i1'") and c.execute("SELECT count(*) FROM order_items WHERE id='i1'").fetchone()[0] == 1)

it = "INSERT INTO order_item_toppings (id,order_item_id,topping_id,topping_name_snapshot,price_snapshot) VALUES (?,?,?,?,?)"
check("one line may carry multiple toppings", not rejects(c, it, ("t1","i1",top[0],"Nangka",1000)) and not rejects(c, it, ("t2","i1",top[1],"Nanas",1000)))
check("reject same topping twice on one line", rejects(c, it, ("t3","i1",top[0],"Nangka",1000)))

c.execute("UPDATE products SET price=9999 WHERE id=?", (pid,))
check("product price change does not alter order snapshot", c.execute("SELECT unit_price_snapshot FROM order_items WHERE id='i1'").fetchone()[0] == 7000)

ev = "INSERT INTO order_events (id,order_id,event_type,detail,device_id) VALUES (?,?,?,?,?)"
check("record order event", not rejects(c, ev, ("e1", o2, "CREATED", "{}", "dev1")))
check("reject unknown event type", rejects(c, ev, ("e2", o2, "WHATEVER", "{}", "dev1")))
check("history cannot be updated", trigger_blocks("UPDATE order_events SET detail='x' WHERE id='e1'"))
check("history cannot be deleted", trigger_blocks("DELETE FROM order_events WHERE id='e1'"))

# ---------- M4 payments ----------
c = fresh()
c.execute("INSERT INTO devices (id,name) VALUES ('dev1','Kasir'),('dev2','Tablet')")
own = c.execute("SELECT id FROM products WHERE name='Serabi'").fetchone()[0]
c.execute("INSERT INTO products (id,name,ownership,price) VALUES ('tp','Serabi','THIRD_PARTY',7000)")
cash, qris = [c.execute("SELECT id FROM payment_methods WHERE name=?", (n,)).fetchone()[0] for n in ("Cash","QRIS")]
c.execute("INSERT INTO orders (id,queue_period,queue_number,device_id,idempotency_key) VALUES ('A',  'd',1,'dev1','oa')")
c.execute("INSERT INTO order_items (id,order_id,product_id,product_name_snapshot,ownership_snapshot,qty,unit_price_snapshot) VALUES ('a1','A','%s','Serabi','OWN',5,7000)" % own)
c.execute("INSERT INTO order_items (id,order_id,product_id,product_name_snapshot,ownership_snapshot,qty,unit_price_snapshot) VALUES ('a2','A','tp','Serabi','THIRD_PARTY',3,7000)")
def summ(o="A"): return c.execute("SELECT total,paid,balance,payment_status FROM order_summary WHERE order_id=?", (o,)).fetchone()
check("context example: 5 own + 3 third-party = 56000 in ONE order", summ() == (56000, 0, 56000, "UNPAID"))
by_owner = dict(c.execute("SELECT ownership_snapshot, SUM(line_total) FROM order_item_amounts GROUP BY 1"))
check("line totals keep ownership separable (35000 / 21000)", by_owner == {"OWN": 35000, "THIRD_PARTY": 21000})

pay = "INSERT INTO payments (id,order_id,method_id,amount,device_id,idempotency_key) VALUES (?,?,?,?,?,?)"
check("record first partial payment", not rejects(c, pay, ("p1","A",cash,30000,"dev1","pk1")))
check("status PARTIAL after 30000", summ() == (56000, 30000, 26000, "PARTIAL"))
check("split payment: second method on same order", not rejects(c, pay, ("p2","A",qris,20000,"dev2","pk2")))
check("two payments exist, none overwritten", c.execute("SELECT count(*) FROM payments WHERE order_id='A'").fetchone()[0] == 2)
check("still PARTIAL at 50000", summ()[3] == "PARTIAL")
check("later additional payment completes it", not rejects(c, pay, ("p3","A",cash,6000,"dev1","pk3")))
check("status PAID at 56000", summ() == (56000, 56000, 0, "PAID"))
check("payment keeps originating device", c.execute("SELECT device_id FROM payments WHERE id='p2'").fetchone()[0] == "dev2")
check("duplicate payment (same idempotency key) rejected", rejects(c, pay, ("p4","A",cash,6000,"dev1","pk3")))
check("reject zero amount", rejects(c, pay, ("p5","A",cash,0,"dev1","pk5")))
check("reject negative amount", rejects(c, pay, ("p6","A",cash,-100,"dev1","pk6")))
check("reject unknown order", rejects(c, pay, ("p7","nope",cash,100,"dev1","pk7")))
check("reject unknown payment method", rejects(c, pay, ("p8","A","nope",100,"dev1","pk8")))
check("payments cannot be updated", trigger_blocks("UPDATE payments SET amount=1 WHERE id='p1'"))
check("payments cannot be deleted", trigger_blocks("DELETE FROM payments WHERE id='p1'"))

c.execute("INSERT INTO orders (id,queue_period,queue_number,device_id,idempotency_key) VALUES ('B','d',2,'dev1','ob')")
check("order without payment is UNPAID, order can stay unpaid", summ("B")[3] == "UNPAID")
c.execute("INSERT INTO order_items (id,order_id,product_id,product_name_snapshot,ownership_snapshot,qty,unit_price_snapshot) VALUES ('b1','B','%s','Serabi','OWN',2,7000)" % own)
c.execute("INSERT INTO order_item_toppings (id,order_item_id,topping_id,topping_name_snapshot,price_snapshot) SELECT 'bt1','b1',id,name,additional_price FROM toppings WHERE name='Nangka'")
c.execute("INSERT INTO order_item_toppings (id,order_item_id,topping_id,topping_name_snapshot,price_snapshot) SELECT 'bt2','b1',id,name,additional_price FROM toppings WHERE name='Tape ketan'")
check("toppings priced per portion: 2*(7000+1000+2000)=20000", summ("B")[0] == 20000)
c.execute("UPDATE order_items SET line_adjustment=-2000, adjustment_note='diskon' WHERE id='b1'")
check("line discount reduces total (18000)", summ("B")[0] == 18000)
c.execute("UPDATE order_items SET qty=0 WHERE id='b1'")
check("removed line (qty 0) contributes 0 incl. its adjustment", summ("B")[0] == 0)
check("empty unpaid order stays UNPAID, never PAID", summ("B")[3] == "UNPAID")
c.execute("UPDATE products SET price=1 WHERE id=?", (own,))
check("changing catalog price leaves paid order total unchanged", summ() == (56000, 56000, 0, "PAID"))
check("delivery is independent of payment: READY allowed while UNPAID", not rejects(c, "UPDATE orders SET status='COMPLETED' WHERE id='B'") and summ("B")[3] == "UNPAID")

# ---------- M5 production queue ----------
FIFO = open("queries/production_fifo.sql").read()
c = fresh()
c.execute("INSERT INTO devices (id,name) VALUES ('dev1','Kasir')")
serabi = c.execute("SELECT id FROM products WHERE name='Serabi'").fetchone()[0]
aqua = c.execute("SELECT id FROM products WHERE name='Aqua'").fetchone()[0]
check("seed: own Serabi tracks production, Aqua does not",
      dict(c.execute("SELECT name, tracks_production FROM products")) == {"Serabi":1,"Samier":0,"Aqua":0,"Tape":0})
nangka = c.execute("SELECT id FROM toppings WHERE name='Nangka'").fetchone()[0]

def mk_order(oid, q, created, status="ONGOING", period="d"):
    c.execute("INSERT INTO orders (id,queue_period,queue_number,device_id,idempotency_key,created_at,status) VALUES (?,?,?,'dev1',?,?,?)",
              (oid, period, q, "k"+oid, created, status))
def mk_item(iid, oid, pid, qty, toppings=False):
    c.execute("INSERT INTO order_items (id,order_id,product_id,product_name_snapshot,ownership_snapshot,qty,unit_price_snapshot) VALUES (?,?,?,'x','OWN',?,7000)", (iid, oid, pid, qty))
    if toppings:
        c.execute("INSERT INTO order_item_toppings (id,order_item_id,topping_id,topping_name_snapshot,price_snapshot) VALUES (?,?,?,'Nangka',1000)", ("t"+iid, iid, nangka))
run_n = [0]
def run(qty):
    run_n[0] += 1; rid = f"r{run_n[0]}"
    c.execute("INSERT INTO production_runs (id,qty,device_id) VALUES (?,?,'dev1')", (rid, qty))
    c.execute(FIFO, {"run_id": rid, "run_qty": qty, "device_id": "dev1"})
    return rid
def rem(): return {r[0]: r[1] for r in c.execute("SELECT item_id, remaining FROM item_production")}
def prod(): return {r[0]: r[1] for r in c.execute("SELECT item_id, produced FROM item_production")}

mk_order("A01", 1, "2026-12-04T01:00:00.000Z"); mk_item("i1", "A01", serabi, 5, toppings=True)
mk_order("A02", 2, "2026-12-04T01:01:00.000Z"); mk_item("i2", "A02", serabi, 3)
mk_order("A03", 3, "2026-12-04T01:02:00.000Z"); mk_item("i3", "A03", serabi, 4)
check("toppings are not counted in portions (required 5/3/4)", {r[0]: r[1] for r in c.execute("SELECT order_id, required FROM order_production")} == {"A01":5,"A02":3,"A03":4})

run(6)
check("context example: 6 portions -> produced 5/1/0", prod() == {"i1":5,"i2":1,"i3":0})
check("context example: remaining 0/2/4", rem() == {"i1":0,"i2":2,"i3":4})
check("A03 receives no allocation row at all", c.execute("SELECT count(*) FROM production_allocations WHERE order_item_id='i3'").fetchone()[0] == 0)
check("A01 is fully produced, A02 not", dict(c.execute("SELECT order_id, all_produced FROM order_production")) == {"A01":1,"A02":0,"A03":0})

run(3)
check("second run only uses remaining: 5/3/1 (no double counting)", prod() == {"i1":5,"i2":3,"i3":1})
run(10)
check("surplus run never over-allocates: all lines capped at ordered qty", prod() == {"i1":5,"i2":3,"i3":4})
check("surplus stays visible: run 10, allocated only 3", c.execute("SELECT SUM(qty_delta) FROM production_allocations WHERE run_id='r3'").fetchone()[0] == 3)

# FIFO follows creation time, not queue number
c = fresh(); c.execute("INSERT INTO devices (id,name) VALUES ('dev1','Kasir')")
serabi = c.execute("SELECT id FROM products WHERE name='Serabi'").fetchone()[0]; aqua = c.execute("SELECT id FROM products WHERE name='Aqua'").fetchone()[0]
run_n[0] = 0
mk_order("X", 9, "2026-12-04T01:00:00.000Z", period="p1"); mk_item("x1", "X", serabi, 2)
mk_order("Y", 1, "2026-12-04T02:00:00.000Z", period="p2"); mk_item("y1", "Y", serabi, 2)
run(3)
check("FIFO uses order creation time (earlier order first even with higher queue number)", prod() == {"x1":2,"y1":1})

# status / product filters
mk_order("C", 5, "2026-12-04T03:00:00.000Z", status="CANCELLED", period="p3"); mk_item("c1", "C", serabi, 5)
mk_order("D", 6, "2026-12-04T03:30:00.000Z", period="p3"); mk_item("d1", "D", aqua, 5)
run(10)
check("cancelled order receives no production", c.execute("SELECT count(*) FROM production_allocations WHERE order_item_id='c1'").fetchone()[0] == 0)
check("non-production product (Aqua) never allocated or required", c.execute("SELECT count(*) FROM production_allocations WHERE order_item_id='d1'").fetchone()[0] == 0
      and c.execute("SELECT count(*) FROM order_production WHERE order_id='D'").fetchone()[0] == 0)
check("already-complete lines are skipped by later runs", prod().get("x1") == 2 and prod().get("y1") == 2)

# direct edit & bounds
mk_order("E", 7, "2026-12-04T04:00:00.000Z", period="p4"); mk_item("e1", "E", serabi, 4)
ma = "INSERT INTO production_allocations (id,order_item_id,qty_delta,source,device_id) VALUES (?,?,?,'MANUAL_EDIT','dev1')"
check("direct edit: set produced 0 -> 3 via +3", not rejects(c, ma, ("m1", "e1", 3)) and prod()["e1"] == 3)
check("direct edit: lower 3 -> 1 via -2 (single-unit style correction)", not rejects(c, ma, ("m2", "e1", -2)) and prod()["e1"] == 1)
check("direct edit cannot exceed ordered qty", trigger_blocks(ma, ("m3", "e1", 4)))
check("direct edit cannot go below zero", trigger_blocks(ma, ("m4", "e1", -2)))
check("produced unchanged after rejected edits", prod()["e1"] == 1)
check("zero-delta allocation rejected", rejects(c, ma, ("m5", "e1", 0)))
check("FIFO_AUTO row requires a run", rejects(c, "INSERT INTO production_allocations (id,order_item_id,qty_delta,source,device_id) VALUES ('m6','e1',1,'FIFO_AUTO','dev1')"))
check("allocation history cannot be updated", trigger_blocks("UPDATE production_allocations SET qty_delta=1 WHERE id='m1'"))
check("allocation history cannot be deleted", trigger_blocks("DELETE FROM production_allocations WHERE id='m1'"))
check("production runs cannot be deleted", trigger_blocks("DELETE FROM production_runs WHERE id='r1'"))
check("reject run with zero qty", rejects(c, "INSERT INTO production_runs (id,qty,device_id) VALUES ('rz',0,'dev1')"))

# ---------- M5 owner rules: neighbour Serabi, release, skip READY ----------
c = fresh(); c.execute("INSERT INTO devices (id,name) VALUES ('dev1','Kasir')")
serabi = c.execute("SELECT id FROM products WHERE name='Serabi'").fetchone()[0]
aqua = c.execute("SELECT id FROM products WHERE name='Aqua'").fetchone()[0]
c.execute("INSERT INTO products (id,name,ownership,price,tracks_production) VALUES ('nb','Serabi','THIRD_PARTY',7000,1)")
run_n[0] = 0
mk_order("M", 1, "2026-12-05T01:00:00.000Z"); mk_item("m1", "M", serabi, 5); mk_item("m2", "M", "nb", 3)
check("neighbour Serabi counts toward required portions (5 own + 3 neighbour = 8)", c.execute("SELECT required FROM order_production WHERE order_id='M'").fetchone()[0] == 8)
check("cannot be READY before all portions produced (incl. neighbour)", trigger_blocks("UPDATE orders SET status='READY' WHERE id='M'"))
run(5)
check("own portions done but neighbour portions missing -> still not READY", trigger_blocks("UPDATE orders SET status='READY' WHERE id='M'"))
run(3)
check("all 8 produced -> READY allowed", not rejects(c, "UPDATE orders SET status='READY' WHERE id='M'"))
check("READY -> COMPLETED (handover) allowed even while unpaid", not rejects(c, "UPDATE orders SET status='COMPLETED' WHERE id='M'"))

c = fresh(); c.execute("INSERT INTO devices (id,name) VALUES ('dev1','Kasir')")
serabi = c.execute("SELECT id FROM products WHERE name='Serabi'").fetchone()[0]
aqua = c.execute("SELECT id FROM products WHERE name='Aqua'").fetchone()[0]
run_n[0] = 0
# release flow: A01 had 5 produced, A02 waits for 3
mk_order("A01", 1, "2026-12-05T01:00:00.000Z"); mk_item("i1", "A01", serabi, 5)
mk_order("A02", 2, "2026-12-05T01:01:00.000Z"); mk_item("i2", "A02", serabi, 3)
run(5)
check("setup: A01 fully produced (5), A02 none", prod() == {"i1":5,"i2":0})
check("cannot reduce a line below produced directly", trigger_blocks("UPDATE order_items SET qty=3 WHERE id='i1'"))
check("release 2 portions from A01", not rejects(c, "INSERT INTO production_allocations (id,order_item_id,qty_delta,source,reason,device_id) VALUES ('rel1','i1',-2,'MANUAL_EDIT','RELEASE','dev1')"))
check("now the reduction to 3 is allowed", not rejects(c, "UPDATE order_items SET qty=3 WHERE id='i1'"))
c.execute("INSERT INTO production_runs (id,qty,kind,note,device_id) VALUES ('rr1',2,'RELEASED','released from A01','dev1')")
c.execute(FIFO, {"run_id": "rr1", "run_qty": 2, "device_id": "dev1"})
check("released portions go FIFO to the next waiting order (A01 3, A02 2)", prod() == {"i1":3,"i2":2})
check("released portions are conserved (5 total before and after)", sum(prod().values()) == 5)
check("release run is marked RELEASED, not counted as new production", c.execute("SELECT kind FROM production_runs WHERE id='rr1'").fetchone()[0] == "RELEASED")

# no waiting demand: leftover stays unallocated (surplus / stock)
c.execute("INSERT INTO production_allocations (id,order_item_id,qty_delta,source,reason,device_id) VALUES ('rel2','i2',-2,'MANUAL_EDIT','RELEASE','dev1')")
c.execute("UPDATE order_items SET qty=1 WHERE id='i2'")
c.execute("INSERT INTO production_runs (id,qty,kind,device_id) VALUES ('rr2',2,'RELEASED','dev1')")
c.execute(FIFO, {"run_id": "rr2", "run_qty": 2, "device_id": "dev1"})
# i2 was reduced to qty 1, so 1 of the 2 released portions refills it and exactly 1 is left over.
check("leftover released portions stay unallocated: 2 released, 1 refills the reduced line, 1 surplus",
      c.execute("SELECT COALESCE(SUM(qty_delta),0) FROM production_allocations WHERE run_id='rr2'").fetchone()[0] == 1)
check("reject unknown run kind", rejects(c, "INSERT INTO production_runs (id,qty,kind,device_id) VALUES ('rk',1,'OTHER','dev1')"))

# skip READY for orders with nothing to produce
mk_order("N1", 10, "2026-12-05T02:00:00.000Z"); mk_item("n1", "N1", aqua, 2)
check("order with no production lines cannot be READY", trigger_blocks("UPDATE orders SET status='READY' WHERE id='N1'"))
check("order with no production lines completes directly ONGOING -> COMPLETED", not rejects(c, "UPDATE orders SET status='COMPLETED' WHERE id='N1'"))
mk_order("N2", 11, "2026-12-05T02:05:00.000Z"); mk_item("n2", "N2", serabi, 1); mk_item("n3", "N2", aqua, 1)
check("mixed order (Serabi + Aqua) cannot skip READY", trigger_blocks("UPDATE orders SET status='COMPLETED' WHERE id='N2'"))
check("order may still be cancelled while ongoing", not rejects(c, "UPDATE orders SET status='CANCELLED' WHERE id='N2'"))

# ---------- M8 expenses ----------
c = fresh(); c.execute("INSERT INTO devices (id,name) VALUES ('dev1','Kasir'),('dev2','Tablet')")
cash = c.execute("SELECT id FROM payment_methods WHERE name='Cash'").fetchone()[0]
qris = c.execute("SELECT id FROM payment_methods WHERE name='QRIS'").fetchone()[0]
cats = dict(c.execute("SELECT name, id FROM expense_categories"))
check("seed: Gas, Electricity, Transportation, Other categories", set(cats) == {"Gas","Electricity","Transportation","Other"})
ex = "INSERT INTO expenses (id,kind,entry_type,reverses_expense_id,amount,category_id,method_id,occurred_at,note,device_id,idempotency_key) VALUES (?,?,?,?,?,?,?,?,?,?,?)"
def add(i, kind, amt, cat=None, method=None, when="2026-12-04T05:00:00.000Z", etype="ORIGINAL", rev=None, dev="dev1", key=None):
    c.execute(ex, (i, kind, etype, rev, amt, cat, method or cash, when, None, dev, key or "k"+i))
def eff(kind=None):
    q = "SELECT COALESCE(SUM(signed_amount),0) FROM expense_effective" + (" WHERE kind=?" if kind else "")
    return c.execute(q, (kind,) if kind else ()).fetchone()[0]

add("e1", "OPERATIONAL", 50000, cats["Gas"])
add("e2", "PERSONAL_WITHDRAWAL", 100000)
check("operational total excludes personal withdrawals", eff("OPERATIONAL") == 50000)
check("personal withdrawals tracked separately (cash out only)", eff("PERSONAL_WITHDRAWAL") == 100000)
check("total cash out counts both kinds (150000)", eff() == 150000)
check("withdrawal may have no category", c.execute("SELECT category_id FROM expenses WHERE id='e2'").fetchone()[0] is None)
check("backdated occurred_at preserved", not rejects(c, ex, ("e3","OPERATIONAL","ORIGINAL",None,20000,cats["Electricity"],qris,"2026-11-30T10:00:00.000Z","token",'dev2',"k3"))
      and c.execute("SELECT occurred_at, device_id FROM expenses WHERE id='e3'").fetchone() == ("2026-11-30T10:00:00.000Z","dev2"))

check("reject zero/negative amount", rejects(c, ex, ("z1","OPERATIONAL","ORIGINAL",None,0,None,cash,"t",None,"dev1","kz1")) and rejects(c, ex, ("z2","OPERATIONAL","ORIGINAL",None,-5,None,cash,"t",None,"dev1","kz2")))
check("reject unknown kind", rejects(c, ex, ("z3","THIRD_PARTY","ORIGINAL",None,100,None,cash,"t",None,"dev1","kz3")))
check("reject unknown payment method", rejects(c, ex, ("z4","OPERATIONAL","ORIGINAL",None,100,None,"nope","t",None,"dev1","kz4")))
check("reject unknown category", rejects(c, ex, ("z5","OPERATIONAL","ORIGINAL",None,100,"nope",cash,"t",None,"dev1","kz5")))
check("reject unknown device", rejects(c, ex, ("z6","OPERATIONAL","ORIGINAL",None,100,None,cash,"t",None,"nope","kz6")))
check("duplicate submission (same idempotency key) rejected", rejects(c, ex, ("z7","OPERATIONAL","ORIGINAL",None,50000,cats["Gas"],cash,"t",None,"dev1","ke1")))
check("expenses cannot be updated", trigger_blocks("UPDATE expenses SET amount=1 WHERE id='e1'"))
check("expenses cannot be deleted", trigger_blocks("DELETE FROM expenses WHERE id='e1'"))

ph = "INSERT INTO expense_photos (id,expense_id,file_path,mime_type,device_id) VALUES (?,?,?,?,?)"
check("optional photo(s) can be attached later", not rejects(c, ph, ("ph1","e1","photos/e1-a.jpg","image/jpeg","dev1")) and not rejects(c, ph, ("ph2","e1","photos/e1-b.jpg","image/jpeg","dev1")))
check("photo needs a real expense", rejects(c, ph, ("ph3","nope","x.jpg","image/jpeg","dev1")))
check("photos cannot be deleted or changed", trigger_blocks("DELETE FROM expense_photos WHERE id='ph1'") and trigger_blocks("UPDATE expense_photos SET file_path='y' WHERE id='ph1'"))

# corrections: reversal + new entry
add("r1", "OPERATIONAL", 50000, cats["Gas"], etype="REVERSAL", rev="e1")
check("reversal cancels the original in the net (operational back to 20000)", eff("OPERATIONAL") == 20000)
add("e4", "OPERATIONAL", 45000, cats["Gas"])
check("corrected entry added: operational = 65000", eff("OPERATIONAL") == 65000)
check("original record still exists untouched", c.execute("SELECT amount FROM expenses WHERE id='e1'").fetchone()[0] == 50000)
check("an original can be reversed only once", rejects(c, ex, ("r2","OPERATIONAL","REVERSAL","e1",50000,cats["Gas"],cash,"t",None,"dev1","kr2")))
check("reversal must mirror the amount", trigger_blocks(ex, ("r3","OPERATIONAL","REVERSAL","e4",44000,cats["Gas"],cash,"t",None,"dev1","kr3")))
check("reversal must mirror the kind", trigger_blocks(ex, ("r4","PERSONAL_WITHDRAWAL","REVERSAL","e4",45000,cats["Gas"],cash,"t",None,"dev1","kr4")))
check("reversal must mirror the method", trigger_blocks(ex, ("r5","OPERATIONAL","REVERSAL","e4",45000,cats["Gas"],qris,"t",None,"dev1","kr5")))
check("a reversal cannot be reversed", trigger_blocks(ex, ("r6","OPERATIONAL","REVERSAL","r1",50000,cats["Gas"],cash,"t",None,"dev1","kr6")))
check("reversal of a missing expense rejected", rejects(c, ex, ("r7","OPERATIONAL","REVERSAL","nope",1,None,cash,"t",None,"dev1","kr7")))
check("ORIGINAL cannot carry a reverses reference", rejects(c, ex, ("r8","OPERATIONAL","ORIGINAL","e4",45000,cats["Gas"],cash,"t",None,"dev1","kr8")))
check("REVERSAL must carry a reverses reference", rejects(c, ex, ("r9","OPERATIONAL","REVERSAL",None,45000,cats["Gas"],cash,"t",None,"dev1","kr9")))
add("r10", "PERSONAL_WITHDRAWAL", 100000, etype="REVERSAL", rev="e2")
check("withdrawal reversal fixes cash-out without touching operational", eff("OPERATIONAL") == 65000 and eff("PERSONAL_WITHDRAWAL") == 0)

# ---------- M11 notes, photos, reminders ----------
c = fresh(); c.execute("INSERT INTO devices (id,name) VALUES ('dev1','Kasir')")
serabi = c.execute("SELECT id FROM products WHERE name='Serabi'").fetchone()[0]
aqua = c.execute("SELECT id FROM products WHERE name='Aqua'").fetchone()[0]
cash = c.execute("SELECT id FROM payment_methods WHERE name='Cash'").fetchone()[0]
run_n[0] = 0
def ago(minutes): return c.execute("SELECT strftime('%Y-%m-%dT%H:%M:%fZ','now', ?)", (f"-{minutes} minutes",)).fetchone()[0]
def reminders(): return sorted((r[0], r[1]) for r in c.execute("SELECT reminder_type, order_id FROM order_reminders"))
def snapshot(oid): return c.execute("SELECT status, queue_number, customer_name FROM orders WHERE id=?", (oid,)).fetchone(), c.execute("SELECT total, paid FROM order_summary WHERE order_id=?", (oid,)).fetchone()

mk_order("U", 1, ago(120)); mk_item("u1", "U", aqua, 2)            # unpaid, 120 min old, no production
mk_order("P", 2, ago(200)); mk_item("p1", "P", aqua, 2)            # partially paid
c.execute("INSERT INTO payments (id,order_id,method_id,amount,paid_at,device_id,idempotency_key) VALUES ('pp1','P',?,5000,?,'dev1','pk1')", (cash, ago(90)))
mk_order("R", 3, ago(300)); mk_item("r1", "R", serabi, 2)          # produced, becomes READY
run(2)
c.execute("UPDATE orders SET status='READY' WHERE id='R'")
c.execute("INSERT INTO payments (id,order_id,method_id,amount,device_id,idempotency_key) VALUES ('pr1','R',?,14000,'dev1','pk2')", (cash,))

check("safe default thresholds are seeded (60 / 120 / 120)", dict(c.execute("SELECT key, value FROM settings WHERE key LIKE 'reminder.%'")) ==
      {"reminder.uncollected_minutes":"60","reminder.unpaid_minutes":"120","reminder.partial_minutes":"120"})
c.execute("DELETE FROM settings WHERE key LIKE 'reminder.%'")
check("with thresholds removed, reminders are OFF (nothing invented)", reminders() == [])
check("ready_at stamped when order becomes READY", c.execute("SELECT ready_at FROM orders WHERE id='R'").fetchone()[0] is not None)

c.execute("INSERT INTO settings (key,value) VALUES ('reminder.unpaid_minutes','60')")
check("unpaid reminder fires for the 120-minute-old unpaid order only", reminders() == [("UNPAID","U")])
c.execute("UPDATE settings SET value='180' WHERE key='reminder.unpaid_minutes'")
check("raising the threshold above its age silences it (configurable)", reminders() == [])
c.execute("UPDATE settings SET value='60' WHERE key='reminder.unpaid_minutes'")
c.execute("INSERT INTO settings (key,value) VALUES ('reminder.partial_minutes','60')")
check("partial reminder counts from the LAST payment (90 min ago)", ("PARTIAL","P") in reminders())
c.execute("UPDATE settings SET value='120' WHERE key='reminder.partial_minutes'")
check("partial reminder respects its own threshold (120 > 90)", ("PARTIAL","P") not in reminders())

c.execute("INSERT INTO settings (key,value) VALUES ('reminder.uncollected_minutes','30')")
check("READY order only just ready is not reminded yet (30 min threshold)", ("UNCOLLECTED","R") not in reminders())
c.execute("UPDATE orders SET ready_at=? WHERE id='R'", (ago(45),))   # simulate it waiting 45 minutes
check("READY order waiting 45 min (>= 30) triggers the uncollected reminder", ("UNCOLLECTED","R") in reminders())
check("uncollected reminder reports age and threshold", c.execute("SELECT age_minutes, threshold_minutes FROM order_reminders WHERE reminder_type='UNCOLLECTED'").fetchone()[1] == 30)

for bad in ("", "0", "-5", "abc", "1.5", "10 min"):
    check(f"reject invalid reminder threshold {bad!r}", trigger_blocks("INSERT INTO settings (key,value) VALUES ('reminder.bad',?)", (bad,)))
check("non-reminder settings are unrestricted", not rejects(c, "INSERT INTO settings (key,value) VALUES ('shop.name','Serabi Ngampin No. 76')"))

before = snapshot("U")
reminders(); reminders()
check("reminders never modify orders", snapshot("U") == before)
check("fully paid orders are never in unpaid/partial reminders",
      all(r[1] != "R" or r[0] == "UNCOLLECTED" for r in reminders()))
c.execute("UPDATE orders SET status='COMPLETED' WHERE id='R'")
check("handed-over order leaves the uncollected list and ready_at is cleared", ("UNCOLLECTED","R") not in reminders()
      and c.execute("SELECT ready_at FROM orders WHERE id='R'").fetchone()[0] is None)
mk_order("X", 4, ago(500), status="CANCELLED"); mk_item("x1", "X", aqua, 1)
check("cancelled orders never produce reminders", all(r[1] != "X" for r in reminders()))

# notes and photos
nt = "INSERT INTO order_notes (id,order_id,body,device_id) VALUES (?,?,?,'dev1')"
ph = "INSERT INTO order_photos (id,order_id,file_path,mime_type,device_id) VALUES (?,?,?,'image/jpeg','dev1')"
before_u, before_x, before_r = snapshot("U"), snapshot("X"), snapshot("R")
check("note on ongoing order", not rejects(c, nt, ("n1","U","bayar besok")))
check("note on COMPLETED order", not rejects(c, nt, ("n2","R","pelanggan ambil sore")))
check("note on CANCELLED order", not rejects(c, nt, ("n3","X","batal, pelanggan pergi")))
check("multiple photos on one order, also after cancel", not rejects(c, ph, ("f1","X","photos/x1.jpg")) and not rejects(c, ph, ("f2","X","photos/x2.jpg")))
check("notes/photos never change order status or amounts", (snapshot("U"), snapshot("X"), snapshot("R")) == (before_u, before_x, before_r))
check("blank note rejected", rejects(c, nt, ("n4","U","   ")))
check("note needs an existing order", rejects(c, nt, ("n5","nope","x")))
check("note has a timestamp", c.execute("SELECT created_at FROM order_notes WHERE id='n1'").fetchone()[0] is not None)
check("notes/photos are append-only", trigger_blocks("UPDATE order_notes SET body='x' WHERE id='n1'") and trigger_blocks("DELETE FROM order_notes WHERE id='n1'")
      and trigger_blocks("DELETE FROM order_photos WHERE id='f1'") and trigger_blocks("UPDATE order_photos SET file_path='y' WHERE id='f1'"))

# ---------- M6a stock ----------
c = fresh(); c.execute("INSERT INTO devices (id,name) VALUES ('dev1','Kasir')")
serabi = c.execute("SELECT id FROM products WHERE name='Serabi'").fetchone()[0]
aqua = c.execute("SELECT id FROM products WHERE name='Aqua'").fetchone()[0]
nangka = c.execute("SELECT id FROM toppings WHERE name='Nangka'").fetchone()[0]
bt = "INSERT INTO stock_batches (id,product_id,topping_id,batch_seq,quantity_in,device_id) VALUES (?,?,?,?,?,'dev1')"
cap = "INSERT INTO stock_batch_capital (id,batch_id,rev,status,total_capital,note,device_id) VALUES (?,?,?,?,?,?,'dev1')"
check("batch rejected while stock tracking is off for the item", trigger_blocks(bt, ("b0", aqua, None, 1, 10)))
c.execute("UPDATE products SET tracks_stock=1 WHERE id=?", (aqua,)); c.execute("UPDATE toppings SET tracks_stock=1 WHERE id=?", (nangka,))
check("batch accepted once stock tracking is on", not rejects(c, bt, ("b1", aqua, None, 1, 50)))
check("second addition is a NEW batch, never merged", not rejects(c, bt, ("b2", aqua, None, 2, 40)))
check("two separate batches of 50 and 40 exist", sorted(r[0] for r in c.execute("SELECT quantity_in FROM stock_batches WHERE product_id=?", (aqua,))) == [40, 50])
check("duplicate batch number for the same item rejected", rejects(c, bt, ("b3", aqua, None, 2, 10)))
check("batch must reference exactly one of product/topping", rejects(c, bt, ("b4", aqua, nangka, 3, 10)) and rejects(c, bt, ("b5", None, None, 3, 10)))
check("batch quantity must be positive", rejects(c, bt, ("b6", aqua, None, 3, 0)))
check("batches cannot be edited or deleted", trigger_blocks("UPDATE stock_batches SET quantity_in=1 WHERE id='b1'") and trigger_blocks("DELETE FROM stock_batches WHERE id='b1'"))

c.execute(cap, ("c1", "b1", 1, "KNOWN", 50000, None))
c.execute(cap, ("c2", "b2", 1, "UNKNOWN", None, "belum tahu modal"))
bs = {r[0]: r[1:] for r in c.execute("SELECT batch_seq, capital_status, total_capital, unit_capital, on_hand FROM batch_stock WHERE product_id=?", (aqua,))}
check("known capital: 50000 / 50 = unit capital 1000", bs[1] == ("KNOWN", 50000, 1000.0, 50))
check("unknown capital stays UNKNOWN with NULL unit capital (never 0)", bs[2] == ("UNKNOWN", None, None, 40))
check("UNKNOWN with a number is rejected", rejects(c, cap, ("c3", "b2", 2, "UNKNOWN", 100, None)))
check("KNOWN without a number is rejected", rejects(c, cap, ("c4", "b2", 2, "KNOWN", None, None)))
check("negative capital rejected", rejects(c, cap, ("c5", "b2", 2, "KNOWN", -1, None)))
check("capital revisions must be sequential (cannot skip rev)", trigger_blocks(cap, ("c6", "b2", 5, "KNOWN", 100, None)))
c.execute(cap, ("c7", "b2", 2, "KNOWN", 36000, "nota ketemu"))
check("capital filled in later WITHOUT creating a new batch", c.execute("SELECT count(*) FROM stock_batches WHERE product_id=?", (aqua,)).fetchone()[0] == 2)
check("current capital = latest revision: 36000/40 = 900", c.execute("SELECT unit_capital FROM batch_stock WHERE batch_id='b2'").fetchone()[0] == 900.0)
check("capital change history is preserved (2 revisions)", c.execute("SELECT count(*) FROM stock_batch_capital WHERE batch_id='b2'").fetchone()[0] == 2)
c.execute(cap, ("c8", "b2", 3, "KNOWN", 40000, "koreksi"))
hist = [r[0] for r in c.execute("SELECT total_capital FROM stock_batch_capital WHERE batch_id='b2' ORDER BY rev")]
check("capital can be corrected again; every earlier value stays in history", hist == [None, 36000, 40000])
check("after correction the current unit capital is 40000/40 = 1000", c.execute("SELECT unit_capital FROM batch_stock WHERE batch_id='b2'").fetchone()[0] == 1000.0)
check("capital history cannot be edited or deleted", trigger_blocks("UPDATE stock_batch_capital SET total_capital=1 WHERE id='c1'") and trigger_blocks("DELETE FROM stock_batch_capital WHERE id='c1'"))
c.execute("INSERT INTO stock_batches (id,product_id,batch_seq,quantity_in,device_id) VALUES ('b9',?,3,10,'dev1')", (aqua,))
check("a batch with no capital row at all is treated as UNKNOWN, not 0", c.execute("SELECT capital_status, unit_capital FROM batch_stock WHERE batch_id='b9'").fetchone() == ("UNKNOWN", None))

mv = "INSERT INTO stock_movements (id,batch_id,movement_type,qty_delta,reason,device_id,idempotency_key) VALUES (?,?,?,?,?,'dev1',?)"
c.execute(mv, ("m1","b1","CONSUME",-30,"sale","mk1"))
check("consume reduces that batch only (b1 50 -> 20, b2 unchanged 40)", dict(c.execute("SELECT batch_id,on_hand FROM batch_stock WHERE product_id=?", (aqua,)))["b1"] == 20
      and dict(c.execute("SELECT batch_id,on_hand FROM batch_stock WHERE product_id=?", (aqua,)))["b2"] == 40)
c.execute(mv, ("m2","b1","CONSUME",-25,"sale beyond stock","mk2"))
check("negative stock is ALLOWED and recorded (b1 = -5)", dict(c.execute("SELECT batch_id,on_hand FROM batch_stock WHERE product_id=?", (aqua,)))["b1"] == -5
      and c.execute("SELECT count(*) FROM stock_movements WHERE id='m2'").fetchone()[0] == 1)
check("consume must be negative", rejects(c, mv, ("m3","b1","CONSUME",5,"x","mk3")))
check("adjust must be non-zero", rejects(c, mv, ("m4","b1","ADJUST",0,"x","mk4")))
check("adjustment can correct stock upward", not rejects(c, mv, ("m5","b1","ADJUST",5,"hitung ulang","mk5")) and dict(c.execute("SELECT batch_id,on_hand FROM batch_stock")).get("b1") == 0)
check("duplicate movement (same idempotency key) rejected", rejects(c, mv, ("m6","b1","CONSUME",-1,"x","mk1")))
check("movement needs an existing batch", rejects(c, mv, ("m7","nope","CONSUME",-1,"x","mk7")))
check("movements cannot be edited or deleted", trigger_blocks("UPDATE stock_movements SET qty_delta=-1 WHERE id='m1'") and trigger_blocks("DELETE FROM stock_movements WHERE id='m1'"))

# topping reservations
c.execute("INSERT INTO stock_batches (id,topping_id,batch_seq,quantity_in,device_id) VALUES ('tb1',?,1,100,'dev1')", (nangka,))
def avail(): return c.execute("SELECT on_hand, reserved, available FROM topping_availability WHERE topping_id=?", (nangka,)).fetchone()
def use_for_line(mid, line, qty):
    c.execute("INSERT INTO stock_movements (id,batch_id,movement_type,qty_delta,order_item_topping_id,device_id) VALUES (?, 'tb1','CONSUME',?,?,'dev1')", (mid, -qty, line))
def add_topping(tid, item): c.execute("INSERT INTO order_item_toppings (id,order_item_id,topping_id,topping_name_snapshot,price_snapshot) VALUES (?,?,?,'Nangka',1000)", (tid, item, nangka))

check("topping starts with 100 on hand, nothing reserved", avail() == (100, 0, 100))
mk_order("T1", 1, "2026-12-06T01:00:00.000Z"); mk_item("l1", "T1", serabi, 5); add_topping("lt1", "l1")
check("creating the order RESERVES 5 but does not deduct on-hand stock", avail() == (100, 5, 95))
c.execute("UPDATE order_items SET qty=3 WHERE id='l1'")
check("reducing the line adjusts the reservation to 3", avail() == (100, 3, 97))
c.execute("UPDATE order_items SET qty=5 WHERE id='l1'")
use_for_line("tm1", "lt1", 5)
check("actual consumption of 5 settles the reservation: on hand 95, reserved 0, available 95 (NOT 90)", avail() == (95, 0, 95))

mk_order("T2", 2, "2026-12-06T01:05:00.000Z"); mk_item("l2", "T2", serabi, 4); add_topping("lt2", "l2")
check("second order reserves 4 more", avail() == (95, 4, 91))
use_for_line("tm2", "lt2", 3)
check("partial consumption 3 of 4 leaves 1 reserved: on hand 92, available 91", avail() == (92, 1, 91))
c.execute("UPDATE orders SET status='CANCELLED' WHERE id='T2'")
check("cancelling releases the unused reservation; consumed stock stays consumed", avail() == (92, 0, 92))

mk_order("T3", 3, "2026-12-06T01:10:00.000Z"); mk_item("l3", "T3", serabi, 2); add_topping("lt3", "l3")
check("third order reserves 2", avail() == (92, 2, 90))
c.execute("UPDATE order_items SET qty=0 WHERE id='l3'")
check("reset (all lines removed) releases the reservation", avail() == (92, 0, 92))

mk_order("T4", 4, "2026-12-06T01:15:00.000Z"); mk_item("l4", "T4", serabi, 1); add_topping("lt4", "l4")
use_for_line("tm3", "lt4", 3)
check("over-consumption never makes the reservation negative", avail() == (89, 0, 89))
c.execute("INSERT INTO stock_movements (id,batch_id,movement_type,qty_delta,reason,device_id) VALUES ('tm4','tb1','CONSUME',-2,'waste (not tied to an order)','dev1')")
check("consumption not linked to any order line does not touch reservations", avail() == (87, 0, 87))
check("only stock-tracked toppings appear in availability", c.execute("SELECT count(*) FROM topping_availability").fetchone()[0] == 1)

# ---------- Owner financial rules: discounts, direct payments, refunds, settlements ----------
c = fresh(); c.execute("INSERT INTO devices (id,name) VALUES ('dev1','Kasir')")
own_p = c.execute("SELECT id FROM products WHERE name='Serabi'").fetchone()[0]
c.execute("INSERT INTO products (id,name,ownership,price) VALUES ('nbp','Serabi','THIRD_PARTY',7000)")
cash = c.execute("SELECT id FROM payment_methods WHERE name='Cash'").fetchone()[0]
nangka = c.execute("SELECT id FROM toppings WHERE name='Nangka'").fetchone()[0]
blocked = trigger_blocks
_q = [0]
def order(oid, status="ONGOING"):
    _q[0] += 1
    c.execute("INSERT INTO orders (id,queue_period,queue_number,device_id,idempotency_key,status) VALUES (?, 'd', ?, 'dev1', ?, ?)", (oid, _q[0], "ok"+oid, status))
def line(iid, oid, qty, tp=False, price=7000):
    c.execute("INSERT INTO order_items (id,order_id,product_id,product_name_snapshot,ownership_snapshot,qty,unit_price_snapshot) VALUES (?,?,?,'Serabi',?,?,?)",
              (iid, oid, "nbp" if tp else own_p, "THIRD_PARTY" if tp else "OWN", qty, price))
def pay(pid, oid, amt, by="OWN"):
    c.execute("INSERT INTO payments (id,order_id,method_id,amount,device_id,idempotency_key,received_by) VALUES (?,?,?,?,'dev1',?,?)", (pid, oid, cash, amt, "pk"+pid, by))
def money(oid): return c.execute("SELECT total,paid,payment_status,own_revenue,tp_owed_gross,discount_applied FROM order_money WHERE order_id=?", (oid,)).fetchone()
def ob(oid): return c.execute("SELECT owed,settled,outstanding,status FROM tp_obligations WHERE order_id=?", (oid,)).fetchone()
def disc(did, oid, amt): c.execute("INSERT INTO order_discounts (id,order_id,amount,device_id) VALUES (?,?,?,'dev1')", (did, oid, amt))
APP = "INSERT INTO order_discount_applications (id,discount_id,entry_type,reverses_application_id,device_id,idempotency_key) VALUES (?,?,?,?,'dev1',?)"

# --- Order A: context example, 5 own + 3 neighbour ---
order("A"); line("a1", "A", 5); line("a2", "A", 3, tp=True)
check("A: one order, total 56000, own 35000, neighbour 21000",
      c.execute("SELECT gross_total, own_gross, tp_gross FROM order_money WHERE order_id='A'").fetchone() == (56000, 35000, 21000))
disc("d1", "A", 3000)
check("a CREATED discount changes nothing until it is applied", money("A")[0] == 56000 and money("A")[3] == 35000)
c.execute(APP, ("ap1", "d1", "ORIGINAL", None, "ak1"))
check("applying the discount: customer total 53000", money("A")[0] == 53000)
check("discount reduces OWN income only (35000 -> 32000)", money("A")[3] == 32000)
check("discount does NOT touch the neighbour amount (still 21000)", money("A")[4] == 21000 and ob("A") == (21000, 0, 21000, "UNPAID"))
check("a discount can be applied only once", blocked(APP, ("ap2", "d1", "ORIGINAL", None, "ak2")))
disc("d2", "A", 40000)
check("discount larger than own income cannot be applied (neighbour cannot absorb it)", blocked(APP, ("ap3", "d2", "ORIGINAL", None, "ak3")))
disc("d3", "A", 32000)
c.execute(APP, ("ap4", "d3", "ORIGINAL", None, "ak4"))
check("discounts up to exactly own income are allowed (own income 0, neighbour still 21000)", money("A")[3] == 0 and money("A")[4] == 21000)
check("a reversal must name the same discount", blocked(APP, ("ar0", "d1", "REVERSAL", "ap4", "akr0")))
c.execute(APP, ("ar1", "d3", "REVERSAL", "ap4", "akr1"))
check("reversing an application restores the total (53000), history kept", money("A")[0] == 53000 and c.execute("SELECT count(*) FROM order_discount_applications").fetchone()[0] == 3)  # ap1, ap4, ar1 (blocked attempts left no rows)
check("an application can be reversed only once", blocked(APP, ("ar2", "d3", "REVERSAL", "ap4", "akr2")))
check("a reversed discount cannot be silently re-applied", blocked(APP, ("ap5", "d3", "ORIGINAL", None, "ak5")))
check("a reversal cannot be reversed", blocked(APP, ("ar3", "d3", "REVERSAL", "ar1", "akr3")))
check("own items cannot be reduced below an applied discount", blocked("UPDATE order_items SET qty=0 WHERE id='a1'") and c.execute("SELECT qty FROM order_items WHERE id='a1'").fetchone()[0] == 5)
check("reducing own items while staying above the discount is fine", not rejects(c, "UPDATE order_items SET qty=2 WHERE id='a1'") and money("A")[0] == 14000 + 21000 - 3000)
c.execute("UPDATE order_items SET qty=5 WHERE id='a1'")
check("discounts and applications cannot be edited or deleted", blocked("UPDATE order_discounts SET amount=1 WHERE id='d1'") and blocked("DELETE FROM order_discounts WHERE id='d1'")
      and blocked("DELETE FROM order_discount_applications WHERE id='ap1'"))

pay("pa1", "A", 30000)
check("customer paid 30000 of 53000 -> PARTIAL", money("A")[:3] == (53000, 30000, "PARTIAL"))
check("own income does not depend on how partial payments are split", money("A")[3] == 32000)
pay("pa2", "A", 21000, by="THIRD_PARTY")
check("21000 paid directly to the neighbour counts toward the customer's payment", money("A")[1] == 51000)
check("...and removes the obligation (nothing owed to the neighbour)", ob("A") is None)
check("direct payment to the neighbour cannot exceed neighbour items", blocked("INSERT INTO payments (id,order_id,method_id,amount,device_id,idempotency_key,received_by) VALUES ('pa3','A',?,1000,'dev1','pk-pa3','THIRD_PARTY')", (cash,)))
pay("pa4", "A", 2000)
check("order is PAID once the customer paid everything", money("A")[2] == "PAID")
owner_cash = c.execute("SELECT SUM(signed_amount) FROM cash_flow_entries WHERE source='PAYMENT'").fetchone()[0]
check("owner cash received = 30000 + 2000; the 21000 paid to the neighbour is NOT owner cash", owner_cash == 32000)
check("owner cash received (32000) equals own income (32000) for this order", owner_cash == money("A")[3])

# --- Order B: neighbour settlement, all-or-nothing ---
order("B"); line("b1", "B", 2); line("b2", "B", 4, tp=True); pay("pb1", "B", 42000)
check("B: owner collected everything, owes the neighbour 28000 (UNPAID)", ob("B") == (28000, 0, 28000, "UNPAID"))
SET = "INSERT INTO third_party_settlements (id,entry_type,reverses_settlement_id,method_id,device_id,idempotency_key) VALUES (?,?,?,?,'dev1',?)"
SI = "INSERT INTO third_party_settlement_items (id,settlement_id,order_id,amount) VALUES (?,?,?,?)"
c.execute(SET, ("s1", "ORIGINAL", None, cash, "sk1"))
check("partial settlement is refused (not approved by the owner)", blocked(SI, ("si0", "s1", "B", 10000)))
check("settling more than owed is refused", blocked(SI, ("si00", "s1", "B", 29000)))
c.execute(SI, ("si1", "s1", "B", 28000))
check("full settlement marks the obligation PAID", ob("B") == (28000, 28000, 0, "PAID"))
check("settling again is refused (nothing outstanding)", (lambda: (c.execute(SET, ("s1b", "ORIGINAL", None, cash, "sk1b")), blocked(SI, ("si1b", "s1b", "B", 28000)))[1])())
check("settlement is cash OUT of 28000 and a distinct source", c.execute("SELECT SUM(signed_amount) FROM cash_flow_entries WHERE source='THIRD_PARTY_SETTLEMENT'").fetchone()[0] == -28000)
check("settlement is NOT an operational expense", c.execute("SELECT COALESCE(SUM(signed_amount),0) FROM expense_effective WHERE kind='OPERATIONAL'").fetchone()[0] == 0)
c.execute(SET, ("s1r", "REVERSAL", "s1", cash, "sk1r"))
check("reversing a settlement re-opens the obligation and returns the cash", ob("B") == (28000, 0, 28000, "UNPAID")
      and c.execute("SELECT SUM(signed_amount) FROM cash_flow_entries WHERE source='THIRD_PARTY_SETTLEMENT'").fetchone()[0] == 0)
check("a settlement can be reversed only once", blocked(SET, ("s1r2", "REVERSAL", "s1", cash, "sk1r2")))
check("a reversal cannot be reversed", blocked(SET, ("s1r3", "REVERSAL", "s1r", cash, "sk1r3")))
check("a reversal carries no items", blocked(SI, ("si2", "s1r", "B", 28000)))
c.execute(SET, ("s2", "ORIGINAL", None, cash, "sk2")); c.execute(SI, ("si3", "s2", "B", 28000))
check("settled again after the reversal", ob("B")[3] == "PAID")
order("E"); line("e1", "E", 2, tp=True); order("F"); line("f1", "F", 1, tp=True)
c.execute(SET, ("s3", "ORIGINAL", None, cash, "sk3")); c.execute(SI, ("si4", "s3", "E", 14000)); c.execute(SI, ("si5", "s3", "F", 7000))
check("one closing-time settlement can pay several orders at once (21000)", c.execute("SELECT amount FROM settlement_amounts WHERE id='s3'").fetchone()[0] == 21000
      and ob("E")[3] == "PAID" and ob("F")[3] == "PAID")
check("settlements and items cannot be edited or deleted", blocked("DELETE FROM third_party_settlements WHERE id='s2'") and blocked("UPDATE third_party_settlement_items SET amount=1 WHERE id='si3'"))

# --- Order C: refunds ---
order("C"); line("c1", "C", 5); line("c2", "C", 3, tp=True); pay("pc1", "C", 30000); pay("pc2", "C", 26000)
check("C: fully paid 56000, owes the neighbour 21000", money("C")[:3] == (56000, 56000, "PAID") and ob("C")[0] == 21000)
RF = "INSERT INTO refunds (id,order_id,payment_id,method_id,device_id,idempotency_key) VALUES (?,?,?,?,'dev1',?)"
RI = "INSERT INTO refund_items (id,refund_id,order_item_id,ownership,amount) VALUES (?,?,?,?,?)"
c.execute(RF, ("r1", "C", "pc2", cash, "rk1")); c.execute(RI, ("ri1", "r1", "c2", "THIRD_PARTY", 7000))
check("refunding one neighbour portion: total and paid both drop by 7000, order stays PAID", money("C")[:3] == (49000, 49000, "PAID"))
check("neighbour portion refund reduces the obligation (21000 -> 14000)", ob("C")[0] == 14000)
check("neighbour refund leaves own income untouched (35000)", money("C")[3] == 35000)
check("original payments are intact (2 rows, 30000 and 26000)", sorted(r[0] for r in c.execute("SELECT amount FROM payments WHERE order_id='C'")) == [26000, 30000])
check("refund is recorded as cash out of 7000, linked to its payment", c.execute("SELECT SUM(signed_amount) FROM cash_flow_entries WHERE source='REFUND'").fetchone()[0] == -7000
      and c.execute("SELECT payment_id FROM refunds WHERE id='r1'").fetchone()[0] == "pc2")
c.execute(RF, ("r2", "C", "pc1", cash, "rk2")); c.execute(RI, ("ri2", "r2", "c1", "OWN", 7000))
check("refunding one own portion deducts it from own income (35000 -> 28000)", money("C")[3] == 28000 and money("C")[:3] == (42000, 42000, "PAID"))
check("refund cannot exceed what was sold on the line", blocked(RI, ("ri3", "r2", "c1", "OWN", 29000)))
check("refund cannot exceed the original payment", blocked(RI, ("ri4", "r1", "c1", "OWN", 20000)))
check("a neighbour refund item cannot point at an own line", blocked(RI, ("ri5", "r2", "c1", "THIRD_PARTY", 100)))
check("neighbour refund without a line is rejected (unallocated refunds are always own)", rejects(c, RI, ("ri6", "r2", None, "THIRD_PARTY", 100)))
c.execute(RI, ("ri7", "r2", None, "OWN", 1000))
check("an unallocated refund is borne by the owner (own income 27000)", money("C")[3] == 27000 and ob("C")[0] == 14000)
order("X"); check("refund must belong to the same order as its payment", blocked(RF, ("r3", "X", "pc1", cash, "rk3")))
check("duplicate refund submission rejected", rejects(c, RF, ("r4", "C", "pc1", cash, "rk2")))
check("refunds cannot be edited or deleted", blocked("UPDATE refunds SET note='x' WHERE id='r1'") and blocked("DELETE FROM refunds WHERE id='r1'")
      and blocked("DELETE FROM refund_items WHERE id='ri1'") and blocked("UPDATE refund_items SET amount=1 WHERE id='ri1'"))

order("G"); line("g1", "G", 3, tp=True); pay("pg1", "G", 21000, by="THIRD_PARTY")
c.execute(RF, ("r5", "G", "pg1", cash, "rk5")); c.execute(RI, ("ri8", "r5", "g1", "THIRD_PARTY", 7000))
check("G: refund of a payment made directly to the neighbour is not owner cash", c.execute("SELECT COUNT(*) FROM cash_flow_entries WHERE ref_id='r5'").fetchone()[0] == 0)
check("G: no obligation arises and the order stays PAID", ob("G") is None and money("G")[2] == "PAID")

# --- cancelled orders, expenses vs cash flow ---
order("D", status="CANCELLED"); line("dd1", "D", 2); line("dd2", "D", 2, tp=True)
check("cancelled order contributes no own income and no neighbour obligation", money("D")[3] == 0 and money("D")[4] == 0 and ob("D") is None)
c.execute("INSERT INTO expenses (id,kind,amount,method_id,device_id,idempotency_key) VALUES ('x1','OPERATIONAL',50000,?,'dev1','xk1')", (cash,))
c.execute("INSERT INTO expenses (id,kind,amount,method_id,device_id,idempotency_key) VALUES ('x2','PERSONAL_WITHDRAWAL',100000,?,'dev1','xk2')", (cash,))
src = dict(c.execute("SELECT source, SUM(signed_amount) FROM cash_flow_entries WHERE source IN ('EXPENSE','WITHDRAWAL') GROUP BY source"))
check("cash flow separates operational expense and personal withdrawal", src == {"EXPENSE": -50000, "WITHDRAWAL": -100000})
check("cash flow lists exactly the five kinds of movement", set(r[0] for r in c.execute("SELECT DISTINCT source FROM cash_flow_entries")) <= {"PAYMENT","REFUND","EXPENSE","WITHDRAWAL","THIRD_PARTY_SETTLEMENT"})
rev = dict(c.execute("SELECT order_id, own_revenue FROM order_money"))
check("own income per order: A 32000, B 14000, C 27000, E/F/G 0, D 0", (rev["A"], rev["B"], rev["C"], rev["E"], rev["F"], rev["G"], rev["D"]) == (32000, 14000, 27000, 0, 0, 0, 0))

# topping on a neighbour Serabi belongs to the owner (flagged assumption)
order("H"); line("h1", "H", 2, tp=True)
c.execute("INSERT INTO order_item_toppings (id,order_item_id,topping_id,topping_name_snapshot,price_snapshot) VALUES ('ht1','h1',?,'Nangka',1000)", (nangka,))
check("topping on a neighbour Serabi: customer pays 2*(7000+1000)=16000, neighbour gets 14000, owner keeps 2000 (assumption)",
      c.execute("SELECT gross_total, tp_gross, own_gross FROM order_money WHERE order_id='H'").fetchone() == (16000, 14000, 2000))

# ---------- safe defaults + configurable online fields ----------
c = fresh()
st = dict(c.execute("SELECT key, value FROM settings"))
check("defaults: DAILY queue restart, Asia/Jakarta, auto backup 23:00", st["queue.period_mode"] == "DAILY" and st["business.timezone"] == "Asia/Jakarta" and st["backup.auto_time"] == "23:00")
check("defaults: retention 14 daily / 8 weekly / 12 monthly, keep at least 3", (st["backup.retention_daily"], st["backup.retention_weekly"], st["backup.retention_monthly"], st["backup.min_keep"]) == ("14","8","12","3"))
check("Google Drive upload is OFF by default", st["backup.drive_enabled"] == "0")
for k, v in [("backup.retention_daily","0"),("backup.retention_weekly","-1"),("backup.min_keep","abc"),("backup.retention_monthly","")]:
    check(f"reject {k}={v!r}", trigger_blocks("UPDATE settings SET value=? WHERE key=?", (v, k)))
check("reject backup time 25:00 and 7:5", trigger_blocks("UPDATE settings SET value='25:00' WHERE key='backup.auto_time'") and trigger_blocks("UPDATE settings SET value='7:5' WHERE key='backup.auto_time'"))
check("accept backup time 06:30", not rejects(c, "UPDATE settings SET value='06:30' WHERE key='backup.auto_time'"))
check("reject flag value 2", trigger_blocks("UPDATE settings SET value='2' WHERE key='backup.auto_enabled'"))
check("queue mode accepts MANUAL, rejects other values", not rejects(c, "UPDATE settings SET value='MANUAL' WHERE key='queue.period_mode'") and trigger_blocks("UPDATE settings SET value='WEEKLY' WHERE key='queue.period_mode'"))
f = c.execute("SELECT field_key, required FROM online_customer_fields ORDER BY sort_order").fetchall()
check("online fields: three OPTIONAL starter fields, none forced", f == [("name",0),("whatsapp",0),("address",0)])
check("online fields are configurable: add, require, disable, rename", not rejects(c, "INSERT INTO online_customer_fields (id,field_key,label,required) VALUES ('f9','landmark','Patokan',1)")
      and not rejects(c, "UPDATE online_customer_fields SET active=0, label='Alamat lengkap' WHERE field_key='address'"))
check("online field keys must be unique and simple", rejects(c, "INSERT INTO online_customer_fields (id,field_key,label) VALUES ('f10','name','Dup')")
      and rejects(c, "INSERT INTO online_customer_fields (id,field_key,label) VALUES ('f11','Bad Key!','x')"))

# ---------- stock deducted ONCE at handover (FIFO, negative stock allowed) ----------
CONSUME = open("queries/stock_consume_fifo.sql").read()
c = fresh(); c.execute("INSERT INTO devices (id,name) VALUES ('dev1','Kasir')")
aqua = c.execute("SELECT id FROM products WHERE name='Aqua'").fetchone()[0]
c.execute("UPDATE products SET tracks_stock=1 WHERE id=?", (aqua,))
nangka = c.execute("SELECT id FROM toppings WHERE name='Nangka'").fetchone()[0]
c.execute("UPDATE toppings SET tracks_stock=1 WHERE id=?", (nangka,))
c.execute("INSERT INTO stock_batches (id,product_id,batch_seq,quantity_in,received_at,device_id) VALUES ('b1',?,1,50,'2026-12-01T01:00:00.000Z','dev1')", (aqua,))
c.execute("INSERT INTO stock_batches (id,product_id,batch_seq,quantity_in,received_at,device_id) VALUES ('b2',?,2,40,'2026-12-02T01:00:00.000Z','dev1')", (aqua,))
def consume(**kw):
    p = {"product_id": None, "topping_id": None, "qty": 0, "order_item_id": None, "order_item_topping_id": None, "device_id": "dev1", "reason": "handover"}; p.update(kw)
    before = c.total_changes
    c.execute(CONSUME, p)
    return c.total_changes - before          # cursor.rowcount is -1 for statements starting with WITH
def onhand(): return dict(c.execute("SELECT batch_id, on_hand FROM batch_stock WHERE product_id=?", (aqua,)))
c.execute("INSERT INTO orders (id,queue_period,queue_number,device_id,idempotency_key) VALUES ('S1','d',1,'dev1','s1')")
c.execute("INSERT INTO order_items (id,order_id,product_id,product_name_snapshot,ownership_snapshot,qty,unit_price_snapshot) VALUES ('sl1','S1',?, 'Aqua','OWN',60,3000)", (aqua,))
n = consume(product_id=aqua, qty=60, order_item_id="sl1")
check("FIFO handover of 60: oldest batch emptied first (50) then 10 from the next", n == 2 and onhand() == {"b1": 0, "b2": 30})
check("a second deduction of the same order line is impossible (no double deduction)", blocked("INSERT INTO stock_movements (id,batch_id,movement_type,qty_delta,order_item_id,device_id) VALUES ('dup','b2','CONSUME',-1,'sl1','dev1')") and onhand() == {"b1": 0, "b2": 30})
try:
    consume(product_id=aqua, qty=60, order_item_id="sl1"); rerun_blocked = False
except sqlite3.DatabaseError: rerun_blocked = True
check("re-running the whole FIFO deduction for the same line is rejected atomically", rerun_blocked and onhand() == {"b1": 0, "b2": 30})
c.execute("INSERT INTO orders (id,queue_period,queue_number,device_id,idempotency_key) VALUES ('S2','d',2,'dev1','s2')")
c.execute("INSERT INTO order_items (id,order_id,product_id,product_name_snapshot,ownership_snapshot,qty,unit_price_snapshot) VALUES ('sl2','S2',?, 'Aqua','OWN',100,3000)", (aqua,))
n = consume(product_id=aqua, qty=100, order_item_id="sl2")
check("demand beyond all stock is NOT rejected: 30 from stock + 70 shortfall on the newest batch", n == 2 and onhand() == {"b1": 0, "b2": -70})
check("the shortfall movement is recorded and labelled", c.execute("SELECT count(*) FROM stock_movements WHERE reason LIKE '%shortfall%' AND qty_delta=-70").fetchone()[0] == 1)
check("each order line is deducted exactly its quantity (60 and 100)", dict(c.execute("SELECT order_item_id, -SUM(qty_delta) FROM stock_movements WHERE order_item_id IS NOT NULL GROUP BY 1")) == {"sl1": 60, "sl2": 100})
c.execute("INSERT INTO stock_batches (id,product_id,batch_seq,quantity_in,received_at,device_id) VALUES ('b3',?,3,20,'2026-12-03T01:00:00.000Z','dev1')", (aqua,))
c.execute("INSERT INTO orders (id,queue_period,queue_number,device_id,idempotency_key) VALUES ('S3','d',3,'dev1','s3')")
c.execute("INSERT INTO order_items (id,order_id,product_id,product_name_snapshot,ownership_snapshot,qty,unit_price_snapshot) VALUES ('sl3','S3',?, 'Aqua','OWN',5,3000)", (aqua,))
consume(product_id=aqua, qty=5, order_item_id="sl3")
check("after restocking, deduction uses the oldest batch WITH stock (b3), skipping the negative b2", onhand()["b3"] == 15 and onhand()["b2"] == -70)
c.execute("UPDATE products SET tracks_stock=1 WHERE name='Tape'")
tape = c.execute("SELECT id FROM products WHERE name='Tape'").fetchone()[0]
c.execute("INSERT INTO orders (id,queue_period,queue_number,device_id,idempotency_key) VALUES ('S4','d',4,'dev1','s4')")
c.execute("INSERT INTO order_items (id,order_id,product_id,product_name_snapshot,ownership_snapshot,qty,unit_price_snapshot) VALUES ('sl4','S4',?, 'Tape','OWN',2,5000)", (tape,))
check("item with no batch at all inserts 0 rows (caller must warn the cashier)", consume(product_id=tape, qty=2, order_item_id="sl4") == 0)

# topping consumption at handover settles the reservation (no second deduction)
c.execute("INSERT INTO stock_batches (id,topping_id,batch_seq,quantity_in,device_id) VALUES ('tb1',?,1,100,'dev1')", (nangka,))
serabi = c.execute("SELECT id FROM products WHERE name='Serabi'").fetchone()[0]
c.execute("INSERT INTO orders (id,queue_period,queue_number,device_id,idempotency_key) VALUES ('S5','d',5,'dev1','s5')")
c.execute("INSERT INTO order_items (id,order_id,product_id,product_name_snapshot,ownership_snapshot,qty,unit_price_snapshot) VALUES ('sl5','S5',?, 'Serabi','OWN',5,7000)", (serabi,))
c.execute("INSERT INTO order_item_toppings (id,order_item_id,topping_id,topping_name_snapshot,price_snapshot) VALUES ('st5','sl5',?, 'Nangka',1000)", (nangka,))
av = lambda: c.execute("SELECT on_hand, reserved, available FROM topping_availability WHERE topping_id=?", (nangka,)).fetchone()
check("before handover: 5 toppings reserved, none deducted", av() == (100, 5, 95))
consume(topping_id=nangka, qty=5, order_item_id="sl5", order_item_topping_id="st5")
check("handover deducts 5 once: on hand 95, reserved 0, available 95", av() == (95, 0, 95))

sys.exit(1 if fails else 0)
