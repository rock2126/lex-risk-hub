
# MT5 交易系统概念

## 概述

MT5 是成熟的交易平台，本身不包含桥接功能，但提供了灵活的**网关(Gateway)** 和 **数据源(Data Feed)** 配置，可以对接各种 LP（流动性提供商）。

- **PXM 桥**：All-in-one 方案，聚合所有 LP、管理订单、订单聚合
- **OneZero LiquidityHub**：流动性桥，提供报价和交易执行

> 官方文档：<https://support.metaquotes.net/zh/docs/mt5/platform/administration/admin_gateways>

---

## 核心架构

```
                        ┌─────────────────┐
                        │   LP / 流动性    │
                        │  (OneZero Hub)  │
                        └────────┬────────┘
                                 │
              ┌──────────────────┼──────────────────┐
              │                  │                  │
              ▼                  │                  ▼
┌─────────────────────┐          │      ┌─────────────────────┐
│    Data Feeds       │          │      │     Gateways        │
│    （数据源）        │          │      │     （网关）         │
├─────────────────────┤          │      ├─────────────────────┤
│  报价 (Quotes)    │            │      │    交易 (Trading)   │
│  - Tick 数据        │          │      │  - 订单路由          │
│  - 市场深度 (Book)   │          │      │  - 成交执行          │
│  - 只读，单向接收    │          │      │  - 双向通信          │
└─────────────────────┘          │      └─────────────────────┘
              │                  │                  │
              ▼                  ▼                  ▼
        ┌─────────────────────────────────────────────┐
        │              MT5 Server                     │
        │         (撮合引擎 + 风控)                    │
        └─────────────────────────────────────────────┘
```

---

## 两大模块对比

| 模块 | 功能 | 数据方向 | 配置位置 |
|------|------|----------|----------|
| **Data Feeds** | 接收**报价**（Ticks / Books） | 单向：LP → MT5 | Administrator → Data Feeds |
| **Gateways** | 执行**交易**（订单 / 成交） | 双向：MT5 ⇄ LP | Administrator → Gateways |

---

## 配置模式

| 模式 | Data Feed | Gateway | 说明 |
| ------ | ----------- | --------- | ------ |
| **只接报价** | ✅ OneZero | ❌ | 用真实行情，订单内部撮合 (B-Book) |
| **只接交易** | ❌ | ✅ OneZero | 用自有行情，订单外发执行 (A-Book) |
| **都接** | ✅ OneZero | ✅ OneZero | 完整对接，生产标准配置 |

---

## 当前环境配置

### Data Feeds 数据源

| 数据源 | 状态 | Ticks | Books | 说明 |
|--------|------|-------|-------|------|
| **Bifu** | 🔘 离线 | 97 | 95 | OneZero 报价源（生产用） |
| **MetaTrader 5 Demo Feeder** | 🟢 在线 | 1,632,002 | 15 | 官方模拟报价（测试用） |

### 环境对比

| 环境 | Data Feed | Gateway | 说明 |
|------|-----------|---------|------|
| **测试服务器** | Demo Feeder | ❌ 未接 | 模拟行情，B-Book 内部撮合 |
| **生产服务器** | OneZero | ✅ OneZero | 真实行情，支持 A-Book 外发 |

> 注意区分两个"OneZero 接入"：上表是 **MT5 服务器控制台**的 Data Feed/Gateway 配置（交易外发路径）；另有 **pushgw 的 oneZero FIX 行情客户端**（`onezero_fix.enabled`，给自家前端推行情用），后者目前 develop/staging/main 三环境**全部禁用**，pushgw 的实际行情源是 MT5 WS（见下节）。

---

## 当前系统实现拓扑

围绕 MT5 的自研服务分层（截至 2026-07）：

```
  客户端 (App / Web)
       │
       ▼
  bifufx-api (Go/Kratos 微服务: payment / copytrade / pushgw / ...)
       │  gRPC（utils/mt5 客户端，按 login 号段做双服务器路由）
       ▼
  Envoy Gateway (mt-manager-api 统一入口)
       │  GRPCRoute 按 gRPC method 精确路由 / HTTPRoute 按 /api/v1/* 路径路由
       ▼
  python-mt5-connect (Python + Wine 容器，封装 Windows-only 的 MT5Manager DLL)
       │  按 MT5_SERVICE_MODE 拆成 12 个微服务:
       │  trade / query / admin / async / notice / quotes-kline / balance ...
       ▼
  MT5 Server（老牌照 + 新牌照，两台）
       │  Gateway / Data Feed
       ▼
  OneZero Hub ──► LP
```

关键实现事实：

- **python-mt5-connect**：gRPC 9001 + HTTP/WS 8080（FastAPI），连接池 + Redis 缓存。**MT5 Manager 服务器承受力弱**，任何改动必须先评估负载（心跳仅空闲连接、fallback 限频退避、K 线/DealGet 范围钳制、全量遍历必须走批量 API）
- **行情链路**：`quotes-kline` 实例（`MT5_PUMPING_MODE=symbols`）产生 tick → WS → pushgw（events/quotes 双连接）→ 前端；`notice` 实例（`mode=orders`）只推订单/成交/持仓事件，不产生 tick
- **飞单路径**：客户在 MT5 下单 → MT5 Gateway → OneZero → LP（这一段是 MT5 自身配置，不经过我们的代码）

---

## 双 MT5 服务器与账户迁移（新牌照）

老牌照 → 新牌照服务器迁移，2026-07 已合并进 bifufx-api develop：

| 机制 | 实现 |
| ------ | ------ |
| **服务器路由** | login 号段全局唯一，`IsNewServerLogin(login)` 判新老；`MT5Grpc*Routed` 系列按号段路由，覆盖开仓/平仓/改单/撤单/查询/KYC 同步（`utils/mt5/mt5_grpc_client_new.go`） |
| **账户标识** | `forex_account.mt5_server_id`（'new'/空）落库并暴露给前端区分新老服务器账户 |
| **迁移编排** | 编排器 + gocron 调度（`migration_enabled` / `migration_batch_cron`），手动触发走 `TriggerMigrationBatch` |
| **安全闸门** | `migration_allow_all_candidates` 默认 false——只迁 `mt5_migration_priority_list` 白名单内账户；新服务器总量上限 `new_server_max_accounts`（默认 25000，业务确认 25K） |
| **持仓处理** | 有持仓账户给过渡期 `migration_transition_days`（默认 14 天），到期强平后迁移 |
| **新开户分流** | `new_account_creation_enabled` 默认 false（新开户仍走老服务器号段），与迁移开关相互独立 |

---

## 行业角色：Broker 与流动性链条

Broker（券商/经纪商 如 Binance）是**散户和市场之间的中间商**——我们自己就是一家 FX broker。

```
┌──────────┐    ┌──────────────┐    ┌──────────────────┐    ┌──────────────┐
│ 散户客户  │ →  │ Broker (我们) │ →  │ 流动性桥          │ →  │ LP（上游）    │
│ MT5 下单 │    │ MT5 服务器    │    │ OneZero /        │    │ 银行/做市商/  │
│ 开户入金 │    │ KYC/出入金    │    │ Your Bourse 等   │    │ Prime of Prime│
└──────────┘    └──────────────┘    └──────────────────┘    └──────────────┘
```

| 角色 | 职责 | 我们代码里的对应物 |
| ------ | ------ | ------------------- |
| **散户客户** | 在 MT5 上开户、入金、下单 | bifufx-api 用户体系 |
| **Broker（我们）** | 提供交易账户/平台、KYC、出入金、杠杆点差配置；客户的名义对手方 | `python-mt5-connect` 管理的 MT5 服务器 |
| **流动性桥** | 技术中间件，报价聚合 + 订单路由 + A/B book 风控分流 | `pushgw` 对接的 OneZero |
| **LP** | 真正接单报价的上游：银行、非银做市商（XTX、Citadel Securities 等） | — |

### Broker 的两种盈利模式

- **A-Book（STP）**：客户单子原样甩给上游 LP 对冲，broker 只赚点差加成/佣金，不承担客户盈亏风险
- **B-Book（做市）**：broker 自己吃下客户单子不对冲，客户亏的就是 broker 赚的（统计上大部分散户亏钱，所以 B-Book 通常更赚，但有风险敞口）

实际运营基本都是**混合模式**：风控系统按客户盈利能力分流——赚钱的客户 A-Book 甩出去，亏钱的留在 B-Book。这正是 OneZero 这类桥的"风控与订单路由"功能存在的意义。

### 流动性桥厂商对比

同一赛道的主要玩家（均为 broker 与 LP 之间的桥/聚合层）：

| 厂商 | 说明 |
| ------ | ------ |
| **OneZero** | 我们生产在用，LiquidityHub 提供报价 + 交易执行 |
| **PrimeXM (PXM)** | All-in-one 方案，聚合 LP、订单管理与聚合 |
| **Your Bourse** | 英国公司（2018 年左右成立），MT4/MT5 桥 + FIX 流动性聚合 + A/B book 风控 + 微秒级撮合（LD4 机房托管）+ 监管报告（EMIR/MiFIR） |
| **Centroid** | 同类桥接与风控方案 |

> 各家 FIX 接入语义大同小异（Logon / MarketData / NewOrderSingle 等），但**边界行为差异不小**——比如 oneZero 错误密码返回 35=5 Logout、无效品种 281=3 拒绝。若评估换桥或多桥并行，conformance 测试需要重跑一遍。

---

## 术语解释

| 术语 | 说明 |
| ------ | ------ |
| **Broker** | 券商/经纪商，散户与市场之间的中间商（即我们自己） |
| **LP** | Liquidity Provider，流动性提供商 |
| **Prime of Prime** | 二级主经纪商，中小 broker 接入银行级流动性的中转层 |
| **A-Book** | 订单外发给 LP 执行，券商不承担风险（又称 STP） |
| **B-Book** | 订单内部撮合，券商做对手方 |
| **Tick** | 最小价格变动单位 |
| **Book** | 市场深度，买卖盘订单簿 |
| **飞单** | 订单外发给 LP 执行（A-Book） |
| **FIX** | Financial Information eXchange，金融行业标准通信协议 |

---

## 架构演进规划

> MT 暂时 bypass 不了，刚好可以往下探一下，远期直接 FIX 接 OZ hub 了不走 MT

### 当前阶段

目前无法绕过 MT5，所有交易必须经过 MT5 Server。趁此机会深入了解 MT5 底层机制。

### 远期目标

使用 **FIX 协议**直连 OneZero Hub，绕过 MT5，自建交易系统直接对接 LP。

```
【当前架构】                              【远期目标架构】
                                    
   客户端                                   客户端
      │                                       │
      ▼                                       ▼
  ┌────────┐                           ┌────────────┐
  │  MT5   │  ← 必须经过                │  自建系统   │  ← 自研撮合引擎
  └────────┘                           └────────────┘
      │                                       │
      ▼                                       │ FIX 协议
  ┌────────────┐                              ▼
  │  OZ Hub    │                        ┌────────────┐
  │ (OneZero)  │                        │  OZ Hub    │
  └────────────┘                        └────────────┘
      │                                       │
      ▼                                       ▼
     LP                                      LP
```

### 为什么要 bypass MT5？

| 原因 | 说明 |
| ------ | ------ |
| **成本** | MT5 授权费 + 流量费 |
| **灵活性** | 自建系统更可控，业务定制更灵活 |
| **延迟** | 少一跳，交易延迟更低 |
| **FIX 协议** | 行业标准协议，直连 LP 更高效 |

### FIX 协议简介

**FIX** (Financial Information eXchange) 是金融行业标准的电子通信协议，广泛用于：

- 交易执行（订单order/成交deal）
- 市场数据（行情/深度）
- 交易前后通信

你单子丢去哪就看那边的FIX的桥
直接用 FIX 对接 OneZero Hub，就不需要 MT5 作为中间层，可实现：

- 更低延迟
- 更高吞吐
- 更灵活的业务逻辑
