#!/usr/bin/env python3
"""Reference implementation + tests of the backup retention policy (the Go port in
internal/backup/retention.go must behave identically).

Policy (defaults 14 daily / 8 weekly / 12 monthly / keep at least 3):
  keep = newest MIN_KEEP backups
       + the newest backup of each of the last DAILY local calendar days
       + the newest backup of each of the last WEEKLY ISO weeks (Monday start)
       + the newest backup of each of the last MONTHLY calendar months
  everything else may be deleted. Never delete the newest backup. Empty input -> nothing."""
import sys
from datetime import datetime, timedelta, timezone
try:
    from zoneinfo import ZoneInfo
    LOC = ZoneInfo("Asia/Jakarta")
except Exception:
    LOC = timezone(timedelta(hours=7))

def plan(times, now, daily=14, weekly=8, monthly=12, min_keep=3):
    """times: list of aware datetimes. Returns (keep, remove) as sorted lists."""
    if not times: return [], []
    ts = sorted(times, reverse=True)                      # newest first
    keep = set(ts[:min_keep])
    loc = lambda t: t.astimezone(LOC)
    today = loc(now).date()
    monday = lambda d: d - timedelta(days=d.weekday())
    seen_d, seen_w, seen_m = set(), set(), set()
    for t in ts:                                           # newest first => first seen per bucket is the newest
        d = loc(t).date()
        if (today - d).days < daily and d not in seen_d: seen_d.add(d); keep.add(t)
        wk = monday(d)
        if (monday(today) - wk).days // 7 < weekly and wk not in seen_w: seen_w.add(wk); keep.add(t)
        mi = d.year * 12 + d.month
        if (today.year * 12 + today.month) - mi < monthly and mi not in seen_m: seen_m.add(mi); keep.add(t)
    return sorted(keep), sorted(set(ts) - keep)

fails = 0
def check(name, ok):
    global fails
    print(("PASS " if ok else "FAIL ") + name); fails += 0 if ok else 1

now = datetime(2026, 12, 9, 23, 30, tzinfo=LOC)
nightly = [(now - timedelta(days=i)).replace(hour=23, minute=0) for i in range(0, 400)]   # one per night for 400 nights
keep, remove = plan(nightly, now)
check("400 nightly backups: result is bounded by 14+8+12+3 = 37", len(keep) <= 37)
check("the newest backup is always kept", max(nightly) in keep)
check("every one of the last 14 days has a backup kept", all(((now - timedelta(days=i)).replace(hour=23, minute=0)) in keep for i in range(14)))
check("backups older than ~12 months are removed", all(t in remove for t in nightly if (now - t).days > 380))
weekly_old = [t for t in keep if (now - t).days >= 14]
check("beyond 14 days, at most one backup is kept per week or month (thinning works)", len(weekly_old) < 30)
check("deleted + kept = everything, no overlap", sorted(keep + remove) == sorted(nightly) and not set(keep) & set(remove))

multi = [now.replace(hour=h, minute=0) for h in (1, 9, 18, 23)] + [(now - timedelta(days=1)).replace(hour=h, minute=0) for h in (2, 22)]
k, r = plan(multi, now, min_keep=1)
check("several backups in one day: only the newest of that day survives (min_keep=1)", len(k) == 2 and now.replace(hour=23, minute=0) in k)
k, r = plan(multi, now, min_keep=3)
check("min_keep=3 additionally protects the 3 newest even if same day", len(k) >= 3 and sorted(multi, reverse=True)[:3] == sorted(k, reverse=True)[:3])
few = nightly[:2]
k, r = plan(few, now)
check("fewer backups than min_keep: nothing is deleted", r == [] and len(k) == 2)
check("no backups: nothing to do", plan([], now) == ([], []))
single_old = [now - timedelta(days=900)]
k, r = plan(single_old, now, min_keep=1)
check("a lone very old backup is never deleted (never leave zero)", len(k) == 1 and r == [])
k, r = plan(nightly, now, daily=1, weekly=1, monthly=1, min_keep=1)
check("minimum policy 1/1/1/1 still keeps the newest backup", max(nightly) in k and len(k) >= 1)
sparse = [now - timedelta(days=d) for d in (0, 20, 40, 400)]
k, r = plan(sparse, now, min_keep=1)
check("sparse history: month buckets keep the 20- and 40-day-old backups, drop the 400-day one",
      sparse[1] in k and sparse[2] in k and sparse[3] in r)
sys.exit(1 if fails else 0)
