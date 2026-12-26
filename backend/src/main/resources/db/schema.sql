-- MySQL 8 schema exported from the running risk database on 2026-12-07.
-- No application rows, credentials, definers or source database qualifiers.
SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;

CREATE TABLE IF NOT EXISTS `SPRING_SESSION` (
  `PRIMARY_ID` char(36) NOT NULL,
  `SESSION_ID` char(36) NOT NULL,
  `CREATION_TIME` bigint NOT NULL,
  `LAST_ACCESS_TIME` bigint NOT NULL,
  `MAX_INACTIVE_INTERVAL` int NOT NULL,
  `EXPIRY_TIME` bigint NOT NULL,
  `PRINCIPAL_NAME` varchar(100) DEFAULT NULL,
  PRIMARY KEY (`PRIMARY_ID`),
  UNIQUE KEY `SPRING_SESSION_IX1` (`SESSION_ID`),
  KEY `SPRING_SESSION_IX2` (`EXPIRY_TIME`),
  KEY `SPRING_SESSION_IX3` (`PRINCIPAL_NAME`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci ROW_FORMAT=DYNAMIC;
CREATE TABLE IF NOT EXISTS `SPRING_SESSION_ATTRIBUTES` (
  `SESSION_PRIMARY_ID` char(36) NOT NULL,
  `ATTRIBUTE_NAME` varchar(200) NOT NULL,
  `ATTRIBUTE_BYTES` blob NOT NULL,
  PRIMARY KEY (`SESSION_PRIMARY_ID`,`ATTRIBUTE_NAME`),
  CONSTRAINT `SPRING_SESSION_ATTRIBUTES_FK` FOREIGN KEY (`SESSION_PRIMARY_ID`) REFERENCES `SPRING_SESSION` (`PRIMARY_ID`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci ROW_FORMAT=DYNAMIC;
CREATE TABLE IF NOT EXISTS `alert_channel` (
  `data_mode` enum('DEMO','LIVE') NOT NULL,
  `channel` varchar(16) NOT NULL,
  `enabled` tinyint(1) NOT NULL DEFAULT '0',
  `smtp_id` bigint DEFAULT NULL,
  `sender` varchar(254) DEFAULT NULL,
  `sender_name` varchar(150) DEFAULT NULL,
  `recipient` varchar(254) DEFAULT NULL,
  `destination` text,
  `credential` text,
  `revision` bigint NOT NULL DEFAULT '0',
  PRIMARY KEY (`data_mode`,`channel`),
  KEY `fk_channel_smtp` (`smtp_id`),
  CONSTRAINT `fk_channel_smtp` FOREIGN KEY (`smtp_id`) REFERENCES `smtp_service` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `alert_delivery` (
  `alert_id` bigint NOT NULL,
  `channel` varchar(16) NOT NULL,
  `data_mode` enum('DEMO','LIVE') NOT NULL,
  `config_revision` bigint NOT NULL,
  `state` enum('pending','sending','sent','failed','cancelled') NOT NULL DEFAULT 'pending',
  `attempts` int NOT NULL DEFAULT '0',
  `next_attempt` timestamp(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  `lease` varchar(36) DEFAULT NULL,
  `updated_at` timestamp(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`alert_id`,`channel`),
  KEY `ix_delivery_due` (`state`,`next_attempt`),
  KEY `fk_delivery_channel` (`data_mode`,`channel`),
  CONSTRAINT `fk_delivery_alert` FOREIGN KEY (`alert_id`) REFERENCES `risk_alert` (`id`),
  CONSTRAINT `fk_delivery_channel` FOREIGN KEY (`data_mode`, `channel`) REFERENCES `alert_channel` (`data_mode`, `channel`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `company_owned_source` (
  `source_id` bigint NOT NULL,
  `company_id` bigint NOT NULL,
  PRIMARY KEY (`source_id`),
  UNIQUE KEY `source_id` (`source_id`,`company_id`),
  KEY `company_id` (`company_id`),
  CONSTRAINT `company_owned_source_ibfk_1` FOREIGN KEY (`source_id`) REFERENCES `risk_source` (`id`),
  CONSTRAINT `company_owned_source_ibfk_2` FOREIGN KEY (`company_id`) REFERENCES `console_company` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `company_reader` (
  `user_id` bigint NOT NULL,
  `company_id` bigint NOT NULL,
  PRIMARY KEY (`user_id`,`company_id`),
  KEY `company_id` (`company_id`),
  CONSTRAINT `company_reader_ibfk_1` FOREIGN KEY (`user_id`) REFERENCES `console_user` (`id`),
  CONSTRAINT `company_reader_ibfk_2` FOREIGN KEY (`company_id`) REFERENCES `console_company` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `company_reader_rule_type` (
  `user_id` bigint NOT NULL,
  `company_id` bigint NOT NULL,
  `rule_type` int NOT NULL,
  PRIMARY KEY (`user_id`,`company_id`,`rule_type`),
  KEY `rule_type` (`rule_type`),
  CONSTRAINT `company_reader_rule_type_ibfk_1` FOREIGN KEY (`user_id`, `company_id`) REFERENCES `company_reader` (`user_id`, `company_id`) ON DELETE CASCADE,
  CONSTRAINT `company_reader_rule_type_ibfk_2` FOREIGN KEY (`rule_type`) REFERENCES `rule_schema` (`rule_type`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `company_reader_source` (
  `user_id` bigint NOT NULL,
  `company_id` bigint NOT NULL,
  `source_id` bigint NOT NULL,
  PRIMARY KEY (`user_id`,`source_id`),
  KEY `user_id` (`user_id`,`company_id`),
  KEY `source_id` (`source_id`,`company_id`),
  CONSTRAINT `company_reader_source_ibfk_1` FOREIGN KEY (`user_id`, `company_id`) REFERENCES `company_reader` (`user_id`, `company_id`) ON DELETE CASCADE,
  CONSTRAINT `company_reader_source_ibfk_2` FOREIGN KEY (`source_id`, `company_id`) REFERENCES `company_owned_source` (`source_id`, `company_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `console_company` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `data_mode` varchar(8) NOT NULL,
  `code` varchar(50) NOT NULL,
  `name` varchar(150) NOT NULL,
  `active` tinyint(1) NOT NULL DEFAULT '1',
  `products` json NOT NULL,
  `platforms` json NOT NULL,
  `max_mt4_sources` int NOT NULL DEFAULT '0',
  `max_mt5_sources` bigint NOT NULL,
  `revision` bigint NOT NULL DEFAULT '1',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_company_code` (`data_mode`,`code`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `console_policy` (
  `data_mode` varchar(8) NOT NULL,
  `timezone` varchar(80) NOT NULL DEFAULT 'UTC',
  `retention_days` int NOT NULL DEFAULT '90',
  `refresh_sec` int NOT NULL DEFAULT '30',
  `storm_per_min` int NOT NULL DEFAULT '60',
  `frontend_push` tinyint(1) NOT NULL DEFAULT '1',
  `sound` tinyint(1) NOT NULL DEFAULT '1',
  `desktop_notify` tinyint(1) NOT NULL DEFAULT '0',
  `revision` bigint NOT NULL DEFAULT '1',
  PRIMARY KEY (`data_mode`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `console_role` (
  `role_key` varchar(32) NOT NULL,
  `label` varchar(100) NOT NULL,
  `system_role` tinyint(1) NOT NULL DEFAULT '0',
  `revision` bigint NOT NULL DEFAULT '1',
  PRIMARY KEY (`role_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `console_role_grant` (
  `role_key` varchar(32) NOT NULL,
  `permission` varchar(40) NOT NULL,
  PRIMARY KEY (`role_key`,`permission`),
  CONSTRAINT `console_role_grant_ibfk_1` FOREIGN KEY (`role_key`) REFERENCES `console_role` (`role_key`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `console_role_menu` (
  `role_key` varchar(32) NOT NULL,
  `menu_key` varchar(48) NOT NULL,
  PRIMARY KEY (`role_key`,`menu_key`),
  CONSTRAINT `console_role_menu_ibfk_1` FOREIGN KEY (`role_key`) REFERENCES `console_role` (`role_key`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `console_user` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `username` varchar(120) NOT NULL,
  `password_hash` varchar(255) NOT NULL,
  `role` varchar(32) NOT NULL,
  `enabled` tinyint(1) NOT NULL DEFAULT '1',
  `revision` bigint NOT NULL DEFAULT '1',
  `display_name` varchar(120) NOT NULL DEFAULT '',
  `alert_popup` tinyint(1) NOT NULL DEFAULT '1',
  `alert_sound` tinyint(1) NOT NULL DEFAULT '0',
  `profile_revision` bigint NOT NULL DEFAULT '1',
  `custom_access` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`),
  UNIQUE KEY `username` (`username`),
  KEY `fk_console_user_role` (`role`),
  CONSTRAINT `fk_console_user_role` FOREIGN KEY (`role`) REFERENCES `console_role` (`role_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `console_user_grant` (
  `user_id` bigint NOT NULL,
  `permission` varchar(40) NOT NULL,
  PRIMARY KEY (`user_id`,`permission`),
  CONSTRAINT `console_user_grant_ibfk_1` FOREIGN KEY (`user_id`) REFERENCES `console_user` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `console_user_menu` (
  `user_id` bigint NOT NULL,
  `menu_key` varchar(48) NOT NULL,
  PRIMARY KEY (`user_id`,`menu_key`),
  CONSTRAINT `console_user_menu_ibfk_1` FOREIGN KEY (`user_id`) REFERENCES `console_user` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `console_user_guard` (
  `id` int NOT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `demo_account_alert_snapshot` (
  `source_id` bigint NOT NULL,
  `account_login` varchar(20) NOT NULL,
  `pending_count` int unsigned NOT NULL,
  `recent_alerts` json NOT NULL,
  PRIMARY KEY (`source_id`,`account_login`),
  CONSTRAINT `demo_account_alert_snapshot_ibfk_1` FOREIGN KEY (`source_id`) REFERENCES `risk_source` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `demo_attribution_record` (
  `kind` varchar(16) NOT NULL,
  `record_id` bigint NOT NULL,
  `revision` bigint NOT NULL DEFAULT '1',
  `definition` json NOT NULL,
  `deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`kind`,`record_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `demo_attribution_snapshot` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `payload` json NOT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS live_attribution_record (
  record_id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  kind VARCHAR(16) NOT NULL,
  revision BIGINT NOT NULL DEFAULT 1,
  definition JSON NOT NULL,
  deleted BOOLEAN NOT NULL DEFAULT FALSE
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS live_attribution_snapshot LIKE demo_attribution_snapshot;
CREATE TABLE IF NOT EXISTS `demo_import` (
  `dataset` varchar(80) NOT NULL,
  `sha256` char(64) NOT NULL,
  `imported_at` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`dataset`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `demo_report_detail` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `dataset` varchar(40) NOT NULL,
  `section_name` varchar(50) NOT NULL,
  `subject` varchar(200) NOT NULL,
  `query_params` json NOT NULL,
  `payload` json NOT NULL,
  PRIMARY KEY (`id`),
  KEY `ix_report_detail_subject` (`dataset`,`subject`,`section_name`,`id`),
  KEY `ix_report_detail_section` (`dataset`,`section_name`,`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `engine_inventory` (
  `source_id` bigint NOT NULL,
  `kind` varchar(20) NOT NULL,
  `item_key` varchar(180) NOT NULL,
  `payload` json NOT NULL,
  PRIMARY KEY (`source_id`,`kind`,`item_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `execution_quote` (
  `source_id` bigint NOT NULL,
  `symbol` varchar(128) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `time_micro` bigint NOT NULL,
  `sequence_no` decimal(20,0) NOT NULL,
  `bid` decimal(32,12) NOT NULL,
  `ask` decimal(32,12) NOT NULL,
  PRIMARY KEY (`source_id`,`symbol`,`time_micro`,`sequence_no`),
  CONSTRAINT `execution_quote_ibfk_1` FOREIGN KEY (`source_id`) REFERENCES `risk_source` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `flyway_schema_history` (
  `installed_rank` int NOT NULL,
  `version` varchar(50) DEFAULT NULL,
  `description` varchar(200) NOT NULL,
  `type` varchar(20) NOT NULL,
  `script` varchar(1000) NOT NULL,
  `checksum` int DEFAULT NULL,
  `installed_by` varchar(100) NOT NULL,
  `installed_on` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `execution_time` int NOT NULL,
  `success` tinyint(1) NOT NULL,
  PRIMARY KEY (`installed_rank`),
  KEY `flyway_schema_history_s_idx` (`success`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `liquidity_account` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `data_mode` varchar(8) NOT NULL,
  `demo_id` bigint DEFAULT NULL,
  `label` varchar(120) NOT NULL,
  `beginning` decimal(24,8) NOT NULL,
  `net_deposit` decimal(24,8) NOT NULL,
  `manual_current` decimal(24,8) DEFAULT NULL,
  `snapshot_equity` decimal(24,8) DEFAULT NULL,
  `margin_util_pct` decimal(16,8) DEFAULT NULL,
  `builtin` tinyint(1) NOT NULL DEFAULT '0',
  `removed` tinyint(1) NOT NULL DEFAULT '0',
  `revision` bigint NOT NULL DEFAULT '1',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_lp_demo` (`data_mode`,`demo_id`),
  KEY `ix_lp_mode` (`data_mode`,`removed`,`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `live_observation` (
  `source_id` bigint NOT NULL,
  `event_id` varchar(140) NOT NULL,
  `observed_at` datetime(6) NOT NULL,
  `kind` varchar(20) NOT NULL,
  `account_login` varchar(80) NOT NULL,
  `symbol` varchar(128) DEFAULT NULL,
  `payload` json NOT NULL,
  `input_hash` char(64) NOT NULL,
  PRIMARY KEY (`source_id`,`event_id`),
  KEY `ix_event_history` (`source_id`,`account_login`,`observed_at`),
  KEY `ix_event_window` (`source_id`,`observed_at`,`event_id`),
  KEY `ix_observation_account_kind` (`source_id`,`account_login`,`kind`,`observed_at`),
  CONSTRAINT `live_observation_ibfk_1` FOREIGN KEY (`source_id`) REFERENCES `risk_source` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `live_rule_template` (
  `source_id` bigint NOT NULL,
  `template_id` bigint NOT NULL,
  `template_revision` bigint NOT NULL,
  `rule_id` bigint DEFAULT NULL,
  `disabled_reason` varchar(200) DEFAULT NULL,
  `created_at` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`source_id`,`template_id`),
  UNIQUE KEY `rule_id` (`rule_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `mt5_history_cursor` (
  `partition_name` varchar(32) NOT NULL,
  `last_deal` decimal(20,0) NOT NULL DEFAULT '0',
  `through_deal` decimal(20,0) NOT NULL,
  `complete` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`partition_name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `quote_tick` (
  `source_id` bigint NOT NULL,
  `symbol` varchar(128) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  `time_micro` bigint NOT NULL,
  `sequence_no` bigint NOT NULL,
  `bid` decimal(32,12) NOT NULL,
  `ask` decimal(32,12) NOT NULL,
  PRIMARY KEY (`source_id`,`symbol`,`time_micro`,`sequence_no`),
  CONSTRAINT `quote_tick_ibfk_1` FOREIGN KEY (`source_id`) REFERENCES `risk_source` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `report_row` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `dataset` varchar(80) NOT NULL,
  `section_name` varchar(80) NOT NULL,
  `server_name` varchar(128) DEFAULT NULL,
  `account_login` varchar(80) DEFAULT NULL,
  `symbol` varchar(128) DEFAULT NULL,
  `group_name` varchar(200) DEFAULT NULL,
  `event_day` date DEFAULT NULL,
  `payload` json NOT NULL,
  PRIMARY KEY (`id`),
  KEY `ix_report_page` (`dataset`,`section_name`,`id`),
  KEY `ix_report_account` (`dataset`,`section_name`,`account_login`),
  KEY `ix_report_symbol` (`dataset`,`section_name`,`symbol`),
  KEY `ix_report_day` (`dataset`,`section_name`,`event_day`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `report_section` (
  `dataset` varchar(80) NOT NULL,
  `section_name` varchar(80) NOT NULL,
  `fields` json NOT NULL,
  PRIMARY KEY (`dataset`,`section_name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `risk_alert` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `source_id` bigint DEFAULT NULL,
  `rule_id` bigint DEFAULT NULL,
  `rule_type` int DEFAULT NULL,
  `status` varchar(12) NOT NULL,
  `priority` varchar(12) DEFAULT NULL,
  `summary` text NOT NULL,
  `account_login` varchar(80) DEFAULT NULL,
  `symbol` varchar(128) DEFAULT NULL,
  `occurred_at` datetime(6) NOT NULL,
  `revision` bigint NOT NULL DEFAULT '1',
  `note` varchar(2000) DEFAULT NULL,
  `handled_by` varchar(120) DEFAULT NULL,
  `detail` json NOT NULL,
  `data_mode` varchar(8) NOT NULL DEFAULT 'DEMO',
  `source_fields` json DEFAULT NULL,
  `decision_at` datetime(6) DEFAULT NULL,
  `received_at` datetime(6) NOT NULL DEFAULT (utc_timestamp(6)),
  PRIMARY KEY (`id`),
  KEY `ix_alert_time` (`occurred_at`,`id`),
  KEY `ix_alert_queue` (`status`,`occurred_at`,`id`),
  KEY `ix_alert_source_time` (`source_id`,`occurred_at`,`id`),
  KEY `ix_alert_mode_queue` (`data_mode`,`status`,`occurred_at`,`id`),
  KEY `ix_alert_mode_id` (`data_mode`,`id`),
  KEY `ix_alert_retention` (`data_mode`,`received_at`,`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `risk_audit` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `actor` varchar(120) NOT NULL,
  `action` varchar(48) NOT NULL,
  `entity_id` varchar(120) NOT NULL,
  `menu` varchar(64) NOT NULL DEFAULT '',
  `feature` varchar(96) NOT NULL DEFAULT '',
  `detail` varchar(1000) NOT NULL DEFAULT '',
  `created_at` timestamp(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  `data_mode` varchar(8) NOT NULL DEFAULT 'DEMO',
  PRIMARY KEY (`id`),
  KEY `ix_audit_mode` (`data_mode`,`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `risk_exposure_limit` (
  `data_mode` varchar(8) NOT NULL,
  `core_symbol` varchar(128) NOT NULL,
  `limit_usd` decimal(26,6) DEFAULT NULL,
  `revision` bigint NOT NULL DEFAULT '0',
  PRIMARY KEY (`data_mode`,`core_symbol`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `risk_rule` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `source_id` bigint NOT NULL,
  `rule_type` int NOT NULL,
  `name` varchar(200) NOT NULL,
  `enabled` tinyint(1) NOT NULL,
  `priority` varchar(12) NOT NULL,
  `revision` bigint NOT NULL DEFAULT '1',
  `config` json NOT NULL,
  PRIMARY KEY (`id`),
  KEY `rule_type` (`rule_type`),
  KEY `ix_rule` (`source_id`,`enabled`,`rule_type`),
  CONSTRAINT `risk_rule_ibfk_1` FOREIGN KEY (`source_id`) REFERENCES `risk_source` (`id`),
  CONSTRAINT `risk_rule_ibfk_2` FOREIGN KEY (`rule_type`) REFERENCES `rule_schema` (`rule_type`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `risk_setting` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `kind` varchar(32) NOT NULL,
  `revision` bigint NOT NULL DEFAULT '1',
  `config` json NOT NULL,
  `data_mode` varchar(8) NOT NULL DEFAULT 'DEMO',
  `changed_at` datetime(6) DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `ix_setting_kind` (`kind`,`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `risk_source` (
  `id` bigint NOT NULL,
  `name` varchar(120) NOT NULL,
  `platform` varchar(16) NOT NULL,
  `mode` varchar(8) NOT NULL,
  `last_success_at` datetime(6) DEFAULT NULL,
  `last_error` varchar(120) DEFAULT NULL,
  `source_as_of` datetime(6) DEFAULT NULL,
  `deal_cursor` json DEFAULT NULL,
  `intake` varchar(12) NOT NULL DEFAULT 'managed',
  `active` tinyint(1) NOT NULL DEFAULT '1',
  `revision` bigint NOT NULL DEFAULT '1',
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `manager_api_source` (
  `source_id` bigint NOT NULL,
  `endpoint` varchar(2048) NOT NULL,
  `credential` text,
  `server_name` varchar(120) NOT NULL,
  `server_address` varchar(255) DEFAULT NULL,
  `server_zone` varchar(80) NOT NULL,
  PRIMARY KEY (`source_id`),
  CONSTRAINT `manager_api_source_fk` FOREIGN KEY (`source_id`) REFERENCES `risk_source` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `mt5_snapshot_source` (
  `source_id` bigint NOT NULL,
  `jdbc_url` varchar(2048) NOT NULL,
  `username` varchar(255) NOT NULL,
  `password_credential` text NOT NULL,
  `ssl_mode` varchar(20) NOT NULL DEFAULT '',
  `server_zone` varchar(80) NOT NULL,
  PRIMARY KEY (`source_id`),
  CONSTRAINT `mt5_snapshot_source_fk` FOREIGN KEY (`source_id`) REFERENCES `risk_source` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `native_quote_source` (
  `feed_id` tinyint unsigned NOT NULL,
  `source_id` bigint NOT NULL,
  `host` varchar(255) NOT NULL,
  `port` int unsigned NOT NULL,
  `login_credential` text NOT NULL,
  `password_credential` text NOT NULL,
  `server_name` varchar(120) NOT NULL,
  `symbols` text NOT NULL,
  `updated_at` datetime(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`feed_id`),
  KEY `ix_native_quote_source` (`source_id`),
  CONSTRAINT `native_quote_source_fk` FOREIGN KEY (`source_id`) REFERENCES `risk_source` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `routing_rule` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `data_mode` enum('DEMO','LIVE') NOT NULL,
  `prototype_id` bigint DEFAULT NULL,
  `revision` bigint NOT NULL DEFAULT '1',
  `deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_routing_seed` (`data_mode`,`prototype_id`),
  KEY `ix_routing_current` (`data_mode`,`deleted`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `routing_rule_version` (
  `rule_id` bigint NOT NULL,
  `revision` bigint NOT NULL,
  `definition` json NOT NULL,
  `deleted` tinyint(1) NOT NULL DEFAULT '0',
  `actor` varchar(128) NOT NULL,
  `effective_at` timestamp(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`rule_id`,`revision`),
  CONSTRAINT `routing_rule_version_ibfk_1` FOREIGN KEY (`rule_id`) REFERENCES `routing_rule` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `rule_clone_request` (
  `request_id` char(36) NOT NULL,
  `actor` varchar(120) NOT NULL,
  `data_mode` varchar(8) NOT NULL,
  `signature` binary(32) NOT NULL,
  `result` json DEFAULT NULL,
  PRIMARY KEY (`request_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `rule_evaluation` (
  `rule_id` bigint NOT NULL,
  `revision` bigint NOT NULL,
  `evaluated_at` datetime(6) NOT NULL,
  PRIMARY KEY (`rule_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `rule_schema` (
  `rule_type` int NOT NULL,
  `definition` json NOT NULL,
  PRIMARY KEY (`rule_type`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `rule_trigger` (
  `rule_id` bigint NOT NULL,
  `revision` bigint NOT NULL,
  `dimension_key` varchar(220) NOT NULL,
  `sent_at` datetime(6) NOT NULL,
  `sent_count` int NOT NULL,
  `metric` varchar(100) NOT NULL,
  `cycle_key` varchar(180) DEFAULT NULL,
  PRIMARY KEY (`rule_id`,`revision`,`dimension_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `smtp_company` (
  `service_id` bigint NOT NULL,
  `company_id` bigint NOT NULL,
  PRIMARY KEY (`service_id`,`company_id`),
  KEY `fk_smtp_company_company` (`company_id`),
  CONSTRAINT `fk_smtp_company_company` FOREIGN KEY (`company_id`) REFERENCES `console_company` (`id`),
  CONSTRAINT `fk_smtp_company_service` FOREIGN KEY (`service_id`) REFERENCES `smtp_service` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `smtp_service` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `data_mode` varchar(8) NOT NULL,
  `name` varchar(150) NOT NULL,
  `host` varchar(253) NOT NULL,
  `port` int NOT NULL,
  `use_tls` tinyint(1) NOT NULL,
  `smtp_user` varchar(254) NOT NULL,
  `encrypted_password` text,
  `verified_senders` json NOT NULL,
  `revision` bigint NOT NULL DEFAULT '1',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_smtp_name` (`data_mode`,`name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `source_registry_guard` (
  `id` int NOT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS `source_snapshot` (
  `source_id` bigint NOT NULL,
  `kind` varchar(32) NOT NULL,
  `item_key` varchar(160) NOT NULL,
  `account_login` varchar(80) DEFAULT NULL,
  `symbol` varchar(128) DEFAULT NULL,
  `payload` json NOT NULL,
  PRIMARY KEY (`source_id`,`kind`,`item_key`),
  CONSTRAINT `source_snapshot_ibfk_1` FOREIGN KEY (`source_id`) REFERENCES `risk_source` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE OR REPLACE ALGORITHM=UNDEFINED SQL SECURITY DEFINER VIEW `demo_trade` AS select `report_row`.`dataset` AS `dataset`,`report_row`.`server_name` AS `server_name`,`report_row`.`account_login` AS `account_login`,`report_row`.`symbol` AS `symbol`,`report_row`.`group_name` AS `group_name`,`report_row`.`event_day` AS `event_day`,`report_row`.`section_name` AS `section_name`,`report_row`.`payload` AS `payload`,json_unquote(json_extract(`report_row`.`payload`,'$.country')) AS `country`,json_unquote(json_extract(`report_row`.`payload`,'$.direction')) AS `direction`,cast(json_unquote(json_extract(`report_row`.`payload`,'$.volume')) as decimal(28,8)) AS `lots`,cast(json_unquote(json_extract(`report_row`.`payload`,'$.profitUsd')) as decimal(28,8)) AS `gross_usd`,cast(json_unquote(json_extract(`report_row`.`payload`,'$.profit')) as decimal(28,8)) AS `profit`,cast(json_unquote(json_extract(`report_row`.`payload`,'$.commission')) as decimal(28,8)) AS `commission`,cast(json_unquote(json_extract(`report_row`.`payload`,'$.fee')) as decimal(28,8)) AS `fee`,cast(json_unquote(json_extract(`report_row`.`payload`,'$.swap')) as decimal(28,8)) AS `swap`,cast(json_unquote(json_extract(`report_row`.`payload`,'$.usdFactor')) as decimal(28,10)) AS `usd_factor` from `report_row` where ((`report_row`.`dataset` in ('hub-open','hub-report')) and (`report_row`.`section_name` = 'positions'));
CREATE TABLE IF NOT EXISTS demo_trade_projection AS SELECT * FROM demo_trade WHERE FALSE;

CREATE OR REPLACE ALGORITHM=UNDEFINED SQL SECURITY DEFINER VIEW `retained_risk_alert` AS select `a`.`id` AS `id`,`a`.`source_id` AS `source_id`,`a`.`rule_id` AS `rule_id`,`a`.`rule_type` AS `rule_type`,`a`.`status` AS `status`,`a`.`priority` AS `priority`,`a`.`summary` AS `summary`,`a`.`account_login` AS `account_login`,`a`.`symbol` AS `symbol`,`a`.`occurred_at` AS `occurred_at`,`a`.`revision` AS `revision`,`a`.`note` AS `note`,`a`.`handled_by` AS `handled_by`,`a`.`detail` AS `detail`,`a`.`data_mode` AS `data_mode`,`a`.`source_fields` AS `source_fields`,`a`.`decision_at` AS `decision_at`,`a`.`received_at` AS `received_at` from (`risk_alert` `a` join `console_policy` `p` on((`p`.`data_mode` = `a`.`data_mode`))) where (((`a`.`data_mode` = 'DEMO') and (`a`.`source_fields` is not null)) or (`a`.`received_at` >= (utc_timestamp(6) + interval -(`p`.`retention_days`) day)));

CREATE OR REPLACE ALGORITHM=UNDEFINED SQL SECURITY DEFINER VIEW `visible_company_source` AS
SELECT g.user_id, g.source_id, g.company_id
FROM company_reader_source g
JOIN console_company c ON c.id=g.company_id AND c.active
JOIN risk_source s ON s.id=g.source_id AND s.active AND s.mode=c.data_mode
WHERE JSON_CONTAINS(c.products, JSON_QUOTE('RG'))
  AND JSON_CONTAINS(c.platforms, JSON_QUOTE(s.platform));

CREATE OR REPLACE ALGORITHM=UNDEFINED SQL SECURITY DEFINER VIEW `alert_console` AS select `a`.`id` AS `id`,`a`.`data_mode` AS `data_mode`,`a`.`source_id` AS `source_id`,`a`.`rule_type` AS `rule_type`,`a`.`status` AS `status`,`a`.`priority` AS `priority`,`a`.`summary` AS `summary`,`a`.`account_login` AS `account_login`,`a`.`symbol` AS `symbol`,`a`.`occurred_at` AS `occurred_at`,`a`.`revision` AS `revision`,`a`.`note` AS `note`,`a`.`handled_by` AS `handled_by`,coalesce(json_value(`a`.`source_fields`, '$.product' returning char(512)),'RG') AS `product`,if((`a`.`source_fields` is null),`s`.`name`,json_value(`a`.`source_fields`, '$.dataSourceName' returning char(512))) AS `source_name`,if((`a`.`source_fields` is null),`s`.`platform`,json_value(`a`.`source_fields`, '$.platform' returning char(512))) AS `platform`,if((`a`.`source_fields` is null),json_value(`rs`.`definition`, '$.nameEn' returning char(512)),json_value(`a`.`source_fields`, '$.ruleTypeName' returning char(512))) AS `rule_type_name`,if((`a`.`source_fields` is null),coalesce(json_value(`a`.`detail`, '$.rule.name' returning char(512)),`r`.`name`),json_value(`a`.`source_fields`, '$.ruleName' returning char(512))) AS `rule_name`,if((`a`.`source_fields` is null),`a`.`account_login`,json_value(`a`.`source_fields`, '$.tradeAccount' returning char(512))) AS `trade_account`,if((`a`.`source_fields` is null),json_value(`a`.`detail`, '$.event.name' returning char(512)),json_value(`a`.`source_fields`, '$.accountName' returning char(512))) AS `account_name`,if((`a`.`source_fields` is null),json_value(`a`.`detail`, '$.event.group' returning char(512)),json_value(`a`.`source_fields`, '$.groupName' returning char(512))) AS `group_name`,if((`a`.`source_fields` is null),json_value(`a`.`detail`, '$.event.currency' returning char(512)),json_value(`a`.`source_fields`, '$.currency' returning char(512))) AS `currency`,if((`a`.`source_fields` is null),json_value(`a`.`detail`, '$.metric' returning char(512)),json_value(`a`.`source_fields`, '$.valueText' returning char(512))) AS `value_text`,json_value(`a`.`source_fields`, '$.serverTime' returning char(512)) AS `server_time`,json_value(`a`.`source_fields`, '$.tzLabel' returning char(512)) AS `server_zone`,json_value(`a`.`source_fields`, '$.assignee' returning char(512)) AS `assignee`,(case when (`a`.`revision` = 1) then json_value(`a`.`source_fields`, '$.handledAt' returning char(512)) else date_format(`a`.`decision_at`,'%Y-%m-%d %H:%i:%s') end) AS `handled_at` from (((`retained_risk_alert` `a` left join `risk_source` `s` on(((`s`.`id` = `a`.`source_id`) and (`s`.`mode` = `a`.`data_mode`)))) left join `risk_rule` `r` on(((`r`.`id` = `a`.`rule_id`) and (`r`.`source_id` = `a`.`source_id`)))) left join `rule_schema` `rs` on((`rs`.`rule_type` = `a`.`rule_type`)));

CREATE OR REPLACE ALGORITHM=UNDEFINED SQL SECURITY DEFINER VIEW `visible_company_rule_type` AS select `s`.`user_id` AS `user_id`,`s`.`source_id` AS `source_id`,`t`.`rule_type` AS `rule_type` from (`visible_company_source` `s` join `company_reader_rule_type` `t` on(((`t`.`user_id` = `s`.`user_id`) and (`t`.`company_id` = `s`.`company_id`))));

SET FOREIGN_KEY_CHECKS = 1;

CREATE TABLE IF NOT EXISTS native_quote_feed (
  id tinyint PRIMARY KEY,
  owner varchar(36) NOT NULL,
  generation varchar(36) NOT NULL,
  state varchar(32) NOT NULL,
  heartbeat datetime(3) NOT NULL,
  subscribed int NOT NULL DEFAULT 0,
  tick_count bigint NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS native_quote_tick (
  generation varchar(36) NOT NULL,
  seq bigint NOT NULL,
  symbol varchar(128) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  received_ms bigint NOT NULL,
  broker_ms bigint NOT NULL,
  bid double NOT NULL,
  ask double NOT NULL,
  PRIMARY KEY(generation,seq),
  KEY quote_window(generation,symbol,broker_ms),
  KEY quote_expiry(received_ms)
);

CREATE TABLE IF NOT EXISTS mt5_opening_valuation (
  source_id bigint NOT NULL,
  day_start datetime(3) NOT NULL,
  position_key varchar(100) NOT NULL,
  lots decimal(28,8) NOT NULL,
  profit_usd double NOT NULL,
  quote_at datetime(3) NOT NULL,
  PRIMARY KEY(source_id,day_start,position_key)
);

CREATE TABLE IF NOT EXISTS rule_scan_coverage (
  rule_id bigint NOT NULL PRIMARY KEY,
  revision bigint NOT NULL,
  evaluated_at datetime(3) NOT NULL,
  coverage json NOT NULL
);

CREATE TABLE IF NOT EXISTS native_quote_subscription (
  symbol varchar(128) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL PRIMARY KEY,
  generation varchar(36) NOT NULL,
  state varchar(32) NOT NULL
);

CREATE TABLE IF NOT EXISTS native_feed_symbol (
  feed_id tinyint NOT NULL,
  symbol varchar(128) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  generation varchar(36) NOT NULL,
  state varchar(32) NOT NULL,
  PRIMARY KEY(feed_id,symbol)
);
CREATE TABLE IF NOT EXISTS native_quote_symbol_cache (
  feed_id tinyint NOT NULL PRIMARY KEY,
  symbols json NOT NULL,
  cached_at datetime(3) NOT NULL
);
