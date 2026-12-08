# MT4/MT5 Manager API 服务架构文档

## 概述

本文档描述生产环境 MT4/MT5 Manager API 服务的部署架构，包括服务分类、连接模式和资源配置。

---

## 服务架构总览

### 服务类型说明

| 服务类型 | 说明 | 连接特点 |
|---------|------|----------|
| **直连** | 同步请求模式，每个请求建立连接 | 需要连接池，支持高并发 |
| **pumping** | 订阅推送模式，保持长连接接收实时更新 | 单连接，持续订阅 |

---

## MT4 服务架构

### 服务

| 服务名称 | 服务类型 | 节点数 | 连接数 | 描述 |
|---------|----------|--------|--------|------|
| mt4-common.api | 直连 | 2 | - | 查询服务 |
| mt4-cache.api | pumping | 1 | 1 | 查询服务 pumping 模式 |
| mt4-notice | pumping | 1 | 1 | 订单通知 |
| mt4-notice.config | pumping | 1 | 1 | 账户、账户组、产品通知 |
| mt4-quotes.kline | pumping | 1 | 1 | 行情 K 线服务 |
| mt4-trade.async | 直连 | 1 | 5-10 | 批量平仓 |

---

## MT5 服务架构

### 服务

| 服务名称 | 服务类型 | 节点数 | 连接数 | 描述 |
|---------|----------|--------|--------|------|
| mt5-common.api | 直连 | 2 | 10-20 | 查询服务 |
| mt5-cache.api | pumping | 2 | 1 | 查询服务 pumping 模式 |
| mt5-notice | pumping | 2 | 1 | 订单通知 |
| mt5-notice.config | pumping | 2 | 1 | 账户、账户组、产品通知 |
| mt5-quotes.kline | pumping | 2 | 1 | 行情 K 线服务 |
| mt5-trade.async | 直连 | 2 | 5-10 | 批量平仓、跟随开平仓 |

---

## 服务分类

### 按功能分类

```
MT5 服务集群
│
├── 🔴 交易类服务 (直连模式，高并发)
│   ├── mt5 C++交易 ──────── 主交易入口 (20-30 连接)
│   ├── mt5-trade.api ─ API 交易 (10-20 连接)
│   └── mt5-trade.async ─ 批量/跟单平仓 (5-20 连接)
│
├── 🔵 查询类服务 (混合模式)
│   ├── mt5-common.api (直连) ─ 同步查询
│   └── mt5-cache.api (pumping) ─ 缓存查询
│
├── 🟢 通知类服务 (pumping 模式，实时推送)
│   ├── mt5 c++通知 ────────── 查询服务推送
│   ├── mt5-notice ──── 订单状态通知
│   └── mt5-notice.config ─ 账户/产品变更 + Margin Call
│
└── 🟡 行情类服务 (pumping 模式)
    └── mt5-quotes.kline ─ K 线行情数据
```

### 按连接模式分类

| 模式 | 服务数量 | 总连接数 | 特点 |
|------|----------|----------|------|
| **直连** | 6 个服务 | 50-110 | 高并发交易/查询 |
| **pumping** | 6 个服务 | 6 | 实时推送订阅 |

---

## 连接池配置建议

### 直连服务连接池

```python
# 交易服务 - 高并发，大连接池
TRADE_SERVICE_POOL = {
    "min_connections": 5,
    "max_connections": 30,
    "timeout_ms": 30000,
}

# 查询服务 - 中等并发
QUERY_SERVICE_POOL = {
    "min_connections": 5,
    "max_connections": 20,
    "timeout_ms": 60000,
}

# 批量操作 - 异步处理
ASYNC_SERVICE_POOL = {
    "min_connections": 5,
    "max_connections": 15,
    "timeout_ms": 120000,
}
```

### Pumping 服务配置

```python
# Pumping 模式 - 单连接长连接
PUMPING_CONFIG = {
    "connections": 1,           # 固定单连接
    "reconnect_interval": 5000, # 断线重连间隔 (ms)
    "heartbeat_interval": 30000,# 心跳间隔 (ms)
}
```

---

## Pump 模式详解

### MT5 Manager API Pump Modes

根据官方文档，pumping 服务使用不同的订阅模式：

```python
import MT5Manager

# 通知服务 - 订阅用户和持仓变更
PUMP_MODE_NOTICE = (
    MT5Manager.ManagerAPI.EnPumpModes.PUMP_MODE_USERS |
    MT5Manager.ManagerAPI.EnPumpModes.PUMP_MODE_POSITIONS |
    MT5Manager.ManagerAPI.EnPumpModes.PUMP_MODE_ORDERS
)

# 行情服务 - 订阅交易品种（tick 通过 TickSubscribe 回调接收，无独立 PUMP_MODE_TICKS）
PUMP_MODE_QUOTES = MT5Manager.ManagerAPI.EnPumpModes.PUMP_MODE_SYMBOLS

# 配置通知 - 订阅用户/账户配置变更
PUMP_MODE_CONFIG = MT5Manager.ManagerAPI.EnPumpModes.PUMP_MODE_USERS
```

### 服务与 Pump Mode 对应关系

| 服务 | Pump Mode | 订阅内容 |
|------|-----------|----------|
| mt5 c++通知 | PUMP_MODE_USERS | 用户信息变更 |
| mt5-notice | PUMP_MODE_ORDERS + POSITIONS（`orders`） | 订单/持仓变更 |
| mt5-notice.config | PUMP_MODE_USERS（`users`） | 账户/组/产品配置 |
| mt5-quotes.kline | PUMP_MODE_SYMBOLS（`symbols`）+ TickSubscribe | 行情数据（tick 走回调） |
| mt5-cache.api | PUMP_MODE_ORDERS + POSITIONS（`orders`） | 缓存数据同步/本地 PositionGet |

---

## 高可用设计

### 节点部署策略

```
生产环境部署 (以 MT5 版本2 为例)
│
├── 节点 1 (主)
│   ├── mt5-trade.api (10 连接)
│   ├── mt5-common.api (10 连接)
│   ├── mt5-cache.api (1 pumping)
│   ├── mt5-notice (1 pumping)
│   └── mt5-quotes.kline (1 pumping)
│
└── 节点 2 (备)
    ├── mt5-trade.api (10 连接)
    ├── mt5-common.api (10 连接)
    ├── mt5-cache.api (1 pumping)
    ├── mt5-notice (1 pumping)
    └── mt5-quotes.kline (1 pumping)
```

### 故障转移

- **直连服务**: 负载均衡器自动切换节点
- **Pumping 服务**: 需要实现断线重连和状态同步

---

## 与当前 mt-manager-api 服务对比

> ✅ 下述演进已全部落地，当前实现详见 `SERVICE_ARCHITECTURE.md`。

| 特性 | 早期 mt5_manager | 当前 mt-manager-api |
|------|------------------|----------|
| 服务数量 | 1 个 | 11 个（trade/common/cache/notice/notice-config/quotes-kline/trade-async/admin/monitoring/config/reports） |
| 连接模式 | 单一直连 | 直连 + Pumping |
| 连接池 | 无 | 按服务 1-20 连接（`.github/services/*.yaml`） |
| 节点数 | 1 | 生产 2 副本 (高可用) |
| 功能分离 | 全功能合一 | 按职责拆分 |

### 演进建议（已完成）

1. **短期**: 添加连接池支持 ✅（connection_pool.py + 超时自愈）
2. **中期**: 分离交易和查询服务 ✅（MT5_SERVICE_MODE + MT5_METHODS_SUBSET）
3. **长期**: 实现 Pumping 模式的通知服务 ✅（pumping.py + notice/notice-config/quotes-kline）

---

## 参考链接

- [MT5 Manager API Python 文档](https://support.metaquotes.net/en/docs/mt5/api/managerapi_python)
- [Pump Modes 枚举](https://support.metaquotes.net/en/docs/mt5/api/imtmanagerapi/imtmanagerapi_connection/imtmanagerapi_enpumpmodes)
