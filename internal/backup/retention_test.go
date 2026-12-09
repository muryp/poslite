package backup_test

import (
	"testing"
	"time"

	"pos-lite/internal/backup"
)

func nightly(now time.Time, n int, loc *time.Location) []backup.Info {
	var out []backup.Info
	for i := 0; i < n; i++ {
		d := now.In(loc).AddDate(0, 0, -i)
		t := time.Date(d.Year(), d.Month(), d.Day(), 23, 0, 0, 0, loc)
		out = append(out, backup.Info{Path: t.Format("x-20060102"), Time: t})
	}
	return out
}

func TestPlanBoundedAndKeepsNewest(t *testing.T) {
	loc := time.FixedZone("WIB", 7*3600)
	now := time.Date(2026, 12, 9, 23, 30, 0, 0, loc)
	infos := nightly(now, 400, loc)
	keep, remove := backup.Plan(infos, now, backup.DefaultPolicy(), loc)
	if len(keep) > 37 {
		t.Fatalf("kept %d, want <= 37", len(keep))
	}
	if len(keep)+len(remove) != len(infos) {
		t.Fatal("keep+remove must cover everything")
	}
	if !keep[0].Time.Equal(infos[0].Time) {
		t.Fatal("newest backup must be kept")
	}
	for i := 0; i < 14; i++ {
		found := false
		for _, k := range keep {
			if k.Time.Equal(infos[i].Time) {
				found = true
			}
		}
		if !found {
			t.Fatalf("day %d of the last 14 must be kept", i)
		}
	}
}

func TestPlanNeverDeletesWhenFewOrOld(t *testing.T) {
	loc := time.FixedZone("WIB", 7*3600)
	now := time.Date(2026, 12, 9, 23, 30, 0, 0, loc)
	if k, r := backup.Plan(nil, now, backup.DefaultPolicy(), loc); k != nil || r != nil {
		t.Fatal("empty input must give nothing")
	}
	old := []backup.Info{{Path: "old", Time: now.AddDate(0, 0, -900)}}
	k, r := backup.Plan(old, now, backup.Policy{Daily: 1, Weekly: 1, Monthly: 1, MinKeep: 1}, loc)
	if len(k) != 1 || len(r) != 0 {
		t.Fatalf("a lone old backup must survive: keep=%d remove=%d", len(k), len(r))
	}
}
