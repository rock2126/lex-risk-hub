-- Built-in reference and Demo configuration exported from the current risk database.
-- Existing settings are preserved; users and business records are not exported.

INSERT INTO `console_role` (`role_key`, `label`, `system_role`, `revision`) VALUES ('ADMIN','管理员',1,1) ON DUPLICATE KEY UPDATE `role_key`=`console_role`.`role_key`;

INSERT INTO `console_role` (`role_key`, `label`, `system_role`, `revision`) VALUES ('COMPANY_READER','公司风控只读',1,1) ON DUPLICATE KEY UPDATE `role_key`=`console_role`.`role_key`;

INSERT INTO `console_role` (`role_key`, `label`, `system_role`, `revision`) VALUES ('VIEWER','只读用户',1,1) ON DUPLICATE KEY UPDATE `role_key`=`console_role`.`role_key`;

INSERT INTO `console_role_grant` (`role_key`, `permission`) VALUES ('COMPANY_READER','ALERT_READ') ON DUPLICATE KEY UPDATE `role_key`=`console_role_grant`.`role_key`;

INSERT INTO `console_role_grant` (`role_key`, `permission`) VALUES ('COMPANY_READER','RULE_READ') ON DUPLICATE KEY UPDATE `role_key`=`console_role_grant`.`role_key`;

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
