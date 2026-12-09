package backup_test

import (
	"context"
	"os"
	"path/filepath"
	"testing"
	"time"

	"pos-lite/internal/backup"
	"pos-lite/internal/db"
	"pos-lite/migrations"
)

func TestCreateVerifyAndRestore(t *testing.T) {
	dir := t.TempDir()
	dbPath := filepath.Join(dir, "live.db")
	d, err := db.Open(dbPath)
	if err != nil {
		t.Fatal(err)
	}
	if err := db.Migrate(d, migrations.FS); err != nil {
		t.Fatal(err)
	}
	if _, err := d.Exec(`INSERT INTO devices (id,name) VALUES ('d1','Kasir')`); err != nil {
		t.Fatal(err)
	}
	ctx := context.Background()
	bk, err := backup.Create(ctx, d, filepath.Join(dir, "backups"), time.Date(2026, 12, 4, 10, 0, 0, 0, time.UTC))
	if err != nil {
		t.Fatalf("create: %v", err)
	}
	if err := backup.Verify(bk); err != nil {
		t.Fatalf("verify: %v", err)
	}
	if _, err := backup.Create(ctx, d, filepath.Join(dir, "backups"), time.Date(2026, 12, 4, 10, 0, 0, 0, time.UTC)); err == nil {
		t.Fatal("must not overwrite an existing backup")
	}

	// data written after the backup must disappear after restore
	if _, err := d.Exec(`INSERT INTO devices (id,name) VALUES ('d2','Later')`); err != nil {
		t.Fatal(err)
	}
	safety, err := backup.Restore(ctx, d, dbPath, bk, filepath.Join(dir, "safety"), time.Date(2026, 12, 4, 11, 0, 0, 0, time.UTC))
	if err != nil {
		t.Fatalf("restore: %v", err)
	}
	d2, err := db.Open(dbPath)
	if err != nil {
		t.Fatal(err)
	}
	defer d2.Close()
	var n int
	d2.QueryRow(`SELECT count(*) FROM devices`).Scan(&n)
	if n != 1 {
		t.Fatalf("restored DB should hold 1 device, has %d", n)
	}
	if err := backup.Verify(safety); err != nil {
		t.Fatalf("safety snapshot invalid: %v", err)
	}
}

func TestTamperedBackupIsRefused(t *testing.T) {
	dir := t.TempDir()
	d, err := db.Open(filepath.Join(dir, "live.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer d.Close()
	if err := db.Migrate(d, migrations.FS); err != nil {
		t.Fatal(err)
	}
	d.Exec(`INSERT INTO devices (id,name) VALUES ('d1','Kasir')`)
	bk, err := backup.Create(context.Background(), d, dir, time.Now())
	if err != nil {
		t.Fatal(err)
	}
	b, _ := os.ReadFile(bk)
	for i := range b {
		if i+5 <= len(b) && string(b[i:i+5]) == "Kasir" {
			b[i+3] = 'a' // Kasar
			break
		}
	}
	os.WriteFile(bk, b, 0o644)
	if err := backup.Verify(bk); err == nil {
		t.Fatal("tampered backup must fail verification")
	}
}
