# AGENTS.md — POS Lite, Serabi Ngampin No. 76

**Primary reference:** `docs/PROJECT-CONTEXT.md` (master context). If any document here conflicts with it, the master context wins; report the conflict, do not silently choose.

## Stack (fixed, do not replace without owner approval)
Go backend · SQLite · Svelte + TypeScript · Tailwind CSS · Biome (version not finalized).
The frontend talks to the backend through an API only. It never touches SQLite.

## Hard rules
1. Do not invent requirements, features, or business defaults. Unknown is never zero.
2. Financial records (sales, payments, refunds, expenses, settlements) are never deleted. Corrections are reversal/adjustment records that reference the original.
3. Money = integer Rupiah. IDs = UUID. SQLite: foreign_keys=ON, WAL, transactions for related writes.
4. Business validation lives in the Go backend. The frontend is never trusted.
5. Every requirement is tagged CONFIRMED / TECHNICAL RECOMMENDATION / UNDECIDED / OUT OF SCOPE (see docs/REQUIREMENTS.md). Never promote UNDECIDED without owner approval.
6. Do not implement behavior listed in docs/REQUIREMENTS.md section "UNDECIDED". Ask the owner one question at a time, only when that behavior is actually needed.
7. Products, toppings, prices, payment methods are data, never hardcoded.
8. Do not claim a feature is done until it is implemented, tested against real DB results, and documented.

## Workflow
Inspect repo → follow `docs/IMPLEMENTATION-PLAN.md` milestone order → after each milestone: run tests, check regressions, update docs, report done vs remaining.

## Doc map
- docs/PROJECT-CONTEXT.md — master context (verbatim owner document)
- docs/REQUIREMENTS.md — classified requirement register
- docs/DECISIONS.md — technical decisions + open business questions
- docs/DATABASE-DESIGN.md — draft entities (not final)
- docs/IMPLEMENTATION-PLAN.md — milestones and acceptance criteria

## Money rules (owner decisions, do not reinterpret)
Discounts reduce OWN income only. The owner receives the money; payments made directly to the neighbour are not owner cash, sales or obligation. Refunds are separate linked records that reverse the corresponding amount. Neighbour settlements are all-or-nothing, never expenses. Full model: docs/DATABASE-DESIGN.md. Assumptions awaiting owner awareness: docs/DECISIONS.md section D.

## Verify before claiming anything works
python3 scripts/test_migrations.py && python3 scripts/test_backup.py && python3 scripts/test_retention.py
On a machine with Go: go mod tidy && go vet ./... && go test ./...
