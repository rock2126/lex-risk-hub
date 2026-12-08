# MT4 交易表
CREATE TABLE IF NOT EXISTS `mt4_trades` (
  `LOGIN` int(11) NOT NULL COMMENT "",
  `OPEN_TIME` datetime NOT NULL COMMENT "",
  `TICKET` int(11) NOT NULL COMMENT "",
  `SERVER_ID` int(11) NOT NULL COMMENT "",
  `SYMBOL` char(48) NOT NULL COMMENT "",
  `DIGITS` int(11) NOT NULL COMMENT "",
  `CMD` int(11) NOT NULL COMMENT "",
  `VOLUME` int(11) NOT NULL COMMENT "",
  `OPEN_PRICE` double NOT NULL COMMENT "",
  `SL` double NOT NULL COMMENT "",
  `TP` double NOT NULL COMMENT "",
  `CLOSE_TIME` datetime NOT NULL COMMENT "",
  `EXPIRATION` datetime NOT NULL COMMENT "",
  `REASON` int(11) NOT NULL DEFAULT "0" COMMENT "",
  `CONV_RATE1` double NOT NULL COMMENT "",
  `CONV_RATE2` double NOT NULL COMMENT "",
  `COMMISSION` double NOT NULL COMMENT "",
  `COMMISSION_AGENT` double NOT NULL COMMENT "",
  `SWAPS` double NOT NULL COMMENT "",
  `CLOSE_PRICE` double NOT NULL COMMENT "",
  `PROFIT` double NOT NULL COMMENT "",
  `TAXES` double NOT NULL COMMENT "",
  `COMMENT` char(96) NOT NULL COMMENT "",
  `INTERNAL_ID` int(11) NOT NULL COMMENT "",
  `MARGIN_RATE` double NOT NULL COMMENT "",
  `TIMESTAMP` int(11) NOT NULL COMMENT "",
  `MAGIC` int(11) NOT NULL DEFAULT "0" COMMENT "",
  `GW_VOLUME` int(11) NOT NULL DEFAULT "0" COMMENT "",
  `GW_OPEN_PRICE` int(11) NOT NULL DEFAULT "0" COMMENT "",
  `GW_CLOSE_PRICE` int(11) NOT NULL DEFAULT "0" COMMENT "",
  `MODIFY_TIME` datetime NOT NULL COMMENT ""
) ENGINE=OLAP
PRIMARY KEY(`LOGIN`, `OPEN_TIME`, `TICKET`, `SERVER_ID`)
PARTITION BY date_trunc('month', `OPEN_TIME`)
DISTRIBUTED BY HASH(`LOGIN`) BUCKETS 16
ORDER BY(`LOGIN`, `CLOSE_TIME`, `CMD`, `OPEN_TIME`, `TICKET`)
PROPERTIES (
  "replication_num" = "3",
  "compression" = "LZ4",
  "fast_schema_evolution" = "true",
  "enable_persistent_index" = "true",
  "bloom_filter_columns" = "TICKET"
);


# MT4 用户表
CREATE TABLE IF NOT EXISTS mt4_users (
  `LOGIN` int(11) NOT NULL COMMENT "",
  `SERVER_ID` int(11) NOT NULL COMMENT "",
  `GROUP` char(48) NOT NULL COMMENT "",
  `ENABLE` int(11) NOT NULL COMMENT "",
  `ENABLE_CHANGE_PASS` int(11) NOT NULL COMMENT "",
  `ENABLE_READONLY` int(11) NOT NULL COMMENT "",
  `ENABLE_OTP` int(11) NOT NULL DEFAULT "0" COMMENT "",
  `PASSWORD_PHONE` char(96) NOT NULL COMMENT "",
  `NAME` varchar(384) NOT NULL COMMENT "",
  `COUNTRY` char(96) NOT NULL COMMENT "",
  `CITY` char(96) NOT NULL COMMENT "",
  `STATE` char(96) NOT NULL COMMENT "",
  `ZIPCODE` char(48) NOT NULL COMMENT "",
  `ADDRESS` varchar(384) NOT NULL COMMENT "",
  `LEAD_SOURCE` char(96) NOT NULL DEFAULT "" COMMENT "",
  `PHONE` char(96) NOT NULL COMMENT "",
  `EMAIL` char(144) NOT NULL COMMENT "",
  `COMMENT` char(192) NOT NULL COMMENT "",
  `ID` char(96) NOT NULL COMMENT "",
  `STATUS` char(48) NOT NULL COMMENT "",
  `REGDATE` datetime NOT NULL COMMENT "",
  `LASTDATE` datetime NOT NULL COMMENT "",
  `LEVERAGE` int(11) NOT NULL COMMENT "",
  `AGENT_ACCOUNT` int(11) NOT NULL COMMENT "",
  `TIMESTAMP` int(11) NOT NULL COMMENT "",
  `BALANCE` double NOT NULL COMMENT "",
  `PREVMONTHBALANCE` double NOT NULL COMMENT "",
  `PREVBALANCE` double NOT NULL COMMENT "",
  `CREDIT` double NOT NULL COMMENT "",
  `INTERESTRATE` double NOT NULL COMMENT "",
  `TAXES` double NOT NULL COMMENT "",
  `SEND_REPORTS` int(11) NOT NULL COMMENT "",
  `MQID` bigint(20) NOT NULL DEFAULT "0" COMMENT "",
  `USER_COLOR` int(11) NOT NULL COMMENT "",
  `EQUITY` double NOT NULL DEFAULT "0" COMMENT "",
  `MARGIN` double NOT NULL DEFAULT "0" COMMENT "",
  `MARGIN_LEVEL` double NOT NULL DEFAULT "0" COMMENT "",
  `MARGIN_FREE` double NOT NULL DEFAULT "0" COMMENT "",
  `CURRENCY` char(48) NOT NULL DEFAULT "" COMMENT "",
  `MODIFY_TIME` datetime NOT NULL COMMENT ""
)
PRIMARY KEY (LOGIN, SERVER_ID)
DISTRIBUTED BY HASH(LOGIN) BUCKETS 3
ORDER BY(LOGIN, SERVER_ID)
PROPERTIES (
  "replication_num" = "3",
  "enable_persistent_index" = "true",
  "fast_schema_evolution" = "true",
  "compression" = "LZ4"
);

# Symbol Config
CREATE TABLE IF NOT EXISTS `symbol_config` (
  `symbol` varchar(48) NOT NULL COMMENT "",
  `contract_size` decimal(20, 8) NOT NULL COMMENT "",
  `quote_currency_rate` decimal(20, 8) NOT NULL COMMENT ""
) ENGINE=OLAP 
PRIMARY KEY(`symbol`)
DISTRIBUTED BY HASH(`symbol`)
PROPERTIES (
"compression" = "LZ4",
"enable_persistent_index" = "true",
"fast_schema_evolution" = "true",
"replicated_storage" = "true",
"replication_num" = "3"
);

# MT4 交易品种保证金配置表
CREATE TABLE IF NOT EXISTS `symbolsecurities` (
  `symbol` varchar(48) NOT NULL COMMENT "",
  `securities` varchar(96) NOT NULL COMMENT "",
  `updatetime` datetime NOT NULL COMMENT ""
) ENGINE=OLAP 
PRIMARY KEY(`symbol`)
DISTRIBUTED BY HASH(`symbol`)
PROPERTIES (
"compression" = "LZ4",
"enable_persistent_index" = "true",
"fast_schema_evolution" = "true",
"replicated_storage" = "true",
"replication_num" = "3"
);
