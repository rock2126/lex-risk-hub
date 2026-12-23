-- Queries worth running through DBCode "Explain" (Pro). Table/index names are from
-- backend/src/main/resources/db/schema.sql. Expect index use as noted; "ALL" = full scan.
USE lex;

-- 1. Alert queue paging (index ix_alert_queue: status, occurred_at, id)
EXPLAIN SELECT id, summary, occurred_at FROM risk_alert
WHERE status = 'pending' ORDER BY occurred_at DESC, id DESC LIMIT 50;

-- 2. Alerts per source over time (ix_alert_source_time)
EXPLAIN SELECT COUNT(*) FROM risk_alert
WHERE source_id = 103 AND occurred_at >= NOW() - INTERVAL 1 DAY;

-- 3. Report page by section (ix_report_page)
EXPLAIN SELECT id, account_login, symbol FROM report_row
WHERE dataset = 'hub-report' AND section_name = 'positions' ORDER BY id LIMIT 100;

-- 4. Report filter by account (ix_report_account)
EXPLAIN SELECT * FROM report_row
WHERE dataset = 'hub-report' AND section_name = 'positions' AND account_login = '10001';

-- 5. Report filter by day (ix_report_day)
EXPLAIN SELECT symbol, COUNT(*) FROM report_row
WHERE dataset = 'hub-report' AND section_name = 'positions'
  AND event_day BETWEEN CURDATE() - INTERVAL 7 DAY AND CURDATE() GROUP BY symbol;

-- 6. Live observation window per source (ix_event_window)
EXPLAIN SELECT * FROM live_observation
WHERE source_id = 103 AND observed_at >= NOW() - INTERVAL 1 HOUR ORDER BY observed_at, event_id;

-- 7. Per-account observation history (ix_observation_account_kind)
EXPLAIN SELECT * FROM live_observation
WHERE source_id = 103 AND account_login = '10001' AND kind = 'close' ORDER BY observed_at DESC LIMIT 100;

-- 8. Quote ticks lookup (PK: source_id, symbol, time_micro, sequence_no)
EXPLAIN SELECT * FROM quote_tick
WHERE source_id = 103 AND symbol = 'EURUSD' AND time_micro >= 0 ORDER BY time_micro LIMIT 1000;

-- 9. Delivery retry scan (ix_delivery_due)
EXPLAIN SELECT * FROM alert_delivery WHERE state = 'pending' AND next_attempt <= NOW();

-- Tip: replace literals with real values, then use EXPLAIN ANALYZE for actual timings.
-- Red flags: type=ALL, key=NULL, "Using filesort" on large tables, rows >> LIMIT.
