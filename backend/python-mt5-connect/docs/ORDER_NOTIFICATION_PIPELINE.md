# 订单/持仓/成交/保证金变化 → 前端推送 全链路梳理

> 2026-08-05 整理。覆盖 `python-mt5-connect`（本仓库）→ `pushgw`（`bifufx-api/app/pushgw`）→ 前端 WebSocket 三段。
> 所有行号基于整理时的 HEAD，后续改动需要重新核对；本文档不是接口契约，是给排查问题用的机制说明。

## 0. 一图流

```mermaid
flowchart TB
    subgraph MT5["MT5 Manager Server"]
        SDK["原生 SDK 回调\nOnOrderAdd/Update/Delete\nOnPositionAdd/Update/Delete\nOnDealAdd · OnUserAdd/Update/Delete\nOnTick/OnTickStat"]
    end

    subgraph PY["python-mt5-connect（server/pumping.py）"]
        direction TB
        Sink["Order/Position/Deal/User/Tick Sink\n（各自 On* 回调）"]
        Poll["兜底轮询\n_poll_orders / _poll_positions（5s）\n_poll_margin_calls（30s·批10）"]
        SO["_handle_stop_out_deal\nDEAL_REASON_SO 事件驱动"]
        Snap["_last_orders/_last_positions/_last_account\n(内存快照, snapshot_lock)"]
        Disp["EventDispatcher\n每订阅者一个 RingQueue（丢最旧）"]
        Sink --> Snap
        Poll --> Snap
        Sink --> Disp
        Poll -.diff 后 dispatch_batch.-> Disp
        SO --> Disp
        Sink --> SO
    end

    SDK --> Sink

    subgraph OUT["出口（3 种，事件相同来源）"]
        WS["server/http_routers/ws.py\n/api/v1/ws/{events,orders,deals,\npositions,margin-calls,quotes,\nconfig-notifications}\n附带 _positions/_orders/_account 快照"]
        GRPC["gRPC NotificationService\nSubscribe*Notifications / StreamEvents"]
        MQ["MQ（Redis/RabbitMQ/Kafka）\n⚠️ 代码里已接好但没人调用，\n且所有环境 MQ_TYPE 未设置——\n当前完全不发生"]
    end
    Disp --> WS
    Disp --> GRPC
    Disp -.死链路.-> MQ

    subgraph GW["pushgw（Go, bifufx-api/app/pushgw）"]
        direction TB
        WSClient["3 条上游 WS 客户端\nevents / events-new(bifu) / quotes"]
        Order["eventCh(1024) 单 worker 保序\nhandleMT5WsNotification"]
        Trade["handleTradeEvent\n去重(login+target+ts) → 有快照直接用\n无快照→60s内用缓存/否则并行拉3个gRPC"]
        Hub["Hub：按 login 精确投递\n（不是广播再过滤）"]
        WSClient --> Order --> Trade --> Hub
    end
    WS --> WSClient

    subgraph FE["前端"]
        Client["WS /ws\nsub orderEvent / login_ids"]
    end
    Hub --> Client
```

**一句话总结每一段的可靠性策略：**

| 段 | 传输语义 | 丢包策略 |
|---|---|---|
| MT5 SDK 回调 → EventDispatcher | 事件驱动，亚毫秒级 | 有；每订阅者队列满了丢**最旧** |
| EventDispatcher → ws.py / gRPC | 拉模式（`get_events` 轮询） | 有；`asyncio.Queue`/gRPC 侧同样丢最旧 |
| ws.py → pushgw | 单条 WS，应用层心跳 | pushgw 侧摄入队列**满了阻塞**（不丢，靠这个把背压顶回 python-mt5-connect） |
| pushgw → 前端 | 按 login 精确投递 | 前端侧慢客户端**会丢**（非阻塞 `trySend`），且丢了基本不可观测 |

也就是说：**全链路唯一"绝不丢"的环节，是 pushgw 内部从 WS 读取到处理完成这一段**；再往前（python-mt5-connect 侧）和再往后（推给前端）都是有损的、丢最旧/丢最新的降级策略。这是这套系统明确的设计取舍——保证金预警、订单事件本质上都是"状态最终收敛"而不是"事件计数必须精确"的场景，所以能接受丢中间态，但要理解这个前提，否则会把"偶尔漏推一条"当成 bug 去查。

---

## 1. python-mt5-connect 侧

### 1.1 Sink 机制与 pump_mode

MT5 SDK 的回调都在 `server/pumping.py` 里，每类事件一个 Sink 类：

| Sink | 注册调用 | 回调方法 | 产生的 EventType |
|---|---|---|---|
| `OrderSink` | `api.OrderSubscribe(sink)` | `OnOrderAdd/Update/Delete` | `order.add/update/delete` |
| `PositionSink` | `api.PositionSubscribe(sink)` | `OnPositionAdd/Update/Delete` | `position.add/update/delete` |
| `DealSink` | `api.DealSubscribe(sink)` | `OnDealAdd` | `deal.add`（+ 可能触发 `margin.stopout`，见 1.4） |
| `UserSink` | `api.UserSubscribe(sink)` | `OnUserAdd/Update/Delete/Clean` | `user.add/update/delete` |
| `TickSink` | `api.TickSubscribe(sink)` | `OnTick/OnTickStat` | `tick`, `tick.stat`（50ms 攒批） |

> 代码里还有一个 `PumpingEventCallback` 类（用小写 `on_order_add` 等命名），**是死代码**——从未被实例化，而且两个方法引用了这个类自己都没定义的属性，真调用起来会直接 `AttributeError`。看到它不用管，是历史遗留。

**pump_mode 位掩码**（`PUMP_MODES` 映射表）：

```
users            -> USERS                     (0x1)
orders           -> ORDERS | POSITIONS        (0x88)   # 注意：orders 模式自带 positions
positions        -> POSITIONS                 (0x80)
symbols / quotes -> SYMBOLS                   (0x200)
trades           -> ORDERS | POSITIONS | USERS(0x89)   # 官方注释"适合 pushgw"
full / all       -> 0xffffffff
```

订阅逻辑（`_subscribe_all`）：

- `_subscribe_ticks()` 是**无条件**调用的——不看 SYMBOLS 位。SYMBOLS 位只管 `SelectedAdd()`（把品种加进 MT5 的监控列表），没加的话 tick 订阅本身成功但永远收不到数据。
- ORDERS 位会**同时**订阅 Order 和 Deal（`_subscribe_deals()` 跟着 orders 一起走）——没有单独的 deal 位。

### 1.2 事件从回调到消费者的完整路径

以 `OrderSink.OnOrderAdd` 为代表（Position 同理）：

1. `_order_to_dict(order)` 把 MT5 原生对象转成 dict（手数从 10000 制换算成 lot）。
2. 写入 `PumpingManager._last_orders[order_id]`（`_snapshot_lock` 保护）。
3. `_refresh_account_snapshot_for_login(login)`：调本地 `UserAccountGet`（**不是网络调用**，pump 本地缓存，callback 线程里允许调），刷新 `_last_account[login]`，节流 1s（`MT5_ACCOUNT_REFRESH_INTERVAL`）。
4. `dispatcher.dispatch(PumpingEvent(ORDER_ADD, order_data))`。

`DealSink.OnDealAdd` 顺序略特殊：先转 dict → **强制刷新账户快照**（`force=True`，跳过节流）→ dispatch `deal.add` → 最后调 `_handle_stop_out_deal`（见 1.4）。

`TickSink` 不会每个 tick 都 dispatch——写入 per-symbol 缓冲区，由一个 50ms 周期的后台线程批量 `dispatch_batch`，避免 tick 洪水直接怼上 EventDispatcher。

**约束**：所有 Sink 的回调方法运行在 MT5 SDK 自己的网络线程上，**禁止在回调里发起网络往返调用**（会阻塞 SDK 的事件处理）。这也是为什么 `_refresh_account_snapshot_for_login` 用的是本地 `UserAccountGet` 而不是网络版 `UserAccountRequest`。

**EventDispatcher**（`server/pumping.py`）：

- `subscribe()` 给每个订阅者建一个独立的 `RingQueue`（`deque(maxlen=N)`），大小统一由 `MT5_PUMPING_QUEUE_SIZE`（默认 1000）决定。
- **没有"tick 丢弹性队列 vs 交易事件深队列"这种区分**——所有事件类型、所有订阅者，用的都是同一种丢最旧队列，只是不同部署可以配不同的 `MT5_PUMPING_QUEUE_SIZE`。
- `get_events(subscriber_id, timeout=1.0, max_events=100)`：**有上限的生成器**——最多吐 100 条或者等 timeout 就返回（哪怕没到 100 条），调用方必须自己套 while 循环重新调用，不然会误以为流断了。
- 后台"僵尸清理"线程每 30s 检查一次，订阅者 120s 不活跃就被强制取消订阅。

**这条链路的 5 个消费者**（都在本仓库里）：

1. `server/http_routers/ws.py` 的各 WS 端点
2. `NotificationService` 的各个 gRPC streaming 方法
3. `QuotesService.SubscribeQuotes`
4. `QuotesService` 内部的 K 线聚合后台线程
5. `QueryService` 的缓存失效监听线程（订阅持仓/订单/成交事件，命中就删 Redis 里对应 login 的缓存，避免等 60s TTL）

### 1.3 兜底轮询：Sink 失效时的降级

主循环 2Hz 跑一次（`time.sleep(0.5)`），判断逻辑：**只有当对应 Sink 是 `None`（订阅失败或断连后被清掉）才轮询**，Sink 活着就完全不轮询——避免同一个事件被推两次。

- `_poll_orders`/`_poll_positions`：限流 `MT5_FALLBACK_POLL_INTERVAL`（默认 **5s**）。走连接池的 worker 子进程调用批量接口（`OrderRequestOpenByGroup("*")`/`PositionRequestByGroup("*")`），跟本地快照 diff 出 ADD/UPDATE/DELETE，一次性 `dispatch_batch`。
  - 返回 `None`（取数失败）时**必须保留旧快照，不能当成"清空"处理**——这是踩过坑后加的防御（见 `[[mt5-restart-root-cause-gil-freeze]]` 提到的 `PositionRequest(0)` 语义问题）。
- 行情轮询是独立的第二个线程：Tick Sink 活着就完全不轮询；死了才用 `TickLast` 批量补，`MT5_QUOTE_POLL_BATCH`（默认 30 品种/轮）轮转。
- **每次重连成功后**，无论 Sink 死活，都会跑一次 `_warmup_trade_snapshots()`（订单+持仓+margin 各查一次），保证 WS 客户端一上来就有完整快照可用。

**轮询 vs Sink 的行为差异**：Sink 是精确事件（新增/修改/删除分得清）、亚毫秒延迟；轮询是 0-5s 延迟的"整体 diff"，中间态会被吃掉（同一个订单在 5s 内改了两次，轮询只看到最终状态），且分不清"字段被改"和"整条记录被换了一个新对象"。

### 1.4 margin_call / stop_out：两条独立路径，故意设计成两条

这是本文档最值得记住的一段——之前对话里已经过一轮，这里整理成最终版本：

**路径 A：轮询预警**（`_poll_margin_calls`，30s/批10，2026-08-04 刚从 10s/批30 降频）

- 候选账户只来自"当前有持仓"的本地快照（`_last_positions`）。
- 轮转分批，负载跟持仓账户总数解耦。
- 用网络版 `UserAccountRequest`（不是本地 Get）——因为要拿含浮动盈亏的真实 Equity，本地/批量接口的 Equity 不含浮盈会让预警失真。
- 状态机：`margin_level <= stop_out阈值(30%)` → `stop_out`；`<= margin_call阈值(50%)` → `margin_call`；否则 `normal`。**只在状态跳变时才 dispatch 事件**，从异常恢复到 `normal` 只写日志、**不发事件**——下游看不到"已恢复"这个信号。

**路径 B：事件驱动的强平快捷通道**（`_handle_stop_out_deal`，挂在 `DealSink.OnDealAdd` 里）

- 触发条件：这笔成交的 `Reason == DEAL_REASON_SO`（MT5 判定为强平成交）。
- **为什么必须单独加这条**：强平是瞬时的——等轮询轮到这个账户时，触发强平的那笔持仓已经被平掉了，`margin` 变成 0，直接落进 `_check_margin_levels` 的"无持仓跳过"分支，**永远不会被判定为异常**；而且轮询的候选池本身就来自"当前有持仓"的快照，持仓已经没了根本不会被选中。`DEAL_REASON_SO` 是唯一在那一刻还能拿到的信号。
- 触发后直接写 `_last_margin_status[login] = 'stop_out'`（跟轮询状态机保持一致，避免下一轮轮询又误判成"跳变"），dispatch `STOP_OUT` 事件。

**这条设计里唯一的"洞"**：`margin_call`（预警，不是强平）**没有**事件驱动捷径，还是完全依赖 30s×批10 的轮询节奏——持仓账户数一多，某个账户的预警最多可能晚到 `30 × ceil(N/10)` 秒才被发现。降频之后这个数字比之前更大了，是主动接受的代价（换 MT5 负载降低）。

### 1.5 WebSocket 出口（`server/http_routers/ws.py`）

模块 docstring 说自己是"把 gRPC streaming 接口用 FastAPI WebSocket 包一层"——**这句话不准确**，实际上每个端点是自己开线程直接订阅 `pumping.dispatcher`，跟 gRPC 服务完全独立，只是端点命名对应了一下。

| 路径 | 事件类型 | 队列上限 | 过滤 |
|---|---|---|---|
| `/events` | 可选（默认全部） | 512 | login, symbols |
| `/orders` | order.* | 256 | login |
| `/deals` | deal.add | 256 | login |
| `/positions` | position.* | 256 | login |
| `/margin-calls` | margin.call/stopout | **128** | login |
| `/quotes` | tick | 256 | symbols |
| `/config-notifications` | user.* | 256 | 无 |

**关键机制——快照拼接**：对 `order.*`/`position.*`/`deal.add` 这几类事件，转发前会主动把 `_last_positions`/`_last_orders`/`_last_account` 拼进 `data["_positions"]`/`_orders`/`_account`，外加 `snapshot_complete`/`snapshot_missing` 标记。代码注释写得很直白：**这就是专门为 pushgw 做的**，让它不用再额外发一次 gRPC 就能拿到完整快照。这个契约要是改了，pushgw 那边直接就瞎了（pushgw 的"快照优先、没快照才回落到并行拉 3 个 gRPC"逻辑完全依赖这个字段）。

**队列策略**：`_enqueue_threadsafe` 满了就先 `get_nowait()` 丢最旧再塞新的——所有端点、包括交易事件和保证金预警，全部是**丢最旧**，没有一处是无损的。2026-07-11 那次重写（`dc68b45`）把原来"一条消息固定卡 50ms"的实现换成了发送/接收双协程，实测吞吐从 20 msg/s 提到 70k msg/s，这是当时最大的一次性能修复。

鉴权：`?auth=` 跟 `MT5_WS_AUTH_TOKEN` 比较，**这个环境变量不设置就等于关闭鉴权**。

### 1.6 gRPC streaming 出口（`NotificationService`）

proto 定义了 7 个 streaming 方法（`SubscribeOrderNotifications`/`SubscribeDealNotifications`/`SubscribePositionNotifications`/`SubscribeMarginCallNotifications`/`SubscribeConfigNotifications`/`SubscribeQuotes`/`StreamEvents`），实现方式跟 ws.py 平行独立：各自 `dispatcher.subscribe()` 一批事件类型，`while context.is_active()` 循环 `get_events`，按 login 过滤后 `yield`，每 10s 无事件就补一条心跳保活流。

**已确认的活 bug（非猜测，已用 `tests/.venv`（protobuf 7.35.1，跟 gencode 版本兼容）实测验证）**：

```bash
$ python3 -c "import pb2 as pb; pb.OrderNotification(user_id=123)"
ValueError: Protocol message OrderNotification has no "user_id" field.
```

`_convert_order_event_to_notification`（`notification_service.py:558`）用 `user_id=event.data.get('login', 0)` 构造 `OrderNotification`，但这个 protobuf message 没有 `user_id` 字段（proto 里叫 `login`，`proto/notification.proto:58`）。这个 `ValueError` 在 `notification_service.py:214-215` 被 `except Exception as e: logger.debug("Get event error: %s", e)` 吞掉——**只有 debug 级别**，生产环境默认 INFO 级别的 root logger 完全看不到这条日志。

实际后果：`SubscribeOrderNotifications` 每来一条真实的 ORDER_ADD/UPDATE/DELETE 事件，转换时立刻抛异常，事件已经从 `RingQueue` 里被消费掉（不会重投），直接静默丢弃；客户端只会收到最初一条 SUBSCRIBED，之后每 10s 一条心跳（`HEARTBEAT_INTERVAL`），**永远收不到真正的订单通知**，而且日志里没有任何可见痕迹。同一批转换函数里 deal/position/config/margin 都是对的（用的是 `login=`），只有 order 这一个写错了。

`StreamEvents` 还有个单独的问题：跟其他 5 个方法不同，它**没有套外层 while 循环**，`get_events` 一超时（最多等 5s）或者攢够 100 条就直接返回、方法结束——客户端必须自己重连。ws.py 端点在 `e3a217a` 那次修复过同类 bug，`StreamEvents` 没跟着改。

### 1.7 MQ：接口都写好了，但目前完全不会发生任何事

`create_mq_manager_from_env()`（`server/mq_manager.py`）是一个三选一的抽象层（`MQ_TYPE=redis/rabbitmq/kafka`，Kafka 那档明确是给 AWS MSK 用的），看起来像是给 WS/gRPC 之外再加一条推送通道。

**实际情况：这是一段接好了但完全没被使用的死代码。**

- 唯一的调用点 `NotificationService._send_notification()` 在整个仓库里**没有任何生产代码调用它**，只有单测在调。
- 所有环境（notice.yaml/notice-config.yaml）里 `MQ_TYPE` 相关配置都被注释掉了，写着"Kafka MQ 暂时禁用（生产者功能待凭证就绪后启用）"。
- 结论：目前活着的推送通道只有 WebSocket（8080/http）和 gRPC streaming（9001）这两条，都直接读同一个 `EventDispatcher`，是同一份事件的两个出口，不是"主备"或"不同事件类型分流"的关系。MQ 现在就是纯粹的死重量，不用把它当成一条实际存在的链路来排查问题。

### 1.8 各微服务在这条链路里的角色

`.github/services/` 下 12 个 yaml，只有 4 个开了 `MT5_PUMPING_ENABLED=true`：

| 服务 | pump_mode | 队列大小 | 在这条链路里干什么 |
|---|---|---|---|
| **notice** | `orders`（=ORDERS\|POSITIONS） | 1024 | 订单+持仓的 Subscribe*Notifications / `/api/v1/ws/{events,orders,deals,positions,margin-calls}`，是这条链路的主力出口 |
| **notice-config** | `users` | 1024 | 只服务 `SubscribeConfigNotifications` / `/api/v1/ws/config-notifications` |
| **quotes-kline** | `symbols` | 1024 | 唯一真正产生 tick 的部署；`SubscribeQuotes` / `/api/v1/ws/quotes` |
| **cache** | `trades`（=ORDERS\|POSITIONS\|USERS） | 默认1000 | pumping 只用来**内部**加速：缓存失效监听 + `GetUser`/`GetPositions`/`GetAccount`(无持仓时) 走本地 Get，不对外暴露 Subscribe 类 RPC |

其余 8 个服务（admin/balance/common/config/monitoring/reports/trade/trade-async）`MT5_PUMPING_ENABLED=false`，跟这条通知链路完全无关。

> 注意：WS 路由是挂在"任何开着 HTTP 且有存活 PumpingManager 的 pod"上的（代码层面无差别），实际是靠 Envoy 的 HTTPRoute 规则把流量摆到对的 pod——也就是说 `cache` 的 pod 理论上也能应答 `/api/v1/ws/*`，只是网关没把这类路径导过去。

---

## 2. pushgw 侧（`bifufx-api/app/pushgw`）

### 2.1 上游：3 条 WS 连接，不是 1 条也不是 2 条

`mt5_ws` 配置块现在有 **3** 个目标（`config.go`）：

| 链路 | 目标 | 用途 |
|---|---|---|
| `events` | `mt5_ws.url` | 老 MT5 服务器的订单/持仓/成交/保证金事件 |
| `events-new` | `mt5_ws.new_url`（新增，2026-07-30） | **新 bifu MT5 服务器**的同一套事件——账户迁移后，一个 login 只会落在其中一台，两条链路的事件送进同一个处理队列也不会乱序 |
| `quotes` | `mt5_ws.quotes_url`（三个环境都留空 ⇒ 复用 `url`） | tick，专门分离出来避免跟交易事件抢道 |

- **没有订阅消息**——过滤是靠连接时的 `?event_types=` 查询参数，不是运行时发 subscribe 帧。
- 心跳是 `{"action":"ping"}` 每 **30s**（不是网上流传的 15s/`{"type":"ping"}`——那是旧版本的行为，已经变了）。
- **上游连接没有设置任何读超时**（`SetReadDeadline`/`SetPongHandler` 都没配）——半开连接（对面已经死了但 TCP 没断）会让读循环永久卡住，30s 应用心跳是唯一的存活探测，而且这个心跳发失败只打日志，不会主动触发重连。这是当前实现里一个真实的可靠性缺口。
- 订阅的事件类型是硬编码列表：`order.*`, `position.*`, `deal.add`, `margin.call`, `margin.stopout`——故意不包含 `tick`（tick 走独立链路）。

### 2.2 收到事件后怎么处理：快照聚合，不是简单转发

**这是最容易理解错的一点：pushgw 几乎不转发 python-mt5-connect 发过来的原始数据。** 对 order/position/deal 事件，合成给下游用的结构里**只留了 login 和时间戳**，别的字段（ticket、symbol、volume、price……）全部丢弃——真正的数据全部来自：

1. **优先用 ws.py 附带的快照**（`_positions`/`_orders`/`_account`，见 1.5）——直接用，零额外调用。
2. 快照缺失时（**只有 margin_call/margin.stopout 走这条**，因为 python-mt5-connect 那边没有给 margin 事件挂快照）：先看 60 秒内是否有缓存快照可用，没有就**并行发 3 个 gRPC 调用**（持仓、账户权益、挂单），30s 超时；调用期间如果新快照到了，RPC 结果会被丢弃让新快照优先。

**单 worker 保序**：不管 `events` 还是 `events-new` 链路进来的消息，都塞进同一个容量 1024 的 channel，由**唯一一个** goroutine 顺序处理——塞不进去就阻塞（这是全链路唯一真正"背压回上游、绝不丢"的环节）。2026-07-11 之前是"每条消息一个 goroutine"，会导致乱序（旧价格覆盖新价格），那次改成单 worker 顺序处理修的就是这个。

**去重**：按 `login + 事件粗分类(orderEvent/positionEvent/dealEvent/marginCallEvent) + 时间戳`做 key，新事件的时间戳 `<=` 已记录的最新时间戳就丢弃。粒度是"分类"不是"具体某个订单"，所以理论上两个不同订单如果毫秒级时间戳完全相同会被合并成一次推送——目前认为可接受，因为推送的是"整体快照"，状态最终是收敛的，只是事件条数会少于实际发生的变更次数。

### 2.3 下游：按 login 精确投递，不是广播

前端连 `/ws` 后发 `{"type":"sub","event":"orderEvent","login_ids":[...]}`（一次最多 10 个 login）。pushgw 维护一张 `login -> 订阅的客户端集合` 的表，事件来了直接查表推给订阅了这个 login 的客户端——**不是**广播给所有连接再让前端自己按 login 过滤。行情（`symbol_update_batch`）和 market watch 才是真正的广播。

**下游丢包策略跟上游正好相反，且监控覆盖的不对称已逐行核实**：`trySend`（`hub_types.go:73-85`）是 `select...default` 非阻塞发送，客户端 buffer（`write_buffer_size_per_client`，三环境都是 1024）满了直接返回 `sendFull`。orderEvent 的调用方（`hub_trade.go:184-190`）对 `sendFull` 只做了 `logDebug(...)`，**没有任何 Prometheus 指标**。对比同一个 hub 里 tick 走的丢包路径（`hub_broadcast.go:84-95`）：同样是 `sendFull`，那边不仅每 100 次丢包打一条 `logWarn`，还会 `metrics.ConnectionClosedReasons{reason:"buffer_full"}.Inc()` 计入 Prometheus。**同一份代码里两条并行路径待遇完全不同**：tick 丢包可观测、orderEvent（覆盖订单/持仓/成交/保证金全部事件）丢包不可观测。这跟前面提到的"全链路唯一不丢的环节是 pushgw 内部处理"形成反差：数据进 pushgw 时不丢,但推给前端这一步可能丢,而且丢了没人知道。

**订阅即补快照**：`sub orderEvent` 时如果缓存里有这个 login 的快照就立即推一次；没有就后台发 3 个 gRPC 拉一次再推——保证前端一订阅就能拿到当前状态，不用等下一次事件触发。

### 2.4 margin_call/stop_out 在 pushgw 里是怎么处理的

**以下均已直接读 pushgw 源码逐行核实，非转述**：

- `hub_mt5_ws.go:528-554` 的 margin.call/margin.stopout 分支，只往 `account` 对象里塞了 `login/equity/margin/marginFree/marginLevel` 五个字段，`balance`/`credit`/`profit` 从来没出现在发给 `handleTradeEvent` 的 JSON 里。
- `buildAccountDataWithSnapshot`（`hub_trade.go:304-350`）的账户数据优先级是"事件数据 > WS快照 > gRPC拉取"，**事件数据分支永远排第一**；而 marginCallEvent 的 `accountFromEvent` 是**无条件赋值**的（`hub_trade.go:75`：只要 JSON 解析成功就非空）。两者叠加的后果是：**每一次 margin_call/stop_out 推送，`balance`/`credit`/`profit` 保证是 0，而且会盖掉本来可能存在于快照或 gRPC 里的正确数据**——不是"缺失时兜底为0"，是"明知道快照/gRPC 可能有对的数据，但优先级设计导致用不上"。
- **`margin_call`/`stop_out` 的类型区分在 pushgw 内部被丢弃是确认的**：`types.MarginCallEventArgument`（`types.go:169-173`）确实定义并解析了 `Type` 字段（JSON tag `"type"`），但 `handleTradeEvent` 的 `marginCallEvent` 分支（`hub_trade.go:69-76`）只读了 `.Account.Login`、`.Account`、`.TimeMsc`，从未读取 `.Type`——全仓库 grep 也确认没有第二处读它。最终两种事件统一包装成跟普通订单事件一模一样的 `orderEvent` 消息发给前端，前端**完全看不出这次推送是保证金预警还是已经被强平**。如果产品上需要区分展示（比如"已强平"弹窗 vs "请追加保证金"提示），现在这条链路给不了这个信号。

### 2.5 输出格式：所有事件类型，最终都是同一个 `orderEvent`

无论上游是 order/position/deal/margin_call/stop_out 中的哪一种，pushgw 组装完的最终推送消息，`event` 字段永远是字符串 `"orderEvent"`，`data` 里是账户 7 个金额字段 + 持仓列表 + 挂单列表。**前端没有任何字段能区分这次推送的触发源**，只能靠对比数据本身的变化（比如持仓列表少了一条 = 平仓了）去猜发生了什么。

### 2.6 REST API 现状

proto/OpenAPI 里只声明了 4 个跟行情/搜索相关的只读接口（`MarketWatchMany`/`SearchSuggestions`/`GetCoinDetail`/`SetCustomPriceList`），下单/平仓/撤单/改单是几个**手写的、完全不在 proto 里**的 POST 接口。**没有单独的"查当前持仓/账户快照"REST 接口**——想拿快照只能走 WS 的 `sub orderEvent`，这是唯一入口。

### 2.7 三个环境的关键差异

- 拓扑一致：都是"一条连 python-mt5-connect（老MT5）+ 一条连 bifu MT5 + 一条 quotes（复用第一条的 host）"。
- **`ping_wait`**（多久没收到前端心跳就把连接踢掉）：dev 40s，staging/main **20s**。前端如果是按"15s 发一次心跳"这个老文档写的节奏，在生产环境只有 5s 容错空间，稍微抖一下就被判定超时踢掉——这是"dev 好好的、生产老掉线"这类反馈的一个很现实的候选原因。
- 上游 WS 三个环境都**没有配置鉴权 token**。
- `oneZero FIX` 三环境都是禁用状态，确认 MT5 WS 目前是唯一真实行情/事件源，跟本仓库那份历史 memory 的结论一致，没有变化。

---

## 3. 已知问题清单（按影响面排序，非严格优先级）

| # | 位置 | 问题 | 影响 |
|---|---|---|---|
| 1 | `notification_service.py:558` | **[已用 protobuf 实测确认]** 用不存在的 `user_id=` 关键字构造 `OrderNotification`（proto 字段名是 `login`），`ValueError` 被 debug 级别日志吞掉（`:214-215`） | `SubscribeOrderNotifications` 完全发不出真实订单通知，只有 SUBSCRIBED+心跳，生产日志里看不到任何异常痕迹 |
| 2 | pushgw `hub_mt5_ws.go:528-554` + `hub_trade.go:304-350` | **[已读源码确认]** margin 事件只填 equity/margin/marginFree/marginLevel，`balance/credit/profit` 恒 0；因"事件数据"优先级最高且无条件赋值，这个 0 值会**盖掉**快照/gRPC 里可能存在的正确数据；`Type`（margin_call/stop_out）字段解析后从未被读取 | 保证金推送账户数据不全且**可能覆盖掉正确数据**，前端无法区分预警/强平 |
| 3 | pushgw 上游 WS 客户端 | 没有读超时/心跳失败不触发重连 | 半开连接会让 pushgw 卡在"已连接但收不到任何数据"的假活状态，直到进程重启 |
| 4 | pushgw `hub_trade.go:187-188` vs `hub_broadcast.go:84-95` | **[已对比同仓库两条路径确认]** orderEvent 丢包只有 `logDebug`；同一 hub 里 tick 丢包有 `logWarn`(每100次)+ Prometheus 计数器，两者监控覆盖不对称 | orderEvent（订单/持仓/成交/保证金全部事件）丢给前端这一步完全不可观测 |
| 5 | python-mt5-connect `_poll_margin_calls` | `margin_call`（预警）没有事件驱动捷径，只能等轮询 | 降频后预警最多可能晚到 `30×⌈N/10⌉` 秒 |
| 6 | python-mt5-connect `_check_margin_levels` | 从异常恢复到 `normal` 不发事件 | 下游拿不到"已恢复正常"的信号 |
| 7 | `notification_service.py` 的 5 个 `Subscribe*` 方法 | `subscriber_id` 在 `try` 内赋值、`finally` 里用 | 赋值前抛异常会变成 `UnboundLocalError`，掩盖真实错误 |
| 8 | `NotificationService.StreamEvents` | 没有外层 while 循环，最多 100 条或 5s 空闲就结束 | 客户端必须自己处理重连，跟其他方法行为不一致 |
| 9 | staging/main `ping_wait=20s` vs 前端约定的 15s 心跳节奏 | 容错空间只有 5s | 生产环境更容易出现"莫名其妙掉线重连" |
| 10 | 各处过期文档 | `quotes-kline.yaml` 注释还说 notice 队列是 10000（实际 1024）；pushgw README 里的 `/jc/ws`、`{"type":"notification","topic":...}`、`mt5WsSubscribe()` 等描述均已过时 | 排查问题时对着旧文档找，会找错方向 |

---

## 4. 给排查问题时的几条经验法则

1. **先分清是"事件驱动"还是"轮询兜底"在起作用**：看日志里有没有 "Sink subscription inactive, entering fallback polling" 这类警告；轮询模式下的延迟是秒级的，不是 bug。
2. **前端反馈"漏收到一条推送"时，先看是链路哪一段丢的**：python-mt5-connect 的 EventDispatcher/WS 队列丢最旧、pushgw 下游 `trySend` 丢最新——这两处都不留痕迹（后者尤其隐蔽，见问题#4）。只有 pushgw 内部摄入到处理这一段是绝对不丢的。
3. **前端拿到的所有"订单/持仓/成交/保证金"推送，事件名都叫 `orderEvent`**，想知道具体触发源要么看数据差异，要么去查 python-mt5-connect 这边的原始日志。
4. **不要假设 MQ 在工作**——它现在是死代码，任何"是不是走了 Kafka"的猜测可以直接排除。
5. **margin_call 和 stop_out 在 pushgw 之后就分不清了**，如果前端产品需要区分展示，现在这条链路给不了这个信号，需要单独设计（比如在 python-mt5-connect 的 WS 快照里也给 margin 事件挂上 `_account`，或者在 pushgw 里保留 `evtType` 字段透传给前端）。

---

*本文档由两次独立的代码调研（python-mt5-connect 仓库 + bifufx-api/app/pushgw 仓库）交叉整理而成，所有结论均附带具体文件行号来源，但行号会随代码演进漂移，引用前建议用文中提到的函数名重新 grep 一次确认。*
