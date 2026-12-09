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
