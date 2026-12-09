package backup

import (
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"
)

// Info describes one backup file.
type Info struct {
	Path string
	Time time.Time
}

// Policy: keep the newest MinKeep, plus the newest backup of each of the last Daily calendar days,
// Weekly ISO weeks (Monday start) and Monthly calendar months (in the business time zone).
// Defaults (settings backup.*): 14 / 8 / 12 / 3. Mirrors scripts/test_retention.py exactly.
type Policy struct{ Daily, Weekly, Monthly, MinKeep int }

func DefaultPolicy() Policy { return Policy{Daily: 14, Weekly: 8, Monthly: 12, MinKeep: 3} }

func dayOf(t time.Time, loc *time.Location) time.Time {
	y, m, d := t.In(loc).Date()
	return time.Date(y, m, d, 0, 0, 0, 0, time.UTC)
}

func daysBetween(a, b time.Time) int { return int(a.Sub(b).Hours() / 24) }

func mondayOf(d time.Time) time.Time { return d.AddDate(0, 0, -((int(d.Weekday()) + 6) % 7)) }

// Plan splits backups into those to keep and those that may be deleted. It never returns an
// empty keep list when infos is non-empty (the newest MinKeep >= 1 are always kept).
func Plan(infos []Info, now time.Time, p Policy, loc *time.Location) (keep, remove []Info) {
	if len(infos) == 0 {
		return nil, nil
	}
	if p.MinKeep < 1 {
		p.MinKeep = 1
	}
	s := append([]Info(nil), infos...)
	sort.Slice(s, func(i, j int) bool { return s[i].Time.After(s[j].Time) }) // newest first
	kept := make([]bool, len(s))
	for i := 0; i < p.MinKeep && i < len(s); i++ {
		kept[i] = true
	}
	today := dayOf(now, loc)
	curMonth := today.Year()*12 + int(today.Month())
	seenD, seenW, seenM := map[time.Time]bool{}, map[time.Time]bool{}, map[int]bool{}
	for i, in := range s {
		d := dayOf(in.Time, loc)
		if daysBetween(today, d) < p.Daily && !seenD[d] {
			seenD[d], kept[i] = true, true
		}
		wk := mondayOf(d)
		if daysBetween(mondayOf(today), wk)/7 < p.Weekly && !seenW[wk] {
			seenW[wk], kept[i] = true, true
		}
		mi := d.Year()*12 + int(d.Month())
		if curMonth-mi < p.Monthly && !seenM[mi] {
			seenM[mi], kept[i] = true, true
		}
	}
	for i, in := range s {
		if kept[i] {
			keep = append(keep, in)
		} else {
			remove = append(remove, in)
		}
	}
	return keep, remove
}

// List returns the backups in dir named pos-lite-YYYYMMDD-HHMMSS.db (times are UTC).
func List(dir string) ([]Info, error) {
	paths, err := filepath.Glob(filepath.Join(dir, "pos-lite-*.db"))
	if err != nil {
		return nil, err
	}
	var out []Info
	for _, p := range paths {
		name := strings.TrimSuffix(strings.TrimPrefix(filepath.Base(p), "pos-lite-"), ".db")
		t, err := time.ParseInLocation("20060102-150405", name, time.UTC)
		if err != nil {
			continue // not one of ours: never touch it
		}
		out = append(out, Info{Path: p, Time: t})
	}
	return out, nil
}

// Prune deletes backups the policy no longer needs. It refuses to delete anything unless the newest
// backup verifies, so a broken newest backup can never cause the older good ones to be removed.
func Prune(dir string, now time.Time, p Policy, loc *time.Location) ([]string, error) {
	infos, err := List(dir)
	if err != nil {
		return nil, err
	}
	keep, remove := Plan(infos, now, p, loc)
	if len(remove) == 0 {
		return nil, nil
	}
	if err := Verify(keep[0].Path); err != nil {
		return nil, fmt.Errorf("not deleting old backups: newest backup failed verification: %w", err)
	}
	var removed []string
	for _, in := range remove {
		if err := os.Remove(in.Path); err != nil {
			return removed, err
		}
		os.Remove(in.Path + ".sha256")
		removed = append(removed, in.Path)
	}
	return removed, nil
}
