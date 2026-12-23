-- Read-only MySQL user for DBCode / MCP / AI agents.
-- Run once as root:  docker compose exec db mysql -uroot -p < docs/dbcode/readonly-user.sql
-- Replace the password before running. Do not commit real passwords.
-- Sensitive tables are intentionally NOT granted:
--   console_user (password_hash), SPRING_SESSION*, alert_channel (credential),
--   smtp_service (encrypted_password), risk_source / manager_api_source /
--   mt5_snapshot_source / native_quote_source (credentials).

CREATE USER IF NOT EXISTS 'lex_ro'@'%' IDENTIFIED BY 'CHANGE_ME_STRONG_PASSWORD'
  WITH MAX_USER_CONNECTIONS 5 MAX_QUERIES_PER_HOUR 0;

GRANT SELECT ON lex.report_row            TO 'lex_ro'@'%';
GRANT SELECT ON lex.report_section        TO 'lex_ro'@'%';
GRANT SELECT ON lex.demo_report_detail    TO 'lex_ro'@'%';
GRANT SELECT ON lex.risk_alert            TO 'lex_ro'@'%';
GRANT SELECT ON lex.alert_delivery        TO 'lex_ro'@'%';
GRANT SELECT ON lex.risk_rule             TO 'lex_ro'@'%';
GRANT SELECT ON lex.risk_setting          TO 'lex_ro'@'%';
GRANT SELECT ON lex.risk_audit            TO 'lex_ro'@'%';
GRANT SELECT ON lex.risk_exposure_limit   TO 'lex_ro'@'%';
GRANT SELECT ON lex.live_observation      TO 'lex_ro'@'%';
GRANT SELECT ON lex.live_rule_template    TO 'lex_ro'@'%';
GRANT SELECT ON lex.routing_rule          TO 'lex_ro'@'%';
GRANT SELECT ON lex.rule_evaluation       TO 'lex_ro'@'%';
GRANT SELECT ON lex.rule_trigger          TO 'lex_ro'@'%';
GRANT SELECT ON lex.rule_schema           TO 'lex_ro'@'%';
GRANT SELECT ON lex.engine_inventory      TO 'lex_ro'@'%';
GRANT SELECT ON lex.execution_quote       TO 'lex_ro'@'%';
GRANT SELECT ON lex.quote_tick            TO 'lex_ro'@'%';
GRANT SELECT ON lex.source_snapshot       TO 'lex_ro'@'%';
GRANT SELECT ON lex.liquidity_account     TO 'lex_ro'@'%';
GRANT SELECT ON lex.mt5_history_cursor    TO 'lex_ro'@'%';
GRANT SELECT ON lex.rule_scan_coverage    TO 'lex_ro'@'%';

-- EXPLAIN needs only SELECT. Verify:
SHOW GRANTS FOR 'lex_ro'@'%';
