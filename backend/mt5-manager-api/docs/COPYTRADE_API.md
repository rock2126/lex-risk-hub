# 跟单 API（CopyTrade / CopyClose）

带单者开仓 → 复制到跟随账户;带单者平仓 → 跟随账户对应持仓平掉。
两个接口配套使用,对应关系由 comment 建立,无需外部映射存储。

## 对应关系机制

CopyTrade 开仓时向每个跟随单写入 comment:

```
copy:{master_login}:{master_position}
```

CopyClose 按此 comment 在跟随账户中精确定位持仓。含义:

- 同一 master 多次跟单同一品种,各次互不干扰(master_position 不同)
- 服务无状态,重启不丢对应关系(comment 持久在 MT5 持仓上)
- 开仓时未传 master_position 的跟单(comment 为旧格式 `Copy from {login}`)
  无法用 CopyClose 定位,需用 ClosePosition/BatchClosePositions 手工平

## 带单者开仓 / 平仓（master 侧）

带单者自己的开平仓走标准交易接口,跟单流程以其产出的 position ticket 为纽带。

### 开仓 — SendOrder

**gRPC**: `mt5.MT5Manager/SendOrder`
**HTTP**: `POST /api/v1/trade/orders`
**bifufx-api**: `mt5.MT5GrpcSendOrder(ctx, req *pb.SendOrderRequest) (*pb.SendOrderResponse, error)`

```bash
grpcurl -plaintext -d '{
  "login": 90994021, "symbol": "BTCUSD", "volume": 0.01, "type": "BUY", "price": 0
}' 127.0.0.1:9001 mt5.MT5Manager/SendOrder
# → result.order_id 即 master_position(市价单成交后 position ticket = order ticket)
```

### 平仓 — ClosePosition

**gRPC**: `mt5.MT5Manager/ClosePosition`
**HTTP**: `POST /api/v1/trade/positions/{position}/close`
**bifufx-api**: `mt5.MT5GrpcClosePosition(ctx, login, position int64, volume float64) (*pb.ClosePositionResponse, error)`

```bash
grpcurl -plaintext -d '{
  "login": 90994021, "position": 1073457, "volume": 0.01
}' 127.0.0.1:9001 mt5.MT5Manager/ClosePosition
```

带单者平仓后调用 CopyClose 让跟随账户同步平仓(见下)。

## CopyTrade — 跟单开仓

**gRPC**: `mt5.MT5Manager/CopyTrade`
**HTTP**: `POST /api/v1/trade-async/copy-trade`
**bifufx-api**: `mt5.MT5GrpcCopyTrade(ctx, masterLogin int64, followerLogins []int64, masterPosition int64, lots, volumeMultiplier float64, direction string) (*pb.CopyTradeResponse, error)`

### 请求 `CopyTradeRequest`

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| master_login | int64 | 是 | 带单账户 login |
| follower_logins | int64[] | 是 | 跟随账户 login 列表 |
| master_position | int64 | 建议 | 带单持仓 ticket;品种/方向/手数从该持仓获取,并作为 CopyClose 的定位键 |
| symbol | string | 否 | 品种;不传 master_position 时必填 |
| volume_multiplier | double | 否 | 跟单倍数(默认 1.0),按带单手数 × 倍数 |
| lots | double | 否 | 固定跟单手数;**>0 时优先于 volume_multiplier** |
| direction | string | 否 | `same`(同向,默认)/ `reverse`(反向) |

手数规则:`lots > 0` 时每个跟随账户固定开 `lots` 手;否则开
`带单手数 × volume_multiplier`;下限 0.01 手。

### 示例

```bash
# 固定手数 0.02 跟单
grpcurl -plaintext -d '{
  "master_login": 90994021,
  "follower_logins": [90994015],
  "master_position": 1073457,
  "lots": 0.02
}' 127.0.0.1:9001 mt5.MT5Manager/CopyTrade
```

```json
{
  "ret_code": 0,
  "ret_msg": "跟单完成: 成功1, 失败0",
  "result": {
    "results": [
      {"follower_login": "90994015", "order_id": "1073458", "success": true}
    ]
  }
}
```

## CopyClose — 跟随平仓

**gRPC**: `mt5.MT5Manager/CopyClose`
**HTTP**: `POST /api/v1/trade-async/copy-close`
**bifufx-api**: `mt5.MT5GrpcCopyClose(ctx, masterLogin int64, followerLogins []int64, masterPosition int64, lots float64) (*pb.CopyTradeResponse, error)`

### 请求 `CopyCloseRequest`

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| master_login | int64 | 是 | 带单账户 login |
| follower_logins | int64[] | 是 | 跟随账户 login 列表 |
| master_position | int64 | 是 | 开仓跟单时的带单持仓 ticket(定位键) |
| lots | double | 否 | >0 部分平仓手数(不超过持仓量);0(默认)全平 |

### 行为

- 每个跟随账户并发处理:按 comment 找到全部对应持仓逐一市价平掉
- 某跟随账户找不到对应持仓(已平/从未跟上):该项 `success=false`,
  error 为 `未找到对应跟单持仓 (comment=...)`,不影响其他账户
- 返回结构同 CopyTrade,`order_id` 为平仓订单号(多仓时为第一笔)

### 示例

```bash
# 带单者平仓后,平掉全部跟随仓
grpcurl -plaintext -d '{
  "master_login": 90994021,
  "follower_logins": [90994015],
  "master_position": 1073457
}' 127.0.0.1:9001 mt5.MT5Manager/CopyClose
```

```json
{
  "ret_code": 0,
  "ret_msg": "跟随平仓完成: 成功1, 失败0",
  "result": {
    "results": [
      {"follower_login": "90994015", "order_id": "1073460", "success": true}
    ]
  }
}
```

## 典型调用序列

```
带单者开仓  SendOrder(master_login, symbol, volume)      → master_position
跟单开仓    CopyTrade(master_login, followers, master_position, lots/multiplier)
带单者平仓  ClosePosition(master_login, master_position)
跟随平仓    CopyClose(master_login, followers, master_position)
```

bifufx-api 侧对应:`MT5GrpcSendOrder → MT5GrpcCopyTrade → MT5GrpcClosePosition → MT5GrpcCopyClose`(均在 `utils/mt5/mt5_grpc_client.go`)。

## 实测记录(2026-07-23,dev)

| 步骤 | 结果 |
|------|------|
| master 开 0.01 BTCUSD (#1073457) | ✅ |
| CopyTrade lots=0.02 → follower | ✅ #1073458 buy **0.02**,comment=`copy:90994021:1073457` |
| 对照:multiplier=1.0(不传 lots) | ✅ 开出 0.01(倍数路径不受影响) |
| master 平仓 → CopyClose | ✅ 跟随平仓成功 (#1073460) |
| 重复 CopyClose | ✅ `success=false, 未找到对应跟单持仓` |
| 双边零残仓 | ✅ |
