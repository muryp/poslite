# POS Lite - Serabi Ngampin No. 76

Go backend + SQLite + Svelte/TypeScript/Tailwind frontend. One program serves both.

## What is in this folder
| Path | What |
|------|------|
| `cmd/server/main.go` | the server (API + serves the web app) |
| `internal/` | Go code: catalog API, database + migrations, backup/restore/retention |
| `migrations/` | all database rules, numbered `0001`-`0011` |
| `queries/` | SQL used by the Go services (production FIFO, stock FIFO) |
| `web/` | the frontend project (`package.json` is here) |
| `scripts/` | database tests (Python, no install needed) |
| `docs/` | requirements, decisions, database design, plan |

## Run it (needs Go and Node.js installed on your computer)
1. Frontend, once: `cd web && npm install && npm run build`
2. Backend, from this folder: `go mod tidy` (first time only) then `go run ./cmd/server`
3. Open http://localhost:8080

Other phones/tablets on the same Wi-Fi: start with `go run ./cmd/server -addr 0.0.0.0:8080` and open `http://<computer-ip>:8080`.

Development with live reload: terminal 1 `go run ./cmd/server`, terminal 2 `cd web && npm run dev`, open http://localhost:5173.

## Check that everything works
- `python3 scripts/test_migrations.py` (database rules, 291 checks)
- `python3 scripts/test_backup.py` and `python3 scripts/test_retention.py`
- `go vet ./... && go test ./...`
- `cd web && npm run check && npm run lint`

## Honest status
The database rules and their tests were run and pass. The Go code and this frontend were written without a Go/npm toolchain, so they have NOT been compiled or run yet. Expect to fix small errors on first run, and send them back. See `docs/IMPLEMENTATION-PLAN.md`.
