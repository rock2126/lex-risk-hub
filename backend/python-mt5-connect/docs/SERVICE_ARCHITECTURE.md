# python-mt5-connect — 多服务隔离架构

## 概述

将单体 `MT5Manager` gRPC 服务（70 RPCs）拆分为 12 个独立微服务，生产（main）每个服务 2 副本（develop 环境强制 1 副本），通过 **Envoy Gateway（K8s Gateway API）统一入口**对外暴露。

**核心原则**：Go 客户端只连接统一的网关（Gateway `mt-manager-api`，namespace `envoy-gateway`），**不感知后端服务拆分**，网关基于 gRPC method（GRPCRoute）/ HTTP path（HTTPRoute）路由到对应后端。

---

## 生产部署架构

### 服务清单

| 生产环境名称 | 服务模式 | 服务类型 | 节点 | 连接数 | 实现类 | 描述 |
|---|---|---|---|---|---|---|
| **mt-manager-api-cache** | query | 直连 + Pump(positions) | 2 | 10-20 | QueryService | GetUser/GetAllAccounts 等查询（Redis 缓存，GetPositions 走本地 PositionGet） |
| **mt-manager-api-common** | query | 直连 | 2 | 10-20 | QueryService | 历史数据查询、报表统计 |
| **mt-manager-api-trade** | trade | 直连 | 2 | 10-20 | TradeService | CreateOrder/ClosePosition/ModifyOrder 等交易 |
| **mt-manager-api-balance** | trade | 直连 | 2 | 5-10 | TradeService | Deposit/Withdraw/CreditDeposit/CreditWithdraw 资金操作（从 trade 拆出，DealerBalance 慢调用不占下单连接） |
| **mt-manager-api-trade-async** | async | 直连 | 2 | 5-10 | AsyncTradeService | 批量平仓、跟随开平仓 (Copy Trading) |
| **mt-manager-api-notice** | notification | pumping 长连接 | 2 | 1 | NotificationService | 订单成交、修改、关闭实时通知 |
| **mt-manager-api-notice-config** | notification | pumping 长连接 | 2 | 1 | NotificationService | 账户、账户组、产品配置变更通知 |
| **mt-manager-api-quotes-kline** | quotes | pumping 长连接 | 2 | 1 | QuotesService | GetKlines/GetTicks/GetLatestQuote 行情数据 |
| **mt-manager-api-admin** | admin | 直连 | 2 | 3-7 | AdminService | 用户创建、品种管理、点差配置 |
| **mt-manager-api-monitoring** | monitoring | 直连 | 2 | 1-2 | MonitoringService | 系统监控、健康检查、性能指标 |
| **mt-manager-api-config** | config | 直连 | 2 | 2-4 | ConfigService | 系统配置、产品配置管理 |
| **mt-manager-api-reports** | reports | 直连 | 2 | 1-2 | ReportsService | 交易报表、统计报表生成 |

### 两类服务对比

| 类型 | 连接方式 | MT5 连接数 | 特点 | 服务 |
|---|---|---|---|---|
| **Pumping 长连接** | 持久 pump 连接 | 1 per pod | 实时推送，不可水平扩展 | notice, notice-config, quotes-kline |
| **直连 + Pump(orders)** | ConnectionPool + Pump | 10-20 + 1 per pod | 查询请求-响应，GetPositions 走本地 PositionGet（无超时风险） | cache |
| **直连** | ConnectionPool | 1-20 per pod | 请求-响应，可水平扩展 | common, trade, trade-async, admin, monitoring, config, reports |

### 架构图

```
                          ┌──────────────────────────────────────┐
                          │   Envoy Gateway (K8s Gateway API)    │
                          │   Gateway: mt-manager-api            │
                          │                                      │
                          │  Go 客户端统一入口                    │
                          │  基于 GRPCRoute method 路由:          │
                          │  /mt5.MT5Manager/GetUser → cache     │
                          │  /mt5.MT5Manager/SendOrder → trade   │
                          │  /mt5.MT5Manager/GetKlines → quotes  │
                          └──────────────────┬───────────────────┘
                                             │
            ┌────────────────────────────────┼────────────────────────────────┐
            │                                │                                │
  ┌─────────▼──────────────────────┐  ┌──────▼───────────────────────┐  ┌─────▼──────────────────────────┐
  │  Pumping 长连接                 │  │  直连服务                     │  │  直连服务 (续)                  │
  │                                │  │                              │  │                                │
  │ mt-manager-api-notice (2)      │  │ mt-manager-api-cache (2)     │  │ mt-manager-api-admin (2)       │
  │  └ NotificationService        │  │  └ QueryService              │  │  └ AdminService                │
  │  └ pump conn ×1 (orders)      │  │  └ pool 10-20 + pump ×1     │  │  └ pool 3-7                    │
  │                                │  │                              │  │                                │
  │ mt-manager-api-notice-config(2)│  │ mt-manager-api-common (2)    │  │ mt-manager-api-monitoring (2)  │
  │  └ NotificationService        │  │  └ QueryService              │  │  └ MonitoringService           │
  │  └ pump conn ×1 (users)       │  │  └ pool 10-20               │  │  └ pool 1-2                    │
  │                                │  │                              │  │                                │
  │ mt-manager-api-quotes-kline(2) │  │ mt-manager-api-trade (2)     │  │ mt-manager-api-config (2)      │
  │  └ QuotesService              │  │  └ TradeService              │  │  └ ConfigService               │
  │  └ pump conn ×1 (symbols)     │  │  └ pool 10-20               │  │  └ pool 2-4                    │
  │                                │  │                              │  │                                │
  │                                │  │ mt-manager-api-trade-async(2)│  │ mt-manager-api-reports (2)     │
  │                                │  │  └ AsyncTradeService        │  │  └ ReportsService              │
  │                                │  │  └ pool 5-10               │  │  └ pool 1-2                    │
  └────────────────────────────────┘  └──────────────────────────────┘  └────────────────────────────────┘
```

---

## 各服务 RPC 详细映射

### 1. mt-manager-api-cache — 查询服务 (Redis 缓存)

**SERVICE_MODE**: `query` | **连接方式**: ConnectionPool 10-20 + Pump(orders) | **副本**: 2

缓存架构:

- `GetPositions`: Redis Cache → **Pump 本地 PositionGet（微秒级，无超时）** → Singleflight(PositionRequest) fallback
- `GetAllOrders` Opened/PendingOnly: Redis Cache → 并行执行 OrderRequestOpen + **Pump 本地 PositionGet**
- 其他方法: Redis Cache → Pool 直连 (UserRequest/UserAccountRequest 等)

`orders` pump 模式 = `PUMP_MODE_ORDERS | PUMP_MODE_POSITIONS`，同时支持持仓+订单事件并实时失效 Redis 缓存。

优先从 Redis 缓存读取，cache miss 时：`GetPositions` 和 `GetAllOrders` 持仓部分走 Pump 本地读取，其他方法通过连接池直连 MT5：

| RPC | 说明 | 缓存策略 |
|---|---|---|
| `GetUser` | 查询用户 | Redis TTL 300s |
| `GetAccount` | 查询账户(余额/净值) | Redis TTL 10s |
| `GetAllAccounts` | 所有账户 | Redis TTL 10s |
| `GetPositions` | 持仓列表 | Redis TTL 5s |
| `GetAllOrders` | 活跃订单/挂单/历史订单 | Opened/Pending TTL 10s；历史按天缓存 |
| `GetUsersFromGroup` | 查询组内用户 | Redis TTL 300s |
| `GetUsersTotal` | 用户总数 | Redis TTL 300s |
| `GetSymbol` | 单个品种详情 | Redis TTL 3600s |
| `GetAllSymbols` | 所有交易品种 | Redis TTL 3600s |
| `GetAllGroups` | 所有交易组 | Redis TTL 3600s |

**扩展策略**: 无状态，可水平扩展

### 2. mt-manager-api-common — 查询服务 (直连)

**SERVICE_MODE**: `query` | **连接方式**: ConnectionPool 10-20 | **副本**: 2

历史数据查询，每次请求直连 MT5 Server：

| RPC | 说明 |
|---|---|
| `GetOrder` | 单个订单详情 |
| `GetHistoryOrdersByTickets` | 按 ticket 查询历史订单 |
| `GetDeals` | 成交记录 |
| `GetAllRequests` | 所有待处理请求 |
| `GetRequest` | 单个请求详情 |
| `TotalRequest` | 请求总数 |

**扩展策略**: 无状态，可水平扩展

### 3. mt-manager-api-trade — 交易服务

**SERVICE_MODE**: `trade` | **连接方式**: ConnectionPool 10-20 | **副本**: 2

| RPC | 说明 |
|---|---|
| `SendOrder` | 下单(市价/限价) |
| `UpdateOrder` | 修改订单 |
| `DeleteOrder` | 撤销订单 |
| `ClosePosition` | 平仓 |
| `Deposit` | 入金 |
| `Withdraw` | 出金 |
| `CreditDeposit` | 信用入金 |
| `CreditWithdraw` | 信用出金 |
| `RequestFirst` | 获取第一个待处理请求 |
| `RequestLock` | 锁定请求 |
| `RequestConfirm` | 确认请求 |
| `RequestSend` | 发送请求 |

**扩展策略**: 无状态，可水平扩展  
**注意**: AdminAPI 单例锁 30s，Dealer API 操作串行

### 4. mt-manager-api-trade-async — 异步交易服务

**SERVICE_MODE**: `async` | **连接方式**: ConnectionPool 5-10 | **副本**: 2

| RPC | 说明 |
|---|---|
| `BatchClosePositions` | 批量平仓 |
| `BatchSendOrders` | 批量下单 |
| `BatchDeleteOrders` | 批量撤单 |
| `CopyTrade` | 跟单交易(Copy Trading) |

**扩展策略**: 无状态，可水平扩展

### 5. mt-manager-api-notice — 订单通知

**SERVICE_MODE**: `notification` | **连接方式**: Pumping 长连接 ×1 | **副本**: 2

**PUMP_MODE**: `orders` (PUMP_MODE_ORDERS | PUMP_MODE_POSITIONS)

| RPC | 说明 |
|---|---|
| `SubscribeOrderNotifications` | 订单变更推送 (server-streaming) |
| `SubscribeDealNotifications` | 成交推送 (server-streaming) |
| `SubscribePositionNotifications` | 持仓变更推送 (server-streaming) |
| `SubscribeMarginCallNotifications` | 保证金预警推送 (server-streaming) |
| `StreamEvents` | 通用事件流 (server-streaming) |

**扩展限制**: Pumping 有状态，2 副本做主备

### 6. mt-manager-api-notice-config — 配置通知

**SERVICE_MODE**: `notification` | **连接方式**: Pumping 长连接 ×1 | **副本**: 2

**PUMP_MODE**: `users` (PUMP_MODE_USERS — 账户/组/配置变更)

| RPC | 说明 |
|---|---|
| `SubscribeConfigNotifications` | 配置变更推送 (server-streaming) |

**扩展限制**: Pumping 有状态，2 副本做主备

### 7. mt-manager-api-quotes-kline — 行情服务

**SERVICE_MODE**: `quotes` | **连接方式**: Pumping 长连接 ×1 | **副本**: 2

**PUMP_MODE**: `symbols` (PUMP_MODE_SYMBOLS)

| RPC | 说明 |
|---|---|
| `SubscribeQuotes` | 实时报价推送 (server-streaming) |
| `GetTicks` | 获取 tick 历史 |
| `GetKlines` | K 线数据 |
| `GetHistoryKlines` | 历史 K 线 |
| `GetLatestQuote` | 最新报价(单品种) |
| `GetLatestQuotes` | 最新报价(批量) |
| `GetTickStat` | Tick 统计(日K) |

**扩展限制**: Pumping 有状态，2 副本做主备  
**Redis**: K 线数据持久化到 Redis

### 8. mt-manager-api-admin — 管理服务

**SERVICE_MODE**: `admin` | **连接方式**: ConnectionPool 3-7 | **副本**: 2

| RPC | 说明 |
|---|---|
| `AddUser` | 创建用户 |
| `UpdateUser` | 更新用户 |
| `CreateOrUpdateSymbol` | 创建/更新品种 |
| `DeleteSymbol` | 删除品种 |
| `GetSpreadConfig` | 点差配置 |
| `UpdateSpread` | 更新点差 |

**扩展策略**: 无状态，可水平扩展  
**注意**: AdminAPI 单例锁保护并发

### 9. mt-manager-api-monitoring — 监控服务

**SERVICE_MODE**: `monitoring` | **连接方式**: ConnectionPool 1-2 | **副本**: 2

| RPC | 说明 |
|---|---|
| `HealthCheck` | 健康检查 |
| `GetServerTime` | 服务器时间 |
| `GetServerInfo` | 同一 Manager 连接的服务器名称和地址，不依赖 AdminAPI |
| `GetOnlineUsers` | 在线用户数 |
| `GetSystemMetrics` | 系统指标 |
| `GetConnectionPoolStats` | 连接池统计 |
| `GetSubscriberStats` | Pumping 订阅者统计 |

**扩展策略**: 无状态，可水平扩展
**注意**: standalone 模式下跨服务指标 (active_streams 等) 返回默认值

### 10. mt-manager-api-config — 配置服务

**SERVICE_MODE**: `config` | **连接方式**: ConnectionPool 2-4 | **副本**: 2

| RPC | 说明 |
|---|---|
| `GetServerConfig` | 获取服务器配置 |
| `UpdateServerConfig` | 更新服务器配置 |
| `GetHolidays` | 获取假日列表 |
| `AddHoliday` | 添加假日 |
| `DeleteHoliday` | 删除假日 |
| `GetRoutes` | 获取路由 |
| `UpdateRoute` | 更新路由 |
| `GetDataSources` | 获取数据源 |

**扩展策略**: 无状态，可水平扩展

### 11. mt-manager-api-reports — 报表服务

**SERVICE_MODE**: `reports` | **连接方式**: ConnectionPool 1-2 | **副本**: 2

| RPC | 说明 |
|---|---|
| `GetAccountSummary` | 账户汇总 |
| `GetCurrencySummary` | 货币汇总 |
| `GetDailyReport` | 日报 |
| `GenerateReport` | 生成报表 |
| `GetJournalLogs` | 日志查询 |
| `GetMarketSummary` | 市场汇总 |

> 注：`GetSpreadConfig` / `UpdateSpread` 实现在 AdminService，路由到 mt-manager-api-admin。

**扩展策略**: 无状态，可水平扩展

---

## Go 客户端

**Go 客户端不感知后端拆分**，统一通过 Envoy Gateway 访问 `mt5.MT5Manager` 服务：

```yaml
# Go 客户端环境变量 — 无需改动，统一入口（网关地址）
MT5_GRPC_ADDR: "<gateway-host>:<port>"
```

Go 客户端只需维护一个 `MT5ManagerClient`，所有 RPC 调用路径不变。网关根据 GRPCRoute 的 method 匹配自动路由：

| gRPC Path | 路由目标 |
|---|---|
| `/mt5.MT5Manager/GetUser` | → mt-manager-api-cache (query+Redis缓存) |
| `/mt5.MT5Manager/GetAccount` | → mt-manager-api-cache (query+Redis缓存) |
| `/mt5.MT5Manager/GetAllOrders` | → mt-manager-api-cache (query+Redis缓存+Pump) |
| `/mt5.MT5Manager/GetDeals` | → mt-manager-api-common (query+直连) |
| `/mt5.MT5Manager/SendOrder` | → mt-manager-api-trade |
| `/mt5.MT5Manager/ClosePosition` | → mt-manager-api-trade |
| `/mt5.MT5Manager/BatchClosePositions` | → mt-manager-api-trade-async |
| `/mt5.MT5Manager/CopyTrade` | → mt-manager-api-trade-async |
| `/mt5.MT5Manager/SubscribeOrderNotifications` | → mt-manager-api-notice |
| `/mt5.MT5Manager/SubscribeConfigNotifications` | → mt-manager-api-notice-config |
| `/mt5.MT5Manager/GetKlines` | → mt-manager-api-quotes-kline |
| `/mt5.MT5Manager/GetLatestQuotes` | → mt-manager-api-quotes-kline |
| `/mt5.MT5Manager/AddUser` | → mt-manager-api-admin |
| `/mt5.MT5Manager/UpdateUser` | → mt-manager-api-admin |
| `/mt5.MT5Manager/HealthCheck` | → mt-manager-api-monitoring |
| `/mt5.MT5Manager/GetServerTime` | → mt-manager-api-monitoring |
| `/mt5.MT5Manager/GetServerConfig` | → mt-manager-api-config |
| `/mt5.MT5Manager/GetAccountSummary` | → mt-manager-api-reports |

---

## 部署方案

### Python 服务端环境变量

同一镜像，通过 `MT5_SERVICE_MODE` 区分启动模式（实际部署配置见 `.github/services/*.yaml`，公共参数见 `.github/main.yaml` / `develop.yaml`；`GRPC_PORT=9001`、`HTTP_PORT=8080`、`PROMETHEUS_METRICS_PORT=9090`）：

```yaml
# --- mt-manager-api-cache (连接池直连 + Redis 缓存 + Pump positions) ---
env:
  MT5_SERVICE_MODE: "query"
  GRPC_PORT: "9001"
  MT5_PUMPING_ENABLED: "true"         # 启用 pumping — GetPositions/GetAllOrders 持仓部分走本地 PositionGet，彻底消除超时
  MT5_PUMPING_MODE: "orders"          # PUMP_MODE_ORDERS | PUMP_MODE_POSITIONS
  REDIS_CACHE_ENABLED: "true"
  MT5_POOL_MIN_CONNECTIONS: "10"
  MT5_POOL_MAX_CONNECTIONS: "20"
  # 方法子集: 只暴露缓存类查询, 非白名单方法返回 UNIMPLEMENTED
  MT5_METHODS_SUBSET: "GetUser,GetAccount,GetAllAccounts,GetPositions,GetAllOrders,GetUsersFromGroup,GetUsersTotal,GetSymbol,GetAllSymbols,GetAllGroups"

# --- mt-manager-api-common (直连查询) ---
env:
  MT5_SERVICE_MODE: "query"
  GRPC_PORT: "9001"
  MT5_PUMPING_ENABLED: "false"        # 显式禁用 pumping (直连模式)
  REDIS_CACHE_ENABLED: "true"
  MT5_POOL_MIN_CONNECTIONS: "10"
  MT5_POOL_MAX_CONNECTIONS: "20"
  # 方法子集: 只暴露历史/直连查询, 非白名单方法返回 UNIMPLEMENTED
  MT5_METHODS_SUBSET: "GetOrder,GetHistoryOrdersByTickets,GetDeals,GetAllRequests,GetRequest,TotalRequest"

# --- mt-manager-api-trade ---
env:
  MT5_SERVICE_MODE: "trade"
  GRPC_PORT: "9001"
  MT5_PUMPING_ENABLED: "false"
  MT5_POOL_MIN_CONNECTIONS: "10"
  MT5_POOL_MAX_CONNECTIONS: "20"

# --- mt-manager-api-trade-async ---
env:
  MT5_SERVICE_MODE: "async"
  GRPC_PORT: "9001"
  MT5_PUMPING_ENABLED: "false"
  MT5_POOL_MIN_CONNECTIONS: "5"
  MT5_POOL_MAX_CONNECTIONS: "10"

# --- mt-manager-api-notice (订单通知) ---
env:
  MT5_SERVICE_MODE: "notification"
  GRPC_PORT: "9001"
  MT5_PUMPING_ENABLED: "true"
  MT5_PUMPING_MODE: "orders"         # PUMP_MODE_ORDERS | PUMP_MODE_POSITIONS
  MT5_PUMPING_QUEUE_SIZE: "10000"    # 交易事件队列，保持 10000 勿改
  MT5_POOL_MIN_CONNECTIONS: "0"
  MT5_POOL_MAX_CONNECTIONS: "1"
  # 方法子集: 只暴露订单相关通知, 防止配置通知被错误路由到此服务
  MT5_METHODS_SUBSET: "SubscribeOrderNotifications,SubscribeDealNotifications,SubscribePositionNotifications,SubscribeMarginCallNotifications,StreamEvents"

# --- mt-manager-api-notice-config (配置通知) ---
env:
  MT5_SERVICE_MODE: "notification"
  GRPC_PORT: "9001"
  MT5_PUMPING_ENABLED: "true"
  MT5_PUMPING_MODE: "users"          # PUMP_MODE_USERS (账户/组/配置变更)
  MT5_PUMPING_QUEUE_SIZE: "10000"
  MT5_POOL_MIN_CONNECTIONS: "0"
  MT5_POOL_MAX_CONNECTIONS: "1"
  # 方法子集: 只暴露配置通知
  MT5_METHODS_SUBSET: "SubscribeConfigNotifications"

# --- mt-manager-api-quotes-kline ---
env:
  MT5_SERVICE_MODE: "quotes"
  GRPC_PORT: "9001"
  MT5_PUMPING_MODE: "symbols"        # PUMP_MODE_SYMBOLS
  MT5_PUMPING_QUEUE_SIZE: "1024"     # 纯 tick 队列刻意浅，满时丢最旧
  MT5_WATCH_SYMBOLS: "..."           # 88 个基础品种，见 .github/main.yaml
  REDIS_CACHE_ENABLED: "true"        # K 线持久化
  MT5_POOL_MIN_CONNECTIONS: "0"
  MT5_POOL_MAX_CONNECTIONS: "1"

# --- mt-manager-api-admin ---
env:
  MT5_SERVICE_MODE: "admin"
  GRPC_PORT: "9001"
  MT5_PUMPING_ENABLED: "false"
  MT5_POOL_MIN_CONNECTIONS: "3"
  MT5_POOL_MAX_CONNECTIONS: "7"

# --- mt-manager-api-monitoring ---
env:
  MT5_SERVICE_MODE: "monitoring"
  GRPC_PORT: "9001"
  MT5_PUMPING_ENABLED: "false"
  MT5_POOL_MIN_CONNECTIONS: "1"
  MT5_POOL_MAX_CONNECTIONS: "2"

# --- mt-manager-api-config ---
env:
  MT5_SERVICE_MODE: "config"
  GRPC_PORT: "9001"
  MT5_PUMPING_ENABLED: "false"
  MT5_POOL_MIN_CONNECTIONS: "2"
  MT5_POOL_MAX_CONNECTIONS: "4"

# --- mt-manager-api-reports ---
env:
  MT5_SERVICE_MODE: "reports"
  GRPC_PORT: "9001"
  MT5_PUMPING_ENABLED: "false"
  MT5_POOL_MIN_CONNECTIONS: "1"
  MT5_POOL_MAX_CONNECTIONS: "2"
```

### MT5 连接限制与多 Manager 账号

MT5 服务器对 Manager API 连接有以下限制：

- **单 Manager 账号最大连接数**: 由 MT5 License 决定
- **Access Server 负载限制**: 每个 Access Server 有并发连接上限
- **网络超时**: 默认 30 秒无活动会断开

**生产环境建议 — 多 Manager 账号**（规划中，当前所有服务共用同一 Manager 账号，见 `.github/main.yaml` 的 `MANAGER_LOGIN`）：

为不同服务创建独立的 Manager 账号，隔离连接配额：

| Manager 账号 | 用途 | 服务 |
|---|---|---|
| `manager_cache_api` | 查询服务专用 | mt-manager-api-cache, mt-manager-api-common |
| `manager_trade_api` | 交易服务专用 | mt-manager-api-trade, mt-manager-api-trade-async |
| `manager_notification` | 通知服务专用 | mt-manager-api-notice, mt-manager-api-notice-config |
| `admin` | 管理服务专用 | mt-manager-api-admin, mt-manager-api-config, mt-manager-api-monitoring, mt-manager-api-reports |

### 连接池健康检查与自动重连

- 初始化重试: 3 次，指数退避
- 健康检查间隔: 30 秒（`MT5_POOL_HEALTH_CHECK_INTERVAL`）
- 连续失败阈值: 3 次后停止重试
- 获取连接超时: 30 秒（`MT5_POOL_ACQUIRE_TIMEOUT`）
- 连接最大存活: 3600 秒（`MT5_POOL_MAX_AGE`）

### MT5 API 调用超时与自愈（mt5_timeout.py）

所有服务（trade/quotes/query/admin/monitoring/reports/async_trade）的 MT5 DLL 调用都经过 `mt5_call_with_timeout` 超时保护：

- 每次调用在独立 daemon 线程中执行，默认超时 10 秒（`MT5_API_CALL_TIMEOUT`），大范围历史查询 30 秒
- 超时后调用方立即返回错误，卡死的 daemon 线程留在 DLL 内不阻塞新请求（`MT5_STUCK_THREAD_WARN` 阈值报警）
- 超时的池连接被标记为 **poisoned**，释放时直接销毁（不回池），健康检查也会清理 poisoned 连接 —— 避免状态不可预测的连接被复用

### 网关路由配置

> ⚠️ **实际实现**：路由由 Helm chart `.github/python-mt5-connect` 的 **Gateway API GRPCRoute/HTTPRoute** 模板生成，每个服务在 `.github/services/<service>.yaml` 中声明 `grpcRoute.methods`（按 gRPC method 精确匹配）和 `httpRoute.rules`（按 HTTP path 前缀匹配 REST/WS 路由），parentRef 指向 `envoy-gateway` namespace 的 Gateway `mt-manager-api`。下面的 AWS ALB Ingress 方案是早期设计稿，**未采用**，仅保留 method→服务 的映射关系供参考（映射本身仍然有效，端口以 9001 为准）。

```yaml
# （未采用的早期方案）ALB Listener Rule 示例
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: mt5-gateway
  annotations:
    alb.ingress.kubernetes.io/scheme: internal
    alb.ingress.kubernetes.io/target-type: ip
    alb.ingress.kubernetes.io/backend-protocol-version: GRPC
    alb.ingress.kubernetes.io/listen-ports: '[{"HTTPS": 443}]'
    alb.ingress.kubernetes.io/healthcheck-protocol: HTTP
    alb.ingress.kubernetes.io/healthcheck-path: /grpc.health.v1.Health/Check
spec:
  ingressClassName: alb
  rules:
  - host: mt5-gateway.internal
    http:
      paths:
      # --- Query (Redis 缓存) ---
      - path: /mt5.MT5Manager/GetUser
        pathType: Exact
        backend: { service: { name: mt-manager-api-cache, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetAccount
        pathType: Exact
        backend: { service: { name: mt-manager-api-cache, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetAllAccounts
        pathType: Exact
        backend: { service: { name: mt-manager-api-cache, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetPositions
        pathType: Exact
        backend: { service: { name: mt-manager-api-cache, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetUsersFromGroup
        pathType: Exact
        backend: { service: { name: mt-manager-api-cache, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetUsersTotal
        pathType: Exact
        backend: { service: { name: mt-manager-api-cache, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetSymbol
        pathType: Exact
        backend: { service: { name: mt-manager-api-cache, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetAllSymbols
        pathType: Exact
        backend: { service: { name: mt-manager-api-cache, port: { number: 50051 } } }
      # --- Query (Redis 缓存 + Pump) ---
      - path: /mt5.MT5Manager/GetAllOrders
        pathType: Exact
        backend: { service: { name: mt-manager-api-cache, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetAllGroups
        pathType: Exact
        backend: { service: { name: mt-manager-api-cache, port: { number: 50051 } } }

      # --- Query (直连历史) ---
      - path: /mt5.MT5Manager/GetOrder
        pathType: Exact
        backend: { service: { name: mt-manager-api-common, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetDeals
        pathType: Exact
        backend: { service: { name: mt-manager-api-common, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetAllRequests
        pathType: Exact
        backend: { service: { name: mt-manager-api-common, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetRequest
        pathType: Exact
        backend: { service: { name: mt-manager-api-common, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/TotalRequest
        pathType: Exact
        backend: { service: { name: mt-manager-api-common, port: { number: 50051 } } }

      # --- Trade ---
      - path: /mt5.MT5Manager/SendOrder
        pathType: Exact
        backend: { service: { name: mt-manager-api-trade, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/UpdateOrder
        pathType: Exact
        backend: { service: { name: mt-manager-api-trade, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/DeleteOrder
        pathType: Exact
        backend: { service: { name: mt-manager-api-trade, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/ClosePosition
        pathType: Exact
        backend: { service: { name: mt-manager-api-trade, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/Deposit
        pathType: Exact
        backend: { service: { name: mt-manager-api-trade, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/Withdraw
        pathType: Exact
        backend: { service: { name: mt-manager-api-trade, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/CreditDeposit
        pathType: Exact
        backend: { service: { name: mt-manager-api-trade, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/CreditWithdraw
        pathType: Exact
        backend: { service: { name: mt-manager-api-trade, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/RequestFirst
        pathType: Exact
        backend: { service: { name: mt-manager-api-trade, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/RequestLock
        pathType: Exact
        backend: { service: { name: mt-manager-api-trade, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/RequestConfirm
        pathType: Exact
        backend: { service: { name: mt-manager-api-trade, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/RequestSend
        pathType: Exact
        backend: { service: { name: mt-manager-api-trade, port: { number: 50051 } } }

      # --- Async Trade ---
      - path: /mt5.MT5Manager/BatchClosePositions
        pathType: Exact
        backend: { service: { name: mt-manager-api-trade-async, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/BatchSendOrders
        pathType: Exact
        backend: { service: { name: mt-manager-api-trade-async, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/BatchDeleteOrders
        pathType: Exact
        backend: { service: { name: mt-manager-api-trade-async, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/CopyTrade
        pathType: Exact
        backend: { service: { name: mt-manager-api-trade-async, port: { number: 50051 } } }

      # --- Notification (订单) ---
      - path: /mt5.MT5Manager/SubscribeOrderNotifications
        pathType: Exact
        backend: { service: { name: mt-manager-api-notice, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/SubscribeDealNotifications
        pathType: Exact
        backend: { service: { name: mt-manager-api-notice, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/SubscribePositionNotifications
        pathType: Exact
        backend: { service: { name: mt-manager-api-notice, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/SubscribeMarginCallNotifications
        pathType: Exact
        backend: { service: { name: mt-manager-api-notice, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/StreamEvents
        pathType: Exact
        backend: { service: { name: mt-manager-api-notice, port: { number: 50051 } } }

      # --- Notification (配置) ---
      - path: /mt5.MT5Manager/SubscribeConfigNotifications
        pathType: Exact
        backend: { service: { name: mt-manager-api-notice-config, port: { number: 50051 } } }

      # --- Quotes ---
      - path: /mt5.MT5Manager/SubscribeQuotes
        pathType: Exact
        backend: { service: { name: mt-manager-api-quotes-kline, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetTicks
        pathType: Exact
        backend: { service: { name: mt-manager-api-quotes-kline, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetKlines
        pathType: Exact
        backend: { service: { name: mt-manager-api-quotes-kline, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetHistoryKlines
        pathType: Exact
        backend: { service: { name: mt-manager-api-quotes-kline, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetLatestQuote
        pathType: Exact
        backend: { service: { name: mt-manager-api-quotes-kline, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetLatestQuotes
        pathType: Exact
        backend: { service: { name: mt-manager-api-quotes-kline, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetTickStat
        pathType: Exact
        backend: { service: { name: mt-manager-api-quotes-kline, port: { number: 50051 } } }

      # --- Admin ---
      - path: /mt5.MT5Manager/AddUser
        pathType: Exact
        backend: { service: { name: mt-manager-api-admin, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/UpdateUser
        pathType: Exact
        backend: { service: { name: mt-manager-api-admin, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/CreateOrUpdateSymbol
        pathType: Exact
        backend: { service: { name: mt-manager-api-admin, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/DeleteSymbol
        pathType: Exact
        backend: { service: { name: mt-manager-api-admin, port: { number: 50051 } } }

      # --- Monitoring ---
      - path: /mt5.MT5Manager/HealthCheck
        pathType: Exact
        backend: { service: { name: mt-manager-api-monitoring, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetServerTime
        pathType: Exact
        backend: { service: { name: mt-manager-api-monitoring, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetOnlineUsers
        pathType: Exact
        backend: { service: { name: mt-manager-api-monitoring, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetSystemMetrics
        pathType: Exact
        backend: { service: { name: mt-manager-api-monitoring, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetConnectionPoolStats
        pathType: Exact
        backend: { service: { name: mt-manager-api-monitoring, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetSubscriberStats
        pathType: Exact
        backend: { service: { name: mt-manager-api-monitoring, port: { number: 50051 } } }

      # --- Config ---
      - path: /mt5.MT5Manager/GetServerConfig
        pathType: Exact
        backend: { service: { name: mt-manager-api-config, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/UpdateServerConfig
        pathType: Exact
        backend: { service: { name: mt-manager-api-config, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetHolidays
        pathType: Exact
        backend: { service: { name: mt-manager-api-config, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/AddHoliday
        pathType: Exact
        backend: { service: { name: mt-manager-api-config, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/DeleteHoliday
        pathType: Exact
        backend: { service: { name: mt-manager-api-config, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetRoutes
        pathType: Exact
        backend: { service: { name: mt-manager-api-config, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/UpdateRoute
        pathType: Exact
        backend: { service: { name: mt-manager-api-config, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetDataSources
        pathType: Exact
        backend: { service: { name: mt-manager-api-config, port: { number: 50051 } } }

      # --- Reports ---
      - path: /mt5.MT5Manager/GetAccountSummary
        pathType: Exact
        backend: { service: { name: mt-manager-api-reports, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetCurrencySummary
        pathType: Exact
        backend: { service: { name: mt-manager-api-reports, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetDailyReport
        pathType: Exact
        backend: { service: { name: mt-manager-api-reports, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GenerateReport
        pathType: Exact
        backend: { service: { name: mt-manager-api-reports, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetSpreadConfig
        pathType: Exact
        backend: { service: { name: mt-manager-api-reports, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/UpdateSpread
        pathType: Exact
        backend: { service: { name: mt-manager-api-reports, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetJournalLogs
        pathType: Exact
        backend: { service: { name: mt-manager-api-reports, port: { number: 50051 } } }
      - path: /mt5.MT5Manager/GetMarketSummary
        pathType: Exact
        backend: { service: { name: mt-manager-api-reports, port: { number: 50051 } } }
```

### K8s Service（Helm 生成，gRPC 9001 / HTTP 8080 / metrics 9090）

各服务通过 CI 用同一 Helm chart（`.github/python-mt5-connect`）部署，release 名为 `mt-manager-api-<service>`，Service 由 chart 模板自动生成，形如：

```yaml
apiVersion: v1
kind: Service
metadata:
  name: mt-manager-api-<service>   # fullnameOverride
spec:
  type: ClusterIP
  ports:
    - { port: 9001, targetPort: grpc,    protocol: TCP, name: grpc }     # gRPC
    - { port: 8080, targetPort: http,    protocol: TCP, name: http }     # HTTP REST + WebSocket (FastAPI)
    - { port: 9090, targetPort: metrics, protocol: TCP, name: metrics }  # Prometheus
```

CI（`.github/workflows/build-deploy.yml`）在 push 到 develop/main 时对全部 12 个服务并行执行 `helm upgrade --install`（develop 环境强制单副本）。

---

## 实施步骤

### Phase 1: Python 服务端验证

1. 验证 `server.py` 现有 `MT5_SERVICE_MODE` 支持所有 10 种模式
2. 补充 `MT5_PUMPING_MODE` 环境变量控制 pump 类型（full/users/orders/positions/symbols 等，禁用用 `MT5_PUMPING_ENABLED=false`）
3. `MT5_POOL_MIN_CONNECTIONS` / `MT5_POOL_MAX_CONNECTIONS` 连接池配置
4. `MT5_PUMPING_ENABLED` 显式控制 pumping 启用/禁用（不再自动覆盖）
5. `MT5_METHODS_SUBSET` 方法级白名单过滤，确保同一 SERVICE_MODE 的不同部署只暴露对应方法
6. 本地测试：单独启动各 SERVICE_MODE 实例，验证只注册对应 RPCs

### Phase 2: K8s 部署 + 网关（已实现）

1. 创建 12 个 K8s Deployment（使用同一镜像，不同环境变量，Helm release `mt-manager-api-<service>`）
2. 创建 12 个 K8s Service（ClusterIP，gRPC 9001 / HTTP 8080 / metrics 9090）
3. 为每个服务创建 Gateway API GRPCRoute（按 method 精确匹配）与 HTTPRoute（REST/WS 路径），挂到 Envoy Gateway
4. 配置健康检查：`/grpc.health.v1.Health/Check`

### Phase 3: 灰度切换

1. Go 客户端环境变量从旧单体地址切换到统一网关地址
2. 逐服务验证：先验证 query/monitoring，再验证 trade/notification
3. 流量监控：确保网关路由正确，无 404/unimplemented 错误
4. 确认稳定后下线旧单体部署

### Phase 4: 多 Manager 账号

1. 在 MT5 创建独立 Manager 账号（manager_cache_api, manager_trade_api, manager_notification, admin）
2. 各服务配置对应 Manager 账号
3. 验证连接数和权限隔离

---

## 注意事项

1. **Pumping 不能水平扩展** — MT5 pump 连接有状态，2 副本做主备（leader election），非负载均衡
2. **AdminAPI 单例** — MT5 限制 admin 操作只能有一个并发连接，内部用 30s 锁保护
3. **StreamEvents 归属** — `StreamEvents` 在 proto 是 NotificationService 的方法，实际归 mt-manager-api-notice 服务
4. **Redis 缓存** — mt-manager-api-cache 和 mt-manager-api-quotes-kline 都需要 Redis（cache 做读缓存，quotes-kline 做 K 线持久化）
5. **Go 客户端零改动** — 统一 Envoy Gateway 入口，Go 代码和 proto 定义都不需要修改
6. **网关 gRPC 路由** — Gateway API GRPCRoute 按 `service + method` 精确匹配（另附带 gRPC reflection 方法），HTTP REST/WS 由 HTTPRoute 按路径前缀匹配
7. **同一镜像** — 所有 12 个 deployment 使用同一 Docker 镜像，仅通过环境变量区分行为
8. **MT5 连接配额** — 调整连接池前先核算所有微服务 Σ(pool_max×replicas)+pumping 总额（当前约 184），勿超 MT5 Manager 会话上限
9. **Notification 拆为两个** — 订单通知和配置通知需要不同 PUMP_MODE，必须分开部署，通过 `MT5_METHODS_SUBSET` 确保方法级隔离
10. **多 Manager 账号（规划）** — 可通过多 Manager 账号隔离连接配额，避免某一服务连接泄漏影响其他服务
11. **方法级隔离** — `MT5_METHODS_SUBSET` 环境变量支持方法白名单，非白名单方法返回 UNIMPLEMENTED，网关 routing 不再是唯一隔离机制
12. **cache 缓存策略** — mt-manager-api-cache 启用 `orders` 模式 Pump（ORDERS|POSITIONS）：`GetPositions` 优先走 `PositionGet`（本地内存读取，微秒级，无超时风险），其余方法（GetUser/GetAccount 等）仍走 Redis Cache → Pool 直连。Pump 断连时自动 fallback 到 `PositionRequest`（网络 RPC）
13. **MT5_PUMPING_ENABLED** — 显式设置为 `false` 时不会被自动覆盖，mt-manager-api-common 不会意外启用 pumping
14. **GetPositions 超时根因** — cache 服务原先 `MT5_PUMPING_ENABLED=false`，导致每次 `GetPositions` 都走 `PositionRequest`（30s 网络超时），现已改为 `true` + `orders` 模式，彻底消除超时
