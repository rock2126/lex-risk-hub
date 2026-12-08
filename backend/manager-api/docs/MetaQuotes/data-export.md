# MT4/MT5 数据导出 & StarRocks 同步

## 概述

MT4/MT5 的实时数据通过中间组件导出到数据库，再经 Flink-CDC 同步至 StarRocks 供业务查询。

> **注意**：这些数据是实时状态的映射，但源服务器在美西，经过多级同步不可避免有延迟或中断。
> 如果对数据实时性和准确性有要求，**MT5 业务逻辑请接入 MT5 直推 Kafka**。

---

## 数据链路

```
美西 MT4 ──→ MT4 Report Server (新加坡) ──┐
                                           ├──→ AWS RDS ──→ Flink-CDC ──→ StarRocks
美西 MT5 ──→ MT5 Backup Server ───────────┘
```

**Flink-CDC 配置**：`sink.buffer-flush.interval-ms: 1000`（每秒刷数据到 StarRocks）

### 延迟估算

理论最低延迟 ≈ **200ms+**（美西网络路由） + **1s**（Flink-CDC 刷数据间隔）

### 中断风险

| 组件 | 中断原因 | 恢复时间 |
|------|----------|----------|
| MT4 Report Server | MT4 服务器重启 | 按数据量大小，可能几分钟 |
| MT5 Backup Server | MT5 服务器重启 | 按数据量大小，可能几分钟 |
| Flink-CDC | 内部异常 | 需排查重启 |

---

## 连接参数

> **注意**：新的库名是 `mt4`、`mt5`，不是 `mt4_report_db`、`mt5_export_db`

### Bifu

| 平台 | 连接串 |
|------|--------|
| MT5 | `${MT5DB_USERNAME}:${MT5DB_PASSWORD}@tcp(10.20.14.45:32100)/mt5?parseTime=true` |

### Vertex

| 平台 | 连接串 |
|------|--------|
| MT4 | `vertex_readonly:${STARROCKS_RO_PASSWORD}@tcp(10.20.14.45:32100)/mt4?parseTime=true` |
| MT5 | `vertex_readonly:${STARROCKS_RO_PASSWORD}@tcp(10.20.14.45:32100)/mt5?parseTime=true` |

---

## StarRocks 表

> MT4/MT5 StarRocks 表结构详见 mt4/5.sql。
