package db_test

import (
	"path/filepath"
	"testing"

	"pos-lite/internal/db"
	"pos-lite/migrations"
)

func TestMigrateIsIdempotentAndEnablesForeignKeys(t *testing.T) {
	d, err := db.Open(filepath.Join(t.TempDir(), "t.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer d.Close()
	for i := 0; i < 2; i++ {
		if err := db.Migrate(d, migrations.FS); err != nil {
			t.Fatalf("migrate run %d: %v", i, err)
		}
	}
	var fk int
	if err := d.QueryRow(`PRAGMA foreign_keys`).Scan(&fk); err != nil || fk != 1 {
		t.Fatalf("foreign_keys = %d, err %v", fk, err)
	}
	var products int
	d.QueryRow(`SELECT count(*) FROM products`).Scan(&products)
	if products != 4 {
		t.Fatalf("seed ran more than once or not at all: %d products", products)
	}
}
