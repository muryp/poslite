// Package backup creates, verifies and restores consistent SQLite backups.
// Design is proven by scripts/test_backup.py: VACUUM INTO gives a point-in-time snapshot that
// includes WAL content and excludes uncommitted work; the .db file is NEVER copied raw.
// Not included (owner decision U10 pending): schedules, retention limits, encryption.
// Not included (needs credentials): Google Drive upload.
package backup

import (
	"context"
	"crypto/sha256"
	"database/sql"
	"encoding/hex"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"
	"time"

	_ "modernc.org/sqlite"
)

func fileSHA256(path string) (string, error) {
	f, err := os.Open(path)
	if err != nil {
		return "", err
	}
	defer f.Close()
	h := sha256.New()
	if _, err := io.Copy(h, f); err != nil {
		return "", err
	}
	return hex.EncodeToString(h.Sum(nil)), nil
}

// verifyDB opens the file read-only and checks structure, foreign keys and that it is a POS Lite DB.
func verifyDB(path string) error {
	d, err := sql.Open("sqlite", "file:"+path+"?mode=ro")
	if err != nil {
		return err
	}
	defer d.Close()
	var res string
	if err := d.QueryRow(`PRAGMA integrity_check`).Scan(&res); err != nil {
		return fmt.Errorf("integrity_check: %w", err)
	}
	if res != "ok" {
		return fmt.Errorf("integrity_check failed: %s", res)
	}
	rows, err := d.Query(`PRAGMA foreign_key_check`)
	if err != nil {
		return err
	}
	bad := rows.Next()
	rows.Close()
	if bad {
		return fmt.Errorf("foreign_key_check found violations")
	}
	var n int
	if err := d.QueryRow(`SELECT count(*) FROM schema_migrations`).Scan(&n); err != nil || n == 0 {
		return fmt.Errorf("not a POS Lite database (no applied migrations)")
	}
	return nil
}

// Verify checks a backup file: the SHA-256 sidecar (if present) and the database itself.
func Verify(path string) error {
	if want, err := os.ReadFile(path + ".sha256"); err == nil {
		got, err := fileSHA256(path)
		if err != nil {
			return err
		}
		if strings.TrimSpace(string(want)) != got {
			return fmt.Errorf("checksum mismatch: backup file was altered or damaged")
		}
	}
	return verifyDB(path)
}

// Create writes a verified snapshot of the live database into dir and returns its path.
// It never overwrites an existing backup.
func Create(ctx context.Context, d *sql.DB, dir string, now time.Time) (string, error) {
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return "", err
	}
	final := filepath.Join(dir, "pos-lite-"+now.UTC().Format("20060102-150405")+".db")
	if _, err := os.Stat(final); err == nil {
		return "", fmt.Errorf("backup already exists: %s", final)
	}
	tmp := final + ".tmp"
	os.Remove(tmp)
	if _, err := d.ExecContext(ctx, "VACUUM INTO ?", tmp); err != nil {
		os.Remove(tmp)
		return "", err
	}
	if err := verifyDB(tmp); err != nil {
		os.Remove(tmp)
		return "", fmt.Errorf("new backup failed verification: %w", err)
	}
	sum, err := fileSHA256(tmp)
	if err != nil {
		os.Remove(tmp)
		return "", err
	}
	if err := os.Rename(tmp, final); err != nil {
		os.Remove(tmp)
		return "", err
	}
	if err := os.WriteFile(final+".sha256", []byte(sum), 0o644); err != nil {
		return "", err
	}
	return final, nil
}

func copyFile(src, dst string) error {
	in, err := os.Open(src)
	if err != nil {
		return err
	}
	defer in.Close()
	out, err := os.Create(dst)
	if err != nil {
		return err
	}
	if _, err := io.Copy(out, in); err != nil {
		out.Close()
		return err
	}
	if err := out.Sync(); err != nil {
		out.Close()
		return err
	}
	return out.Close()
}

// Restore replaces the database file with backupPath. The caller (API layer) must have obtained
// explicit user confirmation first, and must reopen the database afterwards: Restore CLOSES d.
// Steps: verify backup -> snapshot current DB into safetyDir -> close -> replace -> verify;
// if the restored file fails verification the safety snapshot is put back.
func Restore(ctx context.Context, d *sql.DB, dbPath, backupPath, safetyDir string, now time.Time) (safetyPath string, err error) {
	if err := Verify(backupPath); err != nil {
		return "", fmt.Errorf("restore refused, backup is invalid: %w", err)
	}
	safetyPath, err = Create(ctx, d, safetyDir, now)
	if err != nil {
		return "", fmt.Errorf("could not protect current database: %w", err)
	}
	if err := d.Close(); err != nil {
		return safetyPath, err
	}
	tmp := dbPath + ".restore.tmp"
	if err := copyFile(backupPath, tmp); err != nil {
		os.Remove(tmp)
		return safetyPath, err
	}
	os.Remove(dbPath + "-wal")
	os.Remove(dbPath + "-shm")
	if err := os.Rename(tmp, dbPath); err != nil {
		os.Remove(tmp)
		return safetyPath, err
	}
	if err := verifyDB(dbPath); err != nil {
		if cerr := copyFile(safetyPath, dbPath); cerr != nil {
			return safetyPath, fmt.Errorf("restored database invalid (%v) AND rollback failed: %v", err, cerr)
		}
		return safetyPath, fmt.Errorf("restored database failed verification, previous data put back: %w", err)
	}
	return safetyPath, nil
}
