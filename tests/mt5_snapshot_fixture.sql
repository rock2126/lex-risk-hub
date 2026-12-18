CREATE DATABASE snapshot;
CREATE DATABASE risk_test;
CREATE USER 'snapshot_reader'@'%' IDENTIFIED BY 'fixture_reader';
GRANT SELECT ON snapshot.* TO 'snapshot_reader'@'%';
CREATE USER 'risk_test'@'%' IDENTIFIED BY 'fixture_writer';
GRANT ALL ON risk_test.* TO 'risk_test'@'%';
USE snapshot;
CREATE TABLE mt5_accounts (Login bigint PRIMARY KEY, Balance decimal(20,2), Equity decimal(20,2),
    Margin double, MarginFree double, MarginLevel double, Credit double, Profit double, Floating double);
CREATE TABLE mt5_users (Login bigint PRIMARY KEY, `Group` varchar(100), Country varchar(30));
CREATE TABLE mt5_groups (`Group` varchar(100) PRIMARY KEY, Currency varchar(10));
CREATE TABLE mt5_symbols (Symbol varchar(30) PRIMARY KEY, Point double, CurrencyBase varchar(10), CurrencyProfit varchar(10));
CREATE TABLE mt5_positions (Position bigint PRIMARY KEY, Login bigint, Symbol varchar(30), Action int,
    VolumeExt bigint, PriceOpen double, PriceCurrent double, Profit double, Storage double, PriceSL double,
    PriceTP double, ContractSize double, TimeCreateMsc datetime(3), TimeUpdateMsc datetime(3), RateProfit double);
CREATE TABLE mt5_orders (`Order` bigint PRIMARY KEY, Login bigint, Symbol varchar(30), Type int,
    PriceOrder double, VolumeCurrentExt bigint, TimeSetupMsc datetime(3));
CREATE TABLE mt5_deals_2026 (Deal bigint PRIMARY KEY, PositionID bigint, Login bigint, Symbol varchar(30),
    Action int, Entry int, Reason int, Price double, VolumeExt bigint, VolumeClosedExt bigint, Profit double,
    Commission double, Storage double, Fee double, TimeMsc datetime(3), ContractSize double,
    RateProfit double, PricePosition double, PriceSL double, PriceTP double);
INSERT INTO mt5_accounts VALUES (7,10000,10000,100,9900,10000,0,0,0);
INSERT INTO mt5_users VALUES (7,'real','test');
INSERT INTO mt5_groups VALUES ('real','USD');
INSERT INTO mt5_symbols VALUES ('EURUSD',0.00001,'EUR','USD');
INSERT INTO mt5_positions VALUES (8,7,'EURUSD',0,100000000,1.05,1.06,100,0,0,0,100000,
    '2026-01-05 12:00:00','2026-01-05 12:00:30',1);
INSERT INTO mt5_deals_2026 VALUES (10,8,7,'EURUSD',0,0,0,1.05,100000000,0,0,0,0,0,
    '2026-01-05 12:00:00',100000,1,0,0,0);

ALTER TABLE mt5_deals_2026 ADD `Order` bigint DEFAULT 0 INVISIBLE, ADD Digits int DEFAULT 5 INVISIBLE,
    ADD Comment varchar(80) DEFAULT '' INVISIBLE;
CREATE TABLE mt5_orders_2025 LIKE mt5_orders;
CREATE TABLE mt5_orders_2026 LIKE mt5_orders;

ALTER TABLE mt5_users ADD Name varchar(100) DEFAULT '' INVISIBLE;
ALTER TABLE mt5_symbols ADD Description varchar(100) DEFAULT 'Euro' INVISIBLE,
    ADD Digits int DEFAULT 5 INVISIBLE, ADD ContractSize double DEFAULT 100000 INVISIBLE;
ALTER TABLE mt5_deals_2026 ADD Gateway varchar(80) DEFAULT '' INVISIBLE,
    ADD VolumeGatewayExt bigint DEFAULT 0 INVISIBLE;
ALTER TABLE mt5_positions ADD Comment varchar(80) DEFAULT '' INVISIBLE;
