# WebSocket/MQ 推送使用指南

## 概述

MT5 Manager 服务支持以下实时推送方式：

- **gRPC 流式**: 原生 gRPC streaming (SubscribeOrderNotifications / StreamEvents 等)
- **WebSocket**: FastAPI WebSocket 路由 `/api/v1/ws/*`，浏览器和移动端友好的实时推送
- **消息队列**: mq_manager.py 支持 Redis Pub/Sub, RabbitMQ, Kafka（⚠️ 当前所有部署环境均**未启用**，见下文）

所有推送方式都由 **PumpingManager** 驱动，保证数据一致性和实时性。

> ⚠️ 历史说明：早期版本计划使用独立的 `websocket_manager.py`（ws://0.0.0.0:8765 + JSON subscribe 协议）。该实现**已废弃且代码已移除**，现行 WebSocket 接口是 FastAPI 路由 `server/http_routers/ws.py`，与 HTTP REST API 共用 8080 端口。

---

## WebSocket 推送

### 启用条件

WebSocket 路由随 HTTP 服务器一起启动（FastAPI/uvicorn），无需单独端口：

```bash
# .env 或 K8s 环境变量
HTTP_ENABLED=true            # 默认 true
HTTP_PORT=8080               # 默认 8080
MT5_PUMPING_ENABLED=true     # 必须启用 Pumping（否则连接返回 error 并以 4503 关闭）
MT5_WS_AUTH_TOKEN=<token>    # 可选。设置后客户端必须带 ?auth=<token>，为空则不鉴权
```

### 端点列表

所有端点挂载在 `/api/v1/ws` 前缀下（`server/http_routers/ws.py`）：

| 端点 | 说明 | 过滤参数 (URL query) |
|------|------|---------------------|
| `/api/v1/ws/events` | 通用事件流 | `event_types`（逗号分隔，如 `order.add,deal.add,tick`，空=所有）、`login`、`symbols` |
| `/api/v1/ws/orders` | 订单通知 (order.add/update/delete) | `login` |
| `/api/v1/ws/deals` | 成交通知 (deal.add) | `login` |
| `/api/v1/ws/positions` | 持仓通知 (position.add/update/delete) | `login` |
| `/api/v1/ws/margin-calls` | 追保通知 (margin.call / margin.stopout) | `login` |
| `/api/v1/ws/quotes` | 行情推送 (tick) | `symbols`（逗号分隔，如 `EURUSD,GBPUSD`，空=所有） |
| `/api/v1/ws/config-notifications` | 配置变更 (user.add/update/delete) | 无 |

所有端点均支持 `auth=<token>` 参数。

> 注意：订阅过滤通过 **URL query 参数** 完成，连接建立后**不需要也不支持**发送 JSON subscribe 消息。

### 客户端连接

#### 1. 使用 websocat / wscat 快速验证

```bash
# 订阅 EURUSD 行情
websocat "ws://localhost:8080/api/v1/ws/quotes?symbols=EURUSD"

# 订阅指定账户的订单事件（带鉴权）
websocat "ws://localhost:8080/api/v1/ws/orders?login=1001&auth=<token>"

# 通用事件流：只要订单和成交事件
websocat "ws://localhost:8080/api/v1/ws/events?event_types=order.add,deal.add"
```

#### 2. JavaScript/浏览器客户端

```javascript
// 过滤条件全部放在 URL query 上
const ws = new WebSocket('ws://localhost:8080/api/v1/ws/events?event_types=order.add,deal.add&login=1001');

ws.onopen = () => {
  console.log('Connected to MT5 WebSocket');
};

ws.onmessage = (event) => {
  const data = JSON.parse(event.data);

  switch (data.type) {
    case 'welcome':      // 连接成功
      console.log(data.message);
      break;
    case 'event':        // 业务事件
      console.log(`[${data.event_type}]`, data.data);
      break;
    case 'heartbeat':    // 服务端心跳（空闲 15s 发送）
      break;
    case 'error':
      console.error(data.message);
      break;
  }
};

ws.onclose = () => console.log('Disconnected');
ws.onerror = (error) => console.error('WebSocket error:', error);
```

#### 3. Python 客户端

```python
import asyncio
import websockets
import json

async def subscribe_to_mt5():
    # 过滤条件通过 URL query 指定，无需发送订阅消息
    uri = "ws://localhost:8080/api/v1/ws/orders?login=1001"
    async with websockets.connect(uri) as websocket:
        async for message in websocket:
            data = json.loads(message)
            if data['type'] == 'event':
                print(f"{data['event_type']}: {data['data']}")

asyncio.run(subscribe_to_mt5())
```

### WebSocket 消息协议

#### 客户端 → 服务器

唯一支持的客户端消息是心跳 ping（可选，服务端本身每 15s 会主动发 heartbeat）：

```json
{
  "action": "ping"
}
```

#### 服务器 → 客户端

```json
// 1. 欢迎消息（连接建立后立即发送，字段随端点略有差异）
{
  "type": "welcome",
  "message": "MT5 event stream connected",
  "event_types": ["order.add", "deal.add"],
  "login": 1001,
  "symbols": "all",
  "timestamp": 1737186000000
}

// 2. 业务事件
{
  "type": "event",
  "event_type": "order.add",
  "data": {
    "login": 1001,
    "order": 12345,
    "symbol": "EURUSD",
    "...": "..."
  },
  "timestamp": 1737186000000
}

// 3. 心跳（服务端空闲 15 秒时发送）
{
  "type": "heartbeat",
  "timestamp": 1737186000000
}

// 4. 心跳响应（回应客户端 ping）
{
  "type": "pong",
  "timestamp": 1737186000000
}

// 5. 错误（鉴权失败 / Pumping 未启用等）
{
  "type": "error",
  "message": "Unauthorized"
}
```

> 交易类事件（order.*/position.*/deal.add）会附加账户快照字段：`_positions`、`_orders`、`_account`、`snapshot_complete`（快照不全时含 `snapshot_missing`），便于下游直接消费、无需回查。

---

## 消息队列推送

> ⚠️ **当前状态：未启用。** 所有部署环境均未设置 `MQ_TYPE`（notice/notice-config 的 Kafka 配置在 `.github/services/*.yaml` 中已注释，待凭证就绪后启用）。`server/mq_manager.py` 代码保留，配置 `MQ_TYPE` 后即可生效。以下内容作为启用后的参考。

### 1. Redis Pub/Sub

**优点**: 轻量级，无需额外安装  
**缺点**: 无持久化，订阅者离线时会丢失消息

```bash
# 环境变量
MQ_TYPE=redis
MQ_REDIS_HOST=localhost
MQ_REDIS_PORT=6379
MQ_REDIS_DB=0
MT5_PUMPING_ENABLED=true
```

**订阅消息** (使用 redis-cli):
```bash
# 订阅订单事件
redis-cli SUBSCRIBE mt5:orders

# 订阅所有MT5事件
redis-cli PSUBSCRIBE mt5:*
```

**订阅消息** (Python):
```python
import redis

r = redis.Redis(host='localhost', port=6379, decode_responses=True)
pubsub = r.pubsub()
pubsub.subscribe('mt5:orders')

for message in pubsub.listen():
    if message['type'] == 'message':
        print(f"Order event: {message['data']}")
```

### 2. RabbitMQ

**优点**: 企业级，支持持久化、ACK、路由  
**缺点**: 需要额外安装 RabbitMQ 服务器

```bash
# 环境变量
MQ_TYPE=rabbitmq
MQ_RABBITMQ_HOST=localhost
MQ_RABBITMQ_PORT=5672
MQ_RABBITMQ_USER=guest
MQ_RABBITMQ_PASS=guest
MQ_RABBITMQ_VHOST=/
MT5_PUMPING_ENABLED=true
```

**安装依赖**:
```bash
pip install pika
```

**订阅消息** (Python):
```python
import pika
import json

connection = pika.BlockingConnection(
    pika.ConnectionParameters('localhost')
)
channel = connection.channel()

# 声明 exchange
channel.exchange_declare(
    exchange='mt5_events',
    exchange_type='topic',
    durable=True
)

# 声明队列
result = channel.queue_declare('', exclusive=True)
queue_name = result.method.queue

# 绑定路由
channel.queue_bind(
    exchange='mt5_events',
    queue=queue_name,
    routing_key='mt5.orders'  # 或 'mt5.*' 接收所有
)

def callback(ch, method, properties, body):
    data = json.loads(body)
    print(f"Order event: {data['data']}")

channel.basic_consume(
    queue=queue_name,
    on_message_callback=callback,
    auto_ack=True
)

print('Waiting for messages...')
channel.start_consuming()
```

### 3. Kafka

**优点**: 高吞吐量，分布式，持久化，可回溯  
**缺点**: 重量级，适合大规模场景

```bash
# 环境变量
MQ_TYPE=kafka
MQ_KAFKA_SERVERS=localhost:9092
MT5_PUMPING_ENABLED=true
```

**安装依赖**:
```bash
pip install kafka-python
```

**订阅消息** (Python):
```python
from kafka import KafkaConsumer
import json

consumer = KafkaConsumer(
    'mt5-orders',  # topic: mt5-{主题名}
    bootstrap_servers='localhost:9092',
    value_deserializer=lambda m: json.loads(m.decode('utf-8'))
)

for message in consumer:
    data = message.value
    print(f"Order event: {data['data']}")
```

---

## 事件类型说明

WebSocket 事件使用 pumping `EventType` 的字符串值：

| 事件类型 | 说明 | 主要字段 |
|------|------|---------|
| `order.add` / `order.update` / `order.delete` | 挂单事件 | `{login, order, symbol, ...}` + 快照 |
| `position.add` / `position.update` / `position.delete` | 持仓事件 | `{login, position, symbol, ...}` + 快照 |
| `deal.add` | 成交事件 | `{login, deal, order, symbol, ...}` + 快照 |
| `tick` | 实时行情 | `{symbol, bid, ask, ...}` |
| `margin.call` / `margin.stopout` | 追保/强平预警 | `{login, margin_level, ...}` |
| `user.add` / `user.update` / `user.delete` | 配置变更（用户） | `{login, ...}` |

---

## 架构图

```
┌─────────────┐
│ MT5 Server  │
└──────┬──────┘
       │ Pumping API (TickSubscribe 回调 + Sink)
┌──────▼──────────────────┐
│  PumpingManager         │
│  (Real-time Events)     │
└──────┬──────────────────┘
       │ EventDispatcher (RingQueue, 满时丢最旧)
       │
   ┌───┴────────────────────┬─────────────────────────┐
   ▼                        ▼                         ▼
┌─────────────┐   ┌──────────────────────┐   ┌───────────────┐
│ gRPC Stream │   │ FastAPI WebSocket    │   │ MQ Publisher  │
│ (Subscribe*)│   │ /api/v1/ws/* :8080   │   │ (未启用)       │
└─────────────┘   │ 每连接 dispatcher 线程 │   └───────────────┘
                  │ + asyncio 有界队列     │
                  └──────────────────────┘
```

WebSocket 每个连接的内部结构：一个守护 dispatcher 线程订阅 EventDispatcher，把事件投递到该连接的有界 asyncio 队列（满时丢最旧保最新）；收发分离为 sender/receiver 两个协程，互不阻塞。连接关闭时通过 stop event 通知线程退出并取消订阅。

---

## 性能和限制

### WebSocket

- **连接数**: 理论无限，实际受服务器资源限制
- **延迟**: < 10ms (内网)
- **心跳**: 服务端空闲 15s 发送 heartbeat；客户端可发 `{"action":"ping"}` 收 pong
- **每连接队列（满时丢最旧保最新）**: quotes=256、events=512、orders/deals/positions/config=256、margin-calls=128
- **行情为什么用浅队列**: tick 只有最新价有价值，积压=陈旧延迟；256 ≈ 88 品种 × 3 个 50ms flush 窗口

### Tick 来源

- 优先使用 MT5 `TickSubscribe` 推送回调（TickSink），按品种 50ms 合并批量 flush
- `TickSubscribe` 不可用时才回退到轮询 `TickLast`（间隔 `MT5_QUOTE_THROTTLE_MS`，默认 100ms）

### Redis Pub/Sub（未启用，参考值）

- **吞吐量**: 100k msg/s；**延迟**: < 1ms；**持久化**: 无

### RabbitMQ（未启用，参考值）

- **吞吐量**: 20k msg/s (持久化模式)；**延迟**: 5-10ms；**持久化**: 支持

### Kafka（未启用，参考值）

- **吞吐量**: 100k+ msg/s；**延迟**: 10-50ms；**持久化**: 支持，可配置保留时间

---

## 故障处理

### WebSocket 重连

```javascript
function connectWebSocket() {
  const ws = new WebSocket('ws://localhost:8080/api/v1/ws/quotes?symbols=EURUSD');

  ws.onclose = () => {
    console.log('Disconnected, reconnecting in 5s...');
    setTimeout(connectWebSocket, 5000);
  };

  return ws;
}
```

### 常见关闭码

| 关闭码 | 含义 |
|--------|------|
| `4401` | 鉴权失败（`MT5_WS_AUTH_TOKEN` 已设置但 `auth` 参数不匹配） |
| `4503` | 服务端未启用 Pumping（`MT5_PUMPING_ENABLED != true`） |

### MQ 自动重连（未启用，参考）

所有 MQ Publisher 都内置了自动重连逻辑：

- RabbitMQ: 检测连接状态，publish 失败时自动重连
- Kafka: 内置重试机制（retries=3）
- Redis: 连接池自动管理

---

## 监控

- WebSocket 连接的建立/断开会记录日志（`WS /events disconnected (login=...)` 等）
- 事件队列积压时 EventDispatcher 会打 `RingQueue ... dropped N oldest events` 日志
- Prometheus 指标端口 9090（`PROMETHEUS_METRICS_PORT`）暴露连接池等指标

```python
# MQ 统计（仅启用 MQ_TYPE 后有意义）
stats = mq_manager.get_stats()
# Redis: {"type": "redis", "messages_sent": 5000}
# RabbitMQ: {"type": "rabbitmq", "messages_sent": 5000, "connected": true}
# Kafka: {"type": "kafka", "messages_sent": 5000}
```

---

## 最佳实践

1. **生产环境推荐**:
   - gRPC Stream: 后端服务间订阅（Go 客户端等）
   - WebSocket: 前端/移动端实时 UI，或不便用 gRPC 的外部系统（如 pushgateway 直接消费带快照的交易事件）

2. **按服务连接**（生产按 pumping 模式拆分部署）:
   - 订单/成交/持仓/追保/events → notice 服务（`MT5_PUMPING_MODE=orders`）
   - 行情 quotes → quotes-kline 服务（`MT5_PUMPING_MODE=symbols`，唯一产生 tick 的服务）
   - 配置变更 config-notifications → notice-config 服务（`MT5_PUMPING_MODE=users`）

3. **用户/品种过滤**:
   - 连接时通过 URL query（`login=`、`symbols=`、`event_types=`）过滤，减少无效推送

4. **错误处理**:
   - 所有推送错误都会记录日志但不影响主流程
   - 队列满时丢最旧事件保最新，消费方应按需拉取快照兜底

---

## 依赖安装

```bash
# WebSocket 服务端依赖 (fastapi/uvicorn) 已包含在 requirements.txt

# Python 客户端示例依赖
pip install websockets

# 以下仅在启用 MQ 推送时需要 (见 requirements-optional.txt)
pip install pika          # RabbitMQ 支持
pip install kafka-python  # Kafka 支持
pip install redis         # Redis 支持（已包含在 cache.py 依赖中）
```

---

## 完整示例

参见：

- `server/http_routers/ws.py` - WebSocket 服务端实现（含协议注释）
- `server/services/notification_service.py` - gRPC 流式通知实现
- `server/pumping.py` - PumpingManager / EventDispatcher / TickSink
- `server/mq_manager.py` - MQ 推送实现（未启用）
