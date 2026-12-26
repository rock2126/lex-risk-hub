package com.mt5.lex.risk;

import jakarta.annotation.PostConstruct;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

@Component
@Order(Ordered.HIGHEST_PRECEDENCE)
public class SchemaMigration {
  private final JdbcTemplate jdbc;

  public SchemaMigration(JdbcTemplate jdbc) {
    this.jdbc = jdbc;
  }

  @PostConstruct
  public void migrate() {
    ensureColumn("risk_source", "history_scan_due", "DATETIME(6) NULL");
    ensureColumn("mt5_history_cursor", "scan_attempt", "DATETIME(6) NULL");
    ensureColumn("mt5_history_cursor", "scan_after", "DECIMAL(20,0) NOT NULL DEFAULT 0");
    ensureColumn("mt5_history_cursor", "scan_through", "DECIMAL(20,0) NOT NULL DEFAULT 0");
    ensureColumn("mt5_history_cursor", "scan_version", "BIGINT NOT NULL DEFAULT 0");
    // Match JSON string ordering for the two default UTC sorts, including the id tie-break.
    ensureColumn("report_row", "report_time_key", """
        VARBINARY(128) GENERATED ALWAYS AS (CASE
          WHEN dataset='hub-report' AND section_name='positions' THEN payload->>'$.closeTimeUtc'
          WHEN dataset='hub-balance' AND section_name='rows' THEN payload->>'$.dealTimeUtc'
        END) VIRTUAL
        """);
    if (jdbc.queryForObject("""
        SELECT COUNT(*) FROM information_schema.STATISTICS WHERE TABLE_SCHEMA=DATABASE()
        AND TABLE_NAME='report_row' AND INDEX_NAME='ix_report_time'
        """, Integer.class) == 0)
      jdbc.execute("CREATE INDEX ix_report_time ON report_row(dataset,section_name,report_time_key DESC,id)");
    ensureColumn("risk_audit", "menu", "VARCHAR(64) NOT NULL DEFAULT ''");
    ensureColumn("risk_audit", "feature", "VARCHAR(96) NOT NULL DEFAULT ''");
    ensureColumn("risk_audit", "detail", "VARCHAR(1000) NOT NULL DEFAULT ''");
    ensureColumn("console_user", "custom_access", "TINYINT(1) NOT NULL DEFAULT 0");
    jdbc.execute(
        """
        CREATE TABLE IF NOT EXISTS `console_role_menu` (
          `role_key` varchar(32) NOT NULL,
          `menu_key` varchar(48) NOT NULL,
          PRIMARY KEY (`role_key`,`menu_key`),
          CONSTRAINT `console_role_menu_ibfk_1` FOREIGN KEY (`role_key`) REFERENCES `console_role` (`role_key`) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
        """);
    jdbc.execute(
        """
        CREATE TABLE IF NOT EXISTS `console_user_grant` (
          `user_id` bigint NOT NULL,
          `permission` varchar(40) NOT NULL,
          PRIMARY KEY (`user_id`,`permission`),
          CONSTRAINT `console_user_grant_ibfk_1` FOREIGN KEY (`user_id`) REFERENCES `console_user` (`id`) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
        """);
    jdbc.execute(
        """
        CREATE TABLE IF NOT EXISTS `console_user_menu` (
          `user_id` bigint NOT NULL,
          `menu_key` varchar(48) NOT NULL,
          PRIMARY KEY (`user_id`,`menu_key`),
          CONSTRAINT `console_user_menu_ibfk_1` FOREIGN KEY (`user_id`) REFERENCES `console_user` (`id`) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
        """);
  }

  private void ensureColumn(String table, String column, String definition) {
    Integer count =
        jdbc.queryForObject(
            """
            SELECT COUNT(*) FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = ? AND COLUMN_NAME = ?
            """,
            Integer.class,
            table,
            column);
    if (count != null && count == 0) {
      jdbc.execute("ALTER TABLE `" + table + "` ADD COLUMN `" + column + "` " + definition);
    }
  }
}
