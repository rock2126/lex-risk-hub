# DBCode setup (lex)

1. Publish the DB port locally only (do not commit): add to a *local* compose override
   `db: ports: ["127.0.0.1:13306:3306"]`, then `docker compose up -d db`.
2. Create the read-only user: `docs/dbcode/readonly-user.sql` (set a strong password first).
3. In DBCode add two MySQL connections to `127.0.0.1:13306`, database `lex`:
   - `lex-admin`: app user, for you only.
   - `lex-ro`: user `lex_ro`, **Read-only toggle ON**; use this one for MCP/AI.
4. Enable data masking for `account_login`, `payload`, `detail` on the `lex-ro` connection (Pro).
5. Run `docs/dbcode/explain-targets.sql` with Explain; fix any `type=ALL` / filesort hits.

## Findings (2026-12-23, local `lex-risk-st-db-1`, MySQL 8.0.46)

- All 9 queries in `explain-targets.sql` use an index; no full scans.
- Read-only user verified: SELECT works, DELETE and `console_user` access are denied.
- Real hotspot (performance_schema digest): `SELECT payload FROM engine_inventory WHERE source_id=?`
  in `RiskEngine.evaluate` — 2604 calls, 13.3M rows read, 40.9 s total, ~15.7 ms avg, about 85%
  of all SELECT time. It uses the PK but reloads and JSON-parses the whole inventory (~5k rows)
  on every rule evaluation. An index cannot help; the fix is in the app (cache per source and
  invalidate on `replaceSnapshotInventory` / inventory writes). `applySymbolPath` mutates rows
  and `LEX_API_REPLICAS` may be > 1, so a cache needs deep copies and cross-replica invalidation.
- Minor: `manager_api_source JOIN risk_source WHERE mode=? AND active` runs without an index
  (13.8k calls, tiny tables, ~5 s total); low priority.
