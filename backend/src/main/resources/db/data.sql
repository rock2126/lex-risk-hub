-- Built-in reference and Demo configuration exported from the current risk database.
-- Existing settings are preserved; users and business records are not exported.

INSERT INTO `console_role` (`role_key`, `label`, `system_role`, `revision`) VALUES ('ADMIN','管理员',1,1) ON DUPLICATE KEY UPDATE `role_key`=`console_role`.`role_key`;

-- Editable role templates are installed before the first user only. An operator may
-- delete one or reuse its key for a restricted role that also starts at revision 1.
INSERT IGNORE INTO `console_role` (`role_key`, `label`, `system_role`, `revision`)
SELECT template.role_key, template.label, 0, 1
FROM (
  SELECT 'BOSS' AS role_key, '老板' AS label
  UNION ALL SELECT 'OPERATOR', '运营'
  UNION ALL SELECT 'DEVELOPER', '开发'
  UNION ALL SELECT 'GUEST', '访客'
) template
WHERE NOT EXISTS (SELECT 1 FROM console_user);

INSERT IGNORE INTO `console_role_grant` (`role_key`, `permission`)
SELECT r.role_key, g.permission
FROM `console_role` r
JOIN (
  SELECT 'BOSS' AS role_key, 'DASHBOARD_READ' AS permission
  UNION ALL SELECT 'BOSS', 'REPORT_READ'
  UNION ALL SELECT 'BOSS', 'ALERT_READ'
  UNION ALL SELECT 'BOSS', 'RULE_READ'
  UNION ALL SELECT 'BOSS', 'AUDIT_READ'
  UNION ALL SELECT 'OPERATOR', 'DASHBOARD_READ'
  UNION ALL SELECT 'OPERATOR', 'REPORT_READ'
  UNION ALL SELECT 'OPERATOR', 'ROUTING_WRITE'
  UNION ALL SELECT 'OPERATOR', 'LIMIT_WRITE'
  UNION ALL SELECT 'OPERATOR', 'LP_WRITE'
  UNION ALL SELECT 'OPERATOR', 'ALERT_READ'
  UNION ALL SELECT 'OPERATOR', 'ALERT_WRITE'
  UNION ALL SELECT 'OPERATOR', 'RULE_READ'
  UNION ALL SELECT 'OPERATOR', 'RULE_WRITE'
  UNION ALL SELECT 'OPERATOR', 'SETTING_READ'
  UNION ALL SELECT 'OPERATOR', 'SETTING_WRITE'
  UNION ALL SELECT 'OPERATOR', 'SOURCE_READ'
  UNION ALL SELECT 'DEVELOPER', 'DASHBOARD_READ'
  UNION ALL SELECT 'DEVELOPER', 'REPORT_READ'
  UNION ALL SELECT 'DEVELOPER', 'ALERT_READ'
  UNION ALL SELECT 'DEVELOPER', 'RULE_READ'
  UNION ALL SELECT 'DEVELOPER', 'RULE_WRITE'
  UNION ALL SELECT 'DEVELOPER', 'SOURCE_READ'
  UNION ALL SELECT 'DEVELOPER', 'SOURCE_WRITE'
  UNION ALL SELECT 'DEVELOPER', 'SETTING_READ'
  UNION ALL SELECT 'DEVELOPER', 'SETTING_WRITE'
  UNION ALL SELECT 'DEVELOPER', 'AUDIT_READ'
  UNION ALL SELECT 'DEVELOPER', 'POLICY_READ'
  UNION ALL SELECT 'DEVELOPER', 'POLICY_WRITE'
  UNION ALL SELECT 'GUEST', 'DASHBOARD_READ'
  UNION ALL SELECT 'GUEST', 'REPORT_READ'
  UNION ALL SELECT 'GUEST', 'ALERT_READ'
) g ON g.role_key = r.role_key
WHERE r.revision = 1 AND NOT EXISTS (SELECT 1 FROM console_user);

INSERT IGNORE INTO `console_role_menu` (`role_key`, `menu_key`)
SELECT r.role_key, m.menu_key
FROM `console_role` r
JOIN (
  SELECT 'GUEST' AS role_key, 'dashboard' AS menu_key
  UNION ALL SELECT 'GUEST', 'alerts'
  UNION ALL SELECT 'GUEST', 'hub-risk'
  UNION ALL SELECT 'GUEST', 'hub-currency'
  UNION ALL SELECT 'GUEST', 'hub-symrisk'
  UNION ALL SELECT 'GUEST', 'hub-daily'
) m ON m.role_key = r.role_key
WHERE r.revision = 1 AND NOT EXISTS (SELECT 1 FROM console_user);

-- Company readers have a fixed, source-scoped read-only role, including on new installs.
INSERT INTO `console_role` (`role_key`, `label`, `system_role`, `revision`)
VALUES ('COMPANY_READER','公司风控只读',1,1)
ON DUPLICATE KEY UPDATE `system_role`=1;

INSERT IGNORE INTO `console_role_grant` (`role_key`, `permission`)
VALUES ('COMPANY_READER','ALERT_READ'), ('COMPANY_READER','RULE_READ');

INSERT INTO `console_user_guard` (`id`) VALUES (1) ON DUPLICATE KEY UPDATE `id`=`console_user_guard`.`id`;

INSERT INTO `source_registry_guard` (`id`) VALUES (1) ON DUPLICATE KEY UPDATE `id`=`source_registry_guard`.`id`;

INSERT INTO `console_policy` (`data_mode`, `timezone`, `retention_days`, `refresh_sec`, `storm_per_min`, `frontend_push`, `sound`, `desktop_notify`, `revision`) VALUES ('DEMO','UTC',90,30,60,1,1,0,1) ON DUPLICATE KEY UPDATE `data_mode`=`console_policy`.`data_mode`;

INSERT INTO `console_policy` (`data_mode`, `timezone`, `retention_days`, `refresh_sec`, `storm_per_min`, `frontend_push`, `sound`, `desktop_notify`, `revision`) VALUES ('LIVE','UTC',90,30,60,1,1,0,1) ON DUPLICATE KEY UPDATE `data_mode`=`console_policy`.`data_mode`;

INSERT INTO `demo_attribution_record` (`kind`, `record_id`, `revision`, `definition`, `deleted`) VALUES ('events',501,1,'{\"id\": 501, \"note\": \"Moved VIP book B→A\", \"login\": 16001042, \"lpKey\": null, \"server\": \"MT5-Live-01\", \"createdAt\": \"2026-11-04 05:26:45\", \"createdBy\": \"manager\", \"direction\": \"B2A\", \"eventTime\": \"2026-11-04 05:26:45\", \"anchorSource\": \"eod_approx\", \"groupPattern\": null, \"fractionAfter\": 1, \"symbolPattern\": null, \"transferredLots\": 8.5, \"anchorFloatingUsd\": -1240.5}',0) ON DUPLICATE KEY UPDATE `record_id`=`demo_attribution_record`.`record_id`;

INSERT INTO `demo_attribution_record` (`kind`, `record_id`, `revision`, `definition`, `deleted`) VALUES ('events',502,1,'{\"id\": 502, \"note\": \"Batch A-book migration\", \"login\": null, \"lpKey\": null, \"server\": null, \"createdAt\": \"2026-11-22 05:26:45\", \"createdBy\": \"admin\", \"direction\": \"B2A\", \"eventTime\": \"2026-11-22 05:26:45\", \"anchorSource\": \"manual\", \"groupPattern\": \"real\\\\USD\\\\A\", \"fractionAfter\": 1, \"symbolPattern\": null, \"transferredLots\": 42, \"anchorFloatingUsd\": 5820}',0) ON DUPLICATE KEY UPDATE `record_id`=`demo_attribution_record`.`record_id`;

INSERT INTO `demo_attribution_record` (`kind`, `record_id`, `revision`, `definition`, `deleted`) VALUES ('events',503,1,'{\"id\": 503, \"note\": \"Partial gold back to B\", \"login\": null, \"lpKey\": null, \"server\": null, \"createdAt\": \"2026-12-01 05:26:45\", \"createdBy\": \"manager\", \"direction\": \"A2B\", \"eventTime\": \"2026-12-01 05:26:45\", \"anchorSource\": \"live_snap\", \"groupPattern\": null, \"fractionAfter\": 0.5, \"symbolPattern\": \"XAUUSD\", \"transferredLots\": 3.2, \"anchorFloatingUsd\": -410}',0) ON DUPLICATE KEY UPDATE `record_id`=`demo_attribution_record`.`record_id`;

INSERT INTO `demo_attribution_record` (`kind`, `record_id`, `revision`, `definition`, `deleted`) VALUES ('logs',1001,1,'{\"id\": 1001, \"note\": \"B-book default (all to B)\", \"login\": null, \"server\": null, \"source\": \"manual\", \"eventId\": null, \"closedAt\": null, \"closedBy\": null, \"createdAt\": \"2026-05-18 05:26:45\", \"createdBy\": \"admin\", \"fractionA\": 0, \"effectiveTo\": null, \"groupPattern\": \"*\\\\B\", \"effectiveFrom\": \"2026-05-18 05:26:45\", \"symbolPattern\": null, \"securityPattern\": null}',0) ON DUPLICATE KEY UPDATE `record_id`=`demo_attribution_record`.`record_id`;

INSERT INTO `demo_attribution_record` (`kind`, `record_id`, `revision`, `definition`, `deleted`) VALUES ('logs',1002,1,'{\"id\": 1002, \"note\": \"A-book groups → 100% A\", \"login\": null, \"server\": null, \"source\": \"manual\", \"eventId\": null, \"closedAt\": null, \"closedBy\": null, \"createdAt\": \"2026-05-18 05:26:45\", \"createdBy\": \"admin\", \"fractionA\": 1, \"effectiveTo\": null, \"groupPattern\": \"*\\\\A\", \"effectiveFrom\": \"2026-05-18 05:26:45\", \"symbolPattern\": null, \"securityPattern\": null}',0) ON DUPLICATE KEY UPDATE `record_id`=`demo_attribution_record`.`record_id`;

INSERT INTO `demo_attribution_record` (`kind`, `record_id`, `revision`, `definition`, `deleted`) VALUES ('logs',1003,1,'{\"id\": 1003, \"note\": \"Metals 50% hedged\", \"login\": null, \"server\": null, \"source\": \"manual\", \"eventId\": null, \"closedAt\": null, \"closedBy\": null, \"createdAt\": \"2026-09-05 05:26:45\", \"createdBy\": \"admin\", \"fractionA\": 0.5, \"effectiveTo\": null, \"groupPattern\": null, \"effectiveFrom\": \"2026-09-05 05:26:45\", \"symbolPattern\": null, \"securityPattern\": \"Metals\"}',0) ON DUPLICATE KEY UPDATE `record_id`=`demo_attribution_record`.`record_id`;

INSERT INTO `demo_attribution_record` (`kind`, `record_id`, `revision`, `definition`, `deleted`) VALUES ('logs',1004,1,'{\"id\": 1004, \"note\": \"Gold tighter hedge\", \"login\": null, \"server\": null, \"source\": \"manual\", \"eventId\": null, \"closedAt\": null, \"closedBy\": null, \"createdAt\": \"2026-10-20 05:26:45\", \"createdBy\": \"manager\", \"fractionA\": 0.75, \"effectiveTo\": null, \"groupPattern\": null, \"effectiveFrom\": \"2026-10-20 05:26:45\", \"symbolPattern\": \"XAUUSD\", \"securityPattern\": null}',0) ON DUPLICATE KEY UPDATE `record_id`=`demo_attribution_record`.`record_id`;

INSERT INTO `demo_attribution_record` (`kind`, `record_id`, `revision`, `definition`, `deleted`) VALUES ('logs',1005,1,'{\"id\": 1005, \"note\": \"VIP account → A\", \"login\": 16001042, \"server\": \"MT5-Live-01\", \"source\": \"manual\", \"eventId\": null, \"closedAt\": null, \"closedBy\": null, \"createdAt\": \"2026-11-04 05:26:45\", \"createdBy\": \"manager\", \"fractionA\": 1, \"effectiveTo\": null, \"groupPattern\": null, \"effectiveFrom\": \"2026-11-04 05:26:45\", \"symbolPattern\": null, \"securityPattern\": null}',0) ON DUPLICATE KEY UPDATE `record_id`=`demo_attribution_record`.`record_id`;

INSERT INTO `demo_attribution_record` (`kind`, `record_id`, `revision`, `definition`, `deleted`) VALUES ('logs',1006,1,'{\"id\": 1006, \"note\": \"Index partial hedge\", \"login\": null, \"server\": null, \"source\": \"manual\", \"eventId\": null, \"closedAt\": null, \"closedBy\": null, \"createdAt\": \"2026-11-20 05:26:45\", \"createdBy\": \"manager\", \"fractionA\": 0.25, \"effectiveTo\": null, \"groupPattern\": null, \"effectiveFrom\": \"2026-11-20 05:26:45\", \"symbolPattern\": null, \"securityPattern\": \"Indices\"}',0) ON DUPLICATE KEY UPDATE `record_id`=`demo_attribution_record`.`record_id`;

INSERT INTO `demo_attribution_record` (`kind`, `record_id`, `revision`, `definition`, `deleted`) VALUES ('logs',1007,1,'{\"id\": 1007, \"note\": \"VIP groups → 30% A (hybrid)\", \"login\": null, \"server\": null, \"source\": \"manual\", \"eventId\": null, \"closedAt\": null, \"closedBy\": null, \"createdAt\": \"2026-10-05 05:26:45\", \"createdBy\": \"admin\", \"fractionA\": 0.3, \"effectiveTo\": null, \"groupPattern\": \"*\\\\VIP\", \"effectiveFrom\": \"2026-10-05 05:26:45\", \"symbolPattern\": null, \"securityPattern\": null}',0) ON DUPLICATE KEY UPDATE `record_id`=`demo_attribution_record`.`record_id`;

INSERT INTO risk_source(id,name,platform,mode,intake,active) VALUES (103,'MT5 DB Snapshot','MT5','LIVE','managed',1) ON DUPLICATE KEY UPDATE name=IF(risk_source.name='MT5 快照',VALUES(name),risk_source.name),id=risk_source.id;

INSERT INTO alert_channel(data_mode,channel) VALUES ('DEMO','email') ON DUPLICATE KEY UPDATE channel=alert_channel.channel;

INSERT INTO alert_channel(data_mode,channel) VALUES ('DEMO','http') ON DUPLICATE KEY UPDATE channel=alert_channel.channel;

INSERT INTO alert_channel(data_mode,channel) VALUES ('DEMO','lark') ON DUPLICATE KEY UPDATE channel=alert_channel.channel;

INSERT INTO alert_channel(data_mode,channel) VALUES ('DEMO','slack') ON DUPLICATE KEY UPDATE channel=alert_channel.channel;

INSERT INTO alert_channel(data_mode,channel) VALUES ('DEMO','teams') ON DUPLICATE KEY UPDATE channel=alert_channel.channel;

INSERT INTO alert_channel(data_mode,channel) VALUES ('DEMO','telegram') ON DUPLICATE KEY UPDATE channel=alert_channel.channel;

INSERT INTO alert_channel(data_mode,channel) VALUES ('LIVE','email') ON DUPLICATE KEY UPDATE channel=alert_channel.channel;

INSERT INTO alert_channel(data_mode,channel) VALUES ('LIVE','http') ON DUPLICATE KEY UPDATE channel=alert_channel.channel;

INSERT INTO alert_channel(data_mode,channel) VALUES ('LIVE','lark') ON DUPLICATE KEY UPDATE channel=alert_channel.channel;

INSERT INTO alert_channel(data_mode,channel) VALUES ('LIVE','slack') ON DUPLICATE KEY UPDATE channel=alert_channel.channel;

INSERT INTO alert_channel(data_mode,channel) VALUES ('LIVE','teams') ON DUPLICATE KEY UPDATE channel=alert_channel.channel;

INSERT INTO alert_channel(data_mode,channel) VALUES ('LIVE','telegram') ON DUPLICATE KEY UPDATE channel=alert_channel.channel;


-- Spring Session stores the principal class name in the serialized security context.
DELETE s FROM SPRING_SESSION s
JOIN SPRING_SESSION_ATTRIBUTES a ON a.SESSION_PRIMARY_ID = s.PRIMARY_ID
WHERE a.ATTRIBUTE_NAME = 'SPRING_SECURITY_CONTEXT'
  AND LOCATE(_binary'com.vts.lex.risk.security.ConsoleIdentity', a.ATTRIBUTE_BYTES) > 0;
