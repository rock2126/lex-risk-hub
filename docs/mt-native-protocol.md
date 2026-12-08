# MT4 / MT5 原生只读接口与协议

[适用范围](#适用范围) · [MT5 只读 SDK 接口](#mt5-只读-sdk-接口) · [MT5 握手与账户同步](#mt5-握手与账户同步) · [MT5 帧头与消息边界](#mt5-帧头与消息边界) · [MT4 只读会话 API](#mt4-只读会话-api) · [MT4 连续流与消息边界](#mt4-连续流与消息边界) · [MetaQuotes 终端参考](#metaquotes-终端参考)

## 适用范围

| 协议 | 已观察的服务端版本 | 已确认的只读行为 |
| --- | --- | --- |
| MT4 | build 1470、1492 | 初始账户同步后，同连接接收报价、交易记录变更和心跳。覆盖 3 个账户，每轮观察 65–80 秒。 |
| MT5 | build 6230 | 初始账户同步后，同连接接收报价和账户交易事件，并可查询历史成交。两个账户的连续观察窗口分别为 85 秒、70 秒。 |

MT5 客户端参考版本为 build 6300。表中的连接时长是观察窗口。跨交易日和周末维护期间的连接行为尚未确认。

方向以客户端为基准。偏移从所在帧、载荷或记录的首字节起算，表中注明基准。多字节整数和浮点字段均使用小端序。下文的样本长度用于识别已知布局，变长消息仍按计数和长度字段解析。

## MT5 只读 SDK 接口

### 连接参数

| Config 字段 | Go 类型 | 约束 |
| --- | --- | --- |
| IPAddress、Port | string、int | 已核验的接入点 IPv4 或 IPv6 地址，端口 1–65535。IPv6 地址不含 zone。 |
| Server、Login | string、uint64 | 交易服务器名称须非空，登录号大于零。 |
| Password | string | 投资者密码，合法 UTF-8，无 NUL，转换后占 1–32 个 UTF-16 代码单元。 |
| InstallationNumber、DeviceID | uint64、string | 可选的安装实例编号和设备标识。 |
| MarketCache | []byte | 可选的品种目录缓存描述。 |

读取快照、历史和建立持续订阅均需配置匹配的挑战计算程序与终端镜像，对应环境变量为 `MT5_COMPUTE_WORKER` 和 `MT5_TERMINAL_IMAGE`。已核对的镜像版本为 5.0.6300（5251）。

### 请求与结果

```go
func Probe(ctx context.Context, cfg Config) (Result, error)
func Fetch(ctx context.Context, cfg Config) (Result, error)
func FetchWithOptions(ctx context.Context, cfg Config, options SnapshotOptions) (Result, error)
func FetchHistory(ctx context.Context, cfg Config, window HistoryRange) (HistoryResult, error)
func FetchHistoryWithOptions(ctx context.Context, cfg Config, window HistoryRange, options HistoryOptions) (HistoryResult, error)
func OpenSession(ctx context.Context, cfg Config, opts SessionOptions) (*Session, error)
```

| 操作 | 成功结果 |
| --- | --- |
| Probe | 服务端证明通过。结果只填充配置中的服务器名称，读取余额或判断投资者标记需调用 Fetch。 |
| Fetch | Result 包含 Account、Positions、Orders 和目录同步信息。Account 提供余额、信用、币种、杠杆和投资者标记。 |
| FetchHistory | HistoryResult 包含 Account 和 Deals。每笔成交含成交号、订单号、持仓标识、方向、成交时间、价格、数量、利润、佣金、隔夜费和手续费。 |
| OpenSession | 首次账户同步完成后返回会话。可读取初始快照、订阅行情及查询同连接历史。 |

`HistoryRange.Start`、`End` 为 uint32，单位是服务器墙钟秒，范围为左闭右开区间，须满足 `Start < End <= 2147483647`。相邻窗口可以共用一个边界。成交字段 `WallTimeMS` 保留毫秒，`VolumeUnits` 每 100,000,000 单位为一手。

`Account.IsInvestor()` 返回同步账户记录中的权限标记。`MarginAvailable` 标明已用保证金是否可用，缺失时不能用数值零解释。快照保证金计算覆盖无挂单且规则齐全的 CFD Leverage 持仓。挂单触发价可能缺失。

### 持续订阅

```go
func (s *Session) Subscribe(ctx context.Context, symbols []string) error
func (s *Session) Snapshot() Result
func (s *Session) Events() <-chan StreamEvent
func (s *Session) FetchHistory(ctx context.Context, window HistoryRange) (HistoryResult, error)
func (s *Session) SymbolSpecs() map[string]SymbolSpec
func (s *Session) SubscribedSymbols() []string
func (s *Session) Health() SessionHealth
func (s *Session) Err() error
func (s *Session) Close() error
```

Subscribe 按品种名增量订阅，重复订阅具有幂等性。Snapshot 返回当前账户状态副本。Events 通过有界通道交付事件。

| StreamEvent.Type | 读取方式 |
| --- | --- |
| tick | Ticks 含按品种合并后的报价。HasBid、HasAsk、HasLast 表示本次携带的字段。 |
| account、order、position | Snapshot 提供事件时点的账户状态。position 事件可附带 Deal。 |
| config_invalid | 品种、分组或保证金等配置发生变更，需要重新同步相关状态。 |
| disconnected | 会话已断开。可通过 Err 和 Health 查看断连原因。 |

默认心跳间隔为 10 秒，读空闲超时为 60 秒，维护帧间隔为 3 小时，事件缓冲区容量为 64。Health 提供收发时间、帧计数、丢弃事件数和 NeedsResync 标记。出现 NeedsResync 时，应重新取得完整快照再继续依赖增量事件。

### 错误与超时

无效连接配置或历史区间返回 ErrConfig，目录中找不到品种返回 ErrSymbolNotFound。NetErrorClass(err) 区分连接、读写超时、认证拒绝、对端关闭、帧截断、解压失败和协议不匹配。FetchHistoryWithOptions 的 HistoryError 另带出错阶段，可区分 connect、handshake、account_sync 和 deals。调用方通过 context 控制整个请求期限，HistoryOptions.SetupTimeout 可单独限制历史查询前的建连、认证和账户同步时间。

## MT5 握手与账户同步

适用范围为服务端 build 6230 的只读账户连接。一次认证成功只确认本次握手，账户身份、投资者标记和持仓数据在首次同步中确认。

| 阶段 | 输入或消息 | 完成条件 |
| --- | --- | --- |
| 建立 TCP 连接 | 已核验的接入地址与端口 | 连接可读写。 |
| 扩展挑战 | 客户端请求挑战，服务端返回版本和挑战材料 | 响应与当前握手阶段及请求序号匹配。部分接入点支持直接扩展握手，另有先协商再切换的变体。 |
| 双向认证 | 客户端提交对服务端挑战的证明及新的客户端挑战 | 服务端报告成功，客户端按协商的能力位验证服务端证明。已观察的 build 6230 会话采用 SHA-256 证明。 |
| 首次同步 | 客户端发送 0x0C，声明同步选项和目录缓存状态 | 收齐相同类型、相同请求序号的全部分片，末片带结束标志。 |
| 交付账户快照 | 解析账户、目录、持仓和挂单区段 | 核对返回账户与请求登录号，再读取账户权限与资金字段。 |

### 状态与同步区段

认证通过后，入站和出站载荷各自维护连续状态。重连时重新握手，序号与载荷状态属于各自的 TCP 连接。服务端签发的重连状态可用于同一账户与接入点的后续认证。分片头、压缩和结束位见[MT5 帧头与消息边界](#mt5-帧头与消息边界)。

| 首次同步响应区段 | 内容 | 使用规则 |
| --- | --- | --- |
| 0x07 | 品种目录 | 全量同步或缓存失效时可收到完整目录。后续报价订阅使用目录中的 symbol_id。 |
| 0x24 | 持仓记录 | 当前布局每条 672 字节。成交关联使用持仓标识，当前原生票号单独保存。 |
| 0x25 | 账户记录 | 在对应版本的 2996 字节记录中核对账号，读取余额、信用、杠杆与权限。 |

账户权限掩码的 0x08 位表示投资者模式，0x04 位表示服务端禁止交易，两者应分别读取。首次同步仅收到品种目录便出现 EOF，或到期仍缺最终分片时，应报告同步不完整。此时余额、持仓和权限状态均为未知。

投资者授权允许查看账户状态与交易历史，进行交易需要主密码权限。[MetaQuotes 账户授权说明](https://www.metatrader5.com/en/terminal/help/startworking/authorization)

## MT5 帧头与消息边界

| 帧内偏移 | 字段 | 类型 | 含义 |
| --- | --- | --- | --- |
| 0 | Type | uint8 | 消息类型 |
| 1 | Length | uint32 | 此分片的线上载荷字节数，整帧长度为 9 + Length |
| 5 | Sequence | uint16 | 当前序列空间中的编号 |
| 7 | Flags | uint16 | 位 0 表示压缩，位 1 表示消息末片 |

帧头保持明文。认证后，入站和出站分别维护跨帧滚动状态。读取方按 TCP 字节顺序收齐 9 字节头及指定长度的载荷，再转换载荷。即使业务层忽略某个消息类型，也须消费该帧并推进对应方向的状态。零载荷心跳不改变载荷状态。

压缩分片解码后的前 8 字节依次为解压长度和压缩长度，各占 4 字节，随后为 LZO1X 压缩块。先校验长度和接收上限，再解压每片。以 (Type, Sequence) 归并分片，只在 Flags 的位 1 置位后交付完整消息。不同消息的分片可以交错。超过上限、声明长度与实际不符、解压失败或末片前遇到 EOF，均不得交付部分结果。

### 消息类型与序号

| Type | 方向 | 语义 |
| --- | --- | --- |
| 0x0A | 双向 | 心跳。Length 为 0，Flags 为 0x02。 |
| 0x0C | 双向 | 初始账户同步。响应回显请求序号，可分片。 |
| 0x0D / 0x1F | 控制 | 会话控制 / 周期维护。客户端维护帧为零载荷，周期 3 小时。 |
| 0x32 / 0x33 | 入站 | 增量 Tick / 订阅后的初始行情快照。 |
| 0x34 / 0x38 | 入站 | 市场深度 / K 线更新。 |
| 0x35 / 0x36 / 0x37 | 入站 | 新闻 / 邮件 / 账户及交易事件。 |
| 0x65 / 0x66 | 双向 | 交易历史 / 行情历史。0x65 回复回显请求序号，可在持续接收行情期间分片返回。 |
| 0x69 | 双向 | 按品种 ID 订阅行情及返回回执。 |
| 0x6A | 出站 | 市场深度订阅。空列表载荷为 4 个零字节。 |

0x0C 和 0x65 的回复可按类型及客户端请求序号匹配。订阅回执、行情和心跳属于服务端自己的序列空间。已观察到首次 0x69 回执序号为 1，随后的 0x33 为 2，0x32 和 0x0A 共用递增序号。订阅回执按请求顺序及回执内的品种 ID 核对。0x36 和 0x37 使用第三个序列空间。

客户端写空闲 10 秒时发送 0x0A，服务端心跳观察间隔为 20 秒。客户端读或写空闲达到 60 秒时判定连接失活。

### 订阅与 Tick

| 0x69 载荷 | 字段顺序 |
| --- | --- |
| 请求 | 子类型 0x09（uint8）、数量（uint32）、对应数量的 symbol_id（各 uint32） |
| 回执 | 状态（uint32）、子类型 0x09（uint8）、数量（uint32）、逐项的 symbol_id 和属性值（各 uint32）。已观察的属性值为 0x000a0200。 |

symbol_id 取自全量 0x07 品种目录记录的偏移 1444。品种名位于字节区间 [8,72)，编码为 UTF-16LE。偏移 1424 为 digits（uint32），1648 为合约大小（float64），1660 为计算模式（uint32）。

0x32 和 0x33 都使用低位在前的位流。0x32 每条记录先读 symbol_id、time_sec、mask。0x33 的顺序为 symbol_id、mask、time_sec。整数的位宽前缀由若干个 2 位值组成，累加到首个小于 3 的值为止，数据位宽为累加值乘 2。位宽不得超过字段类型上限。每条记录结束时，位游标移至 `(bitPos & ~7) + 8`。

| 0x32 掩码 | 随后出现的字段，按位号升序读取 |
| --- | --- |
| 0x01 / 0x02 / 0x04 | Bid / Ask / Last 定点价格。价格按有符号原值除以 10 的 min(digits, 11) 次方还原。 |
| 0x08 / 0x10 / 0x20 | 整数成交量 / 扩展字段 / 标志字段。标志字段上限为 2 字节。 |
| 0x40 / 0x80 / 0x100 | 秒内毫秒 / 扩展字段 / 成交量小数部分。扩展成交量为整数部分 × 100,000,000 + 小数部分。 |
| 位 9 及以上 | 对每个置位字段消费一个变长整数，数据宽度上限为 8 字节。 |

每帧可含多条 Tick。按 symbol_id 独立合并报价。例如仅出现 0x01 时更新 Bid，保留上次 Ask。两侧均缺失时仍可更新时间。完整时间戳为 time_sec × 1000 加秒内毫秒。

### 账户推送与持仓字段

0x37 载荷解压后的首字节为业务子类型。账户事件和交易历史查询可以与报价交错到达。

| 子类型 | 内容 | 解压后载荷边界 |
| --- | --- | --- |
| 0x13 | 账户资金、杠杆、权限 | 已观察到账户更新载荷为 3217 字节。 |
| 0x1F / 0x20 | 活动订单 / 历史订单 | 子类型后跟 uint32 计数和每条 788 字节记录。单条载荷共 793 字节。 |
| 0x21 | 成交与持仓联动 | 子类型、uint32 计数，随后为复合记录。单条且两列表为空时共 1765 字节，含 152 字节头、672 字节成交、672 字节持仓、192 字节关联区、64 字节扩展及两个 4 字节列表计数。 |
| 0x23 | 交易请求状态通知 | 按通知处理。 |
| 0x07 / 0x08 / 0x09 / 0x11 / 0x28 / 0x87 | 品种、分组、点差或杠杆变更 | 使相关配置缓存失效。 |
| 0x79 / 0x80 | 支付或支付账户通知 | 属于服务端推送。 |

下表偏移从 **0x24 区段中单条 672 字节持仓记录**的首字节起算。浮盈、换算率、隔夜费各有独立字段。

| 十进制偏移 | 类型 | 字段 |
| --- | --- | --- |
| 192 / 200 | float64 | 开仓价 / 当前价 |
| 208 / 216 | float64 | 止损价 / 止盈价 |
| 224 | uint64 | 持仓量，每手 100,000,000 单位 |
| 232 | float64 | Profit，持仓浮盈 |
| 240 / 248 | float64 | RateProfit，盈利币种换算率 / RateMargin，保证金换算率 |
| 272 | float64 | Swap，隔夜费 |
| 360 | float64 | 合约大小 |
| 368 / 372 | uint32 | 价格位数 / 账户货币小数位数 |

## MT4 只读会话 API

```go
func OpenSession(ctx context.Context, config Config, options SessionOptions) (*Session, error)
func (s *Session) Subscribe(ctx context.Context, symbols []string) error
func (s *Session) ConversionSymbols(symbols []string) []string
func (s *Session) Snapshot() Result
func (s *Session) Quote(symbol string) (Quote, bool)
func (s *Session) Events() <-chan StreamEvent
func (s *Session) Health() SessionHealth
func (s *Session) Err() error
func (s *Session) Close() error
```

OpenSession 完成账户同步并返回会话。Subscribe 每次传入完整的目标品种列表，ConversionSymbols 用于补充跨币种换算所需的品种。Quote 的布尔返回值表示该品种报价是否可用。Events 提供 tick、account、trade 和 disconnected 事件。

## MT4 连续流与消息边界

账户初始化成功后，同一条连接接收行情和账户事件。收、发方向各自保持连续的流状态。每条推送由 1 字节操作码及该操作码定义的载荷组成。MT4 缺少统一的载荷长度和请求序号，遇到无法确定长度的操作码，应结束会话并重新同步。推送期间重发 0x1E 全量账户查询可能与已在途的事件交错，完整账户刷新使用独立连接。

| 操作码 | 方向 | 消息布局及处理 |
| --- | --- | --- |
| 0x02 | 双向 | 单字节心跳。客户端每 20 秒发送。入站静默 20 秒时补发，连续静默 40 秒判定失活。 |
| 0x0D | 双向 | 单字节关闭通知。客户端发出后等待回显或短超时，再关闭套接字。已观察到回显后服务端仍保持 TCP 连接。 |
| 0x96 | 出站 | 操作码、uint16 数量、对应数量的 uint16 品种索引。新列表替换原订阅。 |
| 0x97 | 入站 | 操作码、uint8 数量、对应数量的 14 字节报价记录。 |
| 0x9B | 入站 | LZO 压缩的账户或交易事件。解压长度必须为 272 字节的整数倍。 |
| 0x9A / 0xAB | 入站 | 压缩的品种 / 账户组配置。解压后每条分别为 1936 / 13712 字节。 |
| 0x9C | 入站 | K 线。24 字节头内偏移 20 为 uint32 计数，之后每条 28 字节。 |
| 0x98 / 0x99 / 0x9D | 入站 | 新闻、邮件和新闻正文各有独立布局，消费完整消息后方可读取下一操作码。 |

### 0x97 报价记录

| 记录偏移 | 类型 | 含义 |
| --- | --- | --- |
| 0 | uint16 | 品种索引，取自品种目录记录偏移 0x74 的索引值，经 uint16 转换。 |
| 2 | uint32 | 服务器墙钟秒。零表示日高低价记录。 |
| 6 / 10 | float32 或 uint32 | 时间非零时为 Bid / Ask。时间为零时按 uint32 读日高 / 日低，再除以 10 的 digits 次方。 |

日高低价记录只更新当日价格区间。报价订阅生效前可能收到默认品种的在途报价，须按索引与订阅列表匹配。

### 0x9B 交易变更记录

| 记录偏移 | 类型 | 含义 |
| --- | --- | --- |
| 4 | uint32 | action，0 为新增，1 为删除或平仓，2 为修改。 |
| 24 / 32 | float64 | 账户余额 / 信用。 |
| 48 | 224 字节 | TradeRecord，含票号、品种、交易类型、平仓时间和利润。 |

仅在 action 为 1、TradeRecord 的交易类型属于 buy、sell、balance 或 credit，且平仓时间非零时，才以本条记录的余额和信用覆盖账户状态。

## MetaQuotes 终端参考

- 在 iPhone 上查看账户交易报告时，可参阅 [MetaQuotes 移动端交易报告说明](https://www.metatrader5.com/en/mobile-trading/iphone/help/trade/report)。
- 使用经纪商的 Web 终端时，可参阅 [MetaQuotes Web 终端连接说明](https://www.metatrader5.com/en/trading-platform/web-trading/how-to-connect)。
