# python-mt5-connect

本工程独立部署，供调用 MT5 Manager API 的客户端使用。风控工作台的 Compose 部署由 Java 后端直接采集券商行情，来源编号和订阅品种见[工作台 MT5 实时行情配置](../../README.md#mt5-实时行情)。

gRPC + HTTP/WebSocket 微服务集群，封装 MetaTrader 5 Manager API，提供：

- **用户管理** - 创建/更新用户、密码管理
- **资金操作** - 充值、提现、信用操作
- **交易功能** - 开仓、平仓、修改订单
- **查询服务** - 用户、账户、持仓、订单、行情
- **品种管理** - 创建/更新/删除交易品种

项目目录为 `backend/python-mt5-connect`，Python 包名为 `python-mt5-connect`，镜像名为 `python-mt5-connect`（CI 使用 `metatrader-api/python-mt5-connect`）。

此次更名保留现有部署兼容性：K8s release、Service、Envoy Gateway、Teleport 入口和节点调度标签仍沿用 `mt-manager-api`，部署环境显式配置的 `OTEL_SERVICE_NAME` 也保持不变；远端 GitHub 仓库地址未修改。`MT5Manager` SDK、gRPC 服务名 `mt5.MT5Manager` 和 API 路径不变。HTTP `/health` 的 `service` 字段、OpenAPI 标题和未配置时的 OpenTelemetry 服务名改为 `python-mt5-connect`。

**特性：**

- 双协议接入：gRPC (9001) + HTTP REST / WebSocket (8080，FastAPI + OpenAPI 3 / Swagger)
- WebSocket 实时推送：订单 / 成交 / 持仓 / 行情 / Margin Call / 用户变更
- 连接池 + Redis 缓存
- Prometheus 监控 + OpenTelemetry 链路追踪
- 多种认证模式 (JWT / ApiKey+HMAC / 内部令牌)，gRPC 与 HTTP 共用
- 飞书告警通知

## 运行架构

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              K8s Pod (Wine 容器)                             │
│  ┌─────────────────────────────────────────────────────────────────────────┐ │
│  │                        tobix/pywine:3.13                                │ │
│  │  ┌──────────────────────────────────────────────────────────────────┐  │ │
│  │  │                    Wine (Windows 模拟层)                          │  │ │
│  │  │  ┌────────────────────────────────────────────────────────────┐  │  │ │
│  │  │  │                  Python 3.13 (Windows)                      │  │  │ │
│  │  │  │  ┌──────────────────────────────────────────────────────┐  │  │  │ │
│  │  │  │  │              server/server.py                         │  │  │  │ │
│  │  │  │  │  ┌────────────────────────────────────────────────┐  │  │  │  │ │
│  │  │  │  │  │          MT5Manager (Windows DLL)               │  │  │  │  │ │
│  │  │  │  │  │     (只能在 Windows 环境运行)                    │  │  │  │  │ │
│  │  │  │  │  └────────────────────────────────────────────────┘  │  │  │  │ │
│  │  │  │  └──────────────────────────────────────────────────────┘  │  │  │ │
│  │  │  └────────────────────────────────────────────────────────────┘  │  │ │
│  │  └──────────────────────────────────────────────────────────────────┘  │ │
│  └─────────────────────────────────────────────────────────────────────────┘ │
│                                                                               │
│  容器端口(集群内): 9001 (gRPC) + 8080 (HTTP/WS) + 9090 (Prometheus)          │
└─────────────────────────────────────────────────────────────────────────────┘
```

### 统一入口：Envoy Gateway

服务按 `MT5_SERVICE_MODE` 拆成 12 个微服务部署，**对外不直接暴露 Pod 端口**，统一经 Envoy Gateway（K8s Gateway API，Gateway `mt-manager-api`，namespace `envoy-gateway`）入口路由：

```text
                        客户端 (Go 服务 / HTTP / WS)
                                   │
                    ┌──────────────▼──────────────┐
                    │  Envoy Gateway (Gateway API) │
                    │   Gateway: mt-manager-api    │
                    └──────┬───────────────┬──────┘
                 GRPCRoute │               │ HTTPRoute
              (按 gRPC method 精确匹配)  (按 /api/v1/* 路径前缀)
                           │               │
                    ┌──────▼───────────────▼──────┐
                    │  12 个微服务 (trade / query / │
                    │  admin / quotes-kline / ...) │
                    └──────────────────────────────┘
```

- **GRPCRoute**：每个服务在 `.github/services/<service>.yaml` 里声明自己处理的 gRPC method 列表，网关按 method 精确路由；客户端只连网关、不感知后端拆分
- **HTTPRoute**：同一文件里声明 `/api/v1/...` 路径前缀，REST 和 WebSocket 请求按路径路由到对应服务
- 路由模板由 Helm Chart `.github/python-mt5-connect` 生成，详见 [服务架构设计](docs/SERVICE_ARCHITECTURE.md)

### 为什么用 Wine？

**MT5Manager API 是 Windows-only 的 DLL**，无法在 Linux 原生运行。解决方案：

| 方案 | 说明 |
|------|------|
| ✅ **Wine 容器** | 在 Linux 上模拟 Windows 环境运行 Python + MT5Manager DLL |
| ❌ Windows Server | 需要 Windows 节点，成本高 |
| ❌ 原生 Linux | MT5Manager DLL 不支持 |

## 服务模式

通过环境变量 `MT5_SERVICE_MODE` 配置：

| 模式 | 说明 | 包含方法 |
|------|------|----------|
| `all` | 全部服务 (默认) | Trade + Balance + Query + Admin + BatchTrade + Notification + Quotes + Monitoring + Config + Reports |
| `trade` | 交易服务 | SendOrder, ModifyOrder, ModifyPosition, CancelOrder, ClosePosition, DealerGetRequest, DealerLockRequest, DealerAnswerRequest |
| `balance` | 资金服务 | Deposit, Withdraw, CreditDeposit, CreditWithdraw |
| `query` | 查询服务 | GetUser, GetUsersByGroup, GetAccount, GetAccounts, GetPositions, GetOpenOrders, GetHistoryOrders, GetDeals, GetSymbol... |
| `admin` | 管理服务 | AddUser, UpdateUser, UpsertSymbol, DeleteSymbol, GetSpreadConfig, UpdateSpread |
| `batch_trade` | 批量交易与跟单 | BatchSendOrders, BatchCancelOrders, BatchClosePositions, CopyTrade, CopyClose |
| `notification` | 通知推送 | SubscribeOrderNotifications, SubscribeDealNotifications, SubscribePositionNotifications, SubscribeMarginCallNotifications, SubscribeUserNotifications, StreamEvents |
| `quotes` | 行情服务 | GetChartBars, GetHistoryBars, GetTicks, GetLatestQuote, GetLatestQuotes, GetTickStat, SubscribeQuotes |
| `monitoring` | 监控服务 | GetOnlineUsers, GetSystemMetrics, GetConnectionPoolStats, GetSubscriberStats, HealthCheck, GetServerTime, GetServerInfo |
| `config` | 配置服务 | GetServerConfig, UpdateServerConfig, GetHolidays, AddHoliday, DeleteHoliday, GetRoutes, UpdateRoute, GetFeeders |
| `reports` | 报表服务 | GetAccountSummary, GetCurrencySummary, GetDailyReport, GenerateReport, GetJournalLogs, GetMarketSummary |

完整服务入口 `server/server.py` 共用一组服务实例。通过 `MT5_METHODS_SUBSET` 指定逗号分隔的方法名，同时限制 HTTP、WebSocket 和 gRPC。比如仅启用 `balance` 模式并设置 `MT5_METHODS_SUBSET=Deposit` 时，HTTP 只提供入金业务接口、文档和健康检查。使用子集且需要 HTTP 风控快照时，须在 `query` 或 `all` 模式中包含 `GetSourceSnapshot`。独立只读入口见 [RISK_READER.md](RISK_READER.md)。

### 交易结果与资金请求

- [dealer.py](server/dealer.py) 在 SDK 回调中立即复制 `ResultRetcode`、`ResultOrder`、`ResultDeal`、`ResultPrice` 和 `ResultVolumeExt`。等待发生在发送方。一个请求独占一个回调对象。
- 挂单的 `10008` 表示已放置。市价交易出现该码时需继续核对成交。`10009` 表示请求已完成，`10010` 表示部分执行。遇到超时、部分执行或通信中断，先查询订单、成交和持仓，不得整笔重发。批量请求还需逐项检查 `results[].success` 和 `error`。
- [资金服务](server/services/balance_service.py) 把 `comment` 的首段（首个普通空格之前的字符串）作为业务键，最长 31 个 UTF-16 单元。独立操作使用不同业务键。相同账户、操作类别、方向及业务键出现不同金额时拒绝执行。空备注不提供查重保护。
- 同一进程内，HTTP 和 gRPC 共享账户互斥及短期回执。历史查询覆盖最近 600 秒并预留 60 秒时钟偏差。跨副本并发、进程重启或超出时间窗口仍需上游持久化唯一业务键和对账。资金成功但启用交易权限失败时，应单独核对权限，避免重复入金。

### 本地质量检查

在本目录准备好安装了测试依赖的 `.venv` 后执行 `make check`。它检查依赖锁文件、手写服务代码的指定 Ruff 规则和单元测试。单测使用模拟 SDK，不会写入 MT5。真实测试脚本可能修改账户、权限、订单和资金，仅在获授权的专用 Demo 环境使用。

参考 [MetaQuotes MT5Manager 5.0.6231](https://pypi.org/project/mt5manager/5.0.6231/) 和 [交易服务器返回码](https://www.mql5.com/en/docs/constants/errorswarnings/enum_trade_return_codes)。Manager API 的详细契约见 MetaQuotes SDK 帮助中的 `IMTManagerAPI::DealerSend`、`IMTDealerSink::OnDealerAnswer`、`IMTDealerSink::OnDealerResult`、`IMTManagerAPI::DealerBalance`。

服务器身份查询：gRPC `GetServerInfo` / HTTP `GET /api/v1/monitoring/server-info`。复用同一个 Manager 连接的 `NetworkServer()` 和 `NetworkAddress()`，返回 `server_name` 与 `server_address`，不依赖 AdminAPI。空白值在 HTTP 返回 `null`、在 Protobuf 中不设置字段；每次查询重新读取，调用失败或超时返回错误，不用配置名称或地址代替 SDK 结果。名称和连接地址不是全局唯一、永久不变的服务器 ID。

## HTTP / WebSocket 服务

在 gRPC 之上同时提供标准 HTTP REST API（FastAPI，自动生成 OpenAPI 3 文档）和 WebSocket 实时推送。容器内监听端口 `8080`（`HTTP_ENABLED=true` 默认开启），**对外经 Envoy Gateway 的 HTTPRoute 按路径前缀路由**（见上文"统一入口"）。

**文档入口：**

| 地址 | 说明 |
|------|------|
| `http://host:8080/docs` | Swagger UI |
| `http://host:8080/redoc` | ReDoc |
| `http://host:8080/openapi.json` | OpenAPI 3 JSON |
| `http://host:8080/health` | 健康检查 |

**REST 路由（前缀 `/api/v1/`）：**

| 前缀 | 说明 | 对应 gRPC 服务 |
| ---- | ---- | -------------- |
| `/api/v1/trade` | 下单、改挂单、改持仓 SL/TP、撤挂单、平仓、Dealer 队列 | Trade |
| `/api/v1/balance` | 入金、出金、信用操作 | Balance |
| `/api/v1/batch-trade` | 批量下单/撤单/平仓、跟单开平仓 | BatchTrade |
| `/api/v1/query` | 用户、账户、持仓、挂单、历史订单、成交、品种、组、Dealer 请求 | Query |
| `/api/v1/admin` | 用户管理、品种配置、点差配置 | Admin |
| `/api/v1/quotes` | 行情、K 线（Bars）、Tick、TickStat | Quotes |
| `/api/v1/monitoring` | 在线用户、系统指标、连接池统计、健康检查 | Monitoring |
| `/api/v1/config` | 服务器配置、假期、路由、Feeders | Config |
| `/api/v1/reports` | 账户汇总、日报、Journal、市场汇总 | Reports |

**WebSocket 推送端点（前缀 `/api/v1/ws/`）：**

| 端点 | 推送内容 |
| ---- | -------- |
| `/api/v1/ws/events` | 全量事件流 |
| `/api/v1/ws/orders` | 订单变更 |
| `/api/v1/ws/deals` | 成交（deal）推送 |
| `/api/v1/ws/positions` | 持仓变更 |
| `/api/v1/ws/margin-calls` | Margin Call / 爆仓预警 |
| `/api/v1/ws/quotes` | 实时行情（tick） |
| `/api/v1/ws/users` | 用户变更通知 |

认证与 gRPC 共用同一套配置（`AUTH_ENABLED` 开启后支持 ApiKey+HMAC / JWT Bearer / 内部服务令牌）。详见 [WebSocket 和 MQ 集成](docs/WEBSOCKET_MQ_GUIDE.md)。

## 连接池

```yaml
USE_CONNECTION_POOL: "true"
MT5_POOL_MIN_CONNECTIONS: "10"   # 最小连接数
MT5_POOL_MAX_CONNECTIONS: "20"  # 最大连接数
```

```
┌─────────────────────────────────────────────────┐
│              MT5ConnectionPool                  │
│  ┌─────┐ ┌─────┐ ┌─────┐ ┌─────┐ ┌─────┐      │
│  │Conn1│ │Conn2│ │Conn3│ │Conn4│ │Conn5│ ...  │
│  └──┬──┘ └──┬──┘ └──┬──┘ └──┬──┘ └──┬──┘      │
│     │       │       │       │       │          │
│     └───────┴───────┼───────┴───────┘          │
│                     ↓                           │
│           MT5 Access Server                     │
│        <MT5_ACCESS_SERVER>:443                  │
└─────────────────────────────────────────────────┘
```

## 启动流程

```
1. K8s 拉取镜像 metatrader-api/python-mt5-connect:$tag
                    ↓
2. 启动容器: wine python server/server.py
                    ↓
3. 初始化顺序:
   ├── OpenTelemetry (链路追踪)
   ├── Lark Notifier (飞书告警)
   ├── Redis Cache (查询缓存)
   ├── Connection Pool (MT5 连接池)
   ├── 分离服务 (Trade/Query/Admin)
   ├── gRPC Server (端口 9001)
   ├── HTTP/WS Server (FastAPI, 端口 8080)
   └── Prometheus Metrics (端口 9090)
                    ↓
4. 健康检查:
   ├── startupProbe: TCP 9001 (启动完成)
   ├── livenessProbe: TCP 9001 (存活检测)
   └── readinessProbe: TCP 9001 (就绪检测)
                    ↓
5. 服务就绪，接受 gRPC 请求
```

## CI/CD 流程

MT5 凭据从 `metatrader-api` 命名空间注入。开发环境按顺序读取 `mt5-manager-defaults-dev`（ConfigMap）和 `mt5-manager-credentials-dev`（Secret），生产环境使用相同名称的 `-prod` 后缀。同名字段以 Secret 为准，缺少 Secret 或其中某个字段时使用 ConfigMap 中的默认值。两者均可省略；没有有效账号和密码时无法连接 MT5。

所需字段见 [凭据模板](mt5-credentials.env.example)。ConfigMap 适合存账号等非敏感默认值；生产密码应放在 Secret 中。可将模板复制到仓库外，填入轮换后的凭据，再执行 `kubectl -n metatrader-api create secret generic mt5-manager-credentials-prod --from-env-file=/private/path/mt5.env`。更新凭据后重新启动对应 Deployment，使新的环境变量生效。

推送到 `develop`/`main` 分支时自动触发：

```
push → GitHub Actions → Build Docker → Deploy to K8s
```

| 文件 | 作用 |
|------|------|
| `.github/workflows/build-deploy.yml` | CI/CD 主流程 |
| `.github/develop.yaml` | Dev 环境配置 |
| `.github/main.yaml` | Prod 环境配置 |
| `.github/services/*.yaml` | 各微服务配置（路由声明 + 环境变量） |
| `.github/python-mt5-connect/` | Helm Chart (K8s 部署模板) |

## 项目结构

```
.
├── Dockerfile                    # Docker 构建文件 (pywine)
├── Makefile                      # 构建命令
├── README.md
├── requirements.txt              # Python 依赖
├── pyproject.toml                # Python 项目配置
├── proto/                        # gRPC 接口定义
│   ├── mt5_service.proto         # 主服务定义
│   ├── admin.proto               # 管理服务
│   ├── balance.proto             # 资金服务
│   ├── trade.proto               # 交易服务
│   ├── batch_trade.proto         # 批量交易与跟单服务
│   ├── query.proto               # 查询服务
│   ├── notification.proto        # 通知服务
│   ├── quotes.proto              # 行情服务
│   ├── monitoring.proto          # 监控服务
│   ├── config.proto              # 配置服务
│   ├── reports.proto             # 报表服务
│   └── common.proto              # 公共消息定义
├── server/
│   ├── server.py                 # 主入口
│   ├── connection_pool.py        # MT5 连接池
│   ├── mt5_worker.py             # MT5 调用子进程隔离（每连接一个 worker 进程）
│   ├── mt5_timeout.py            # API 调用超时封装
│   ├── cache.py                  # Redis 缓存
│   ├── auth.py                   # 认证拦截器
│   ├── telemetry.py              # OpenTelemetry
│   ├── lark_notify.py            # 飞书告警
│   ├── pumping.py                # Pumping 模式
│   ├── http_server.py            # HTTP/WS 服务入口 (FastAPI)
│   ├── http_routers/             # HTTP REST 路由 + WS 端点
│   │   ├── trade.py / balance.py / batch_trade.py / query.py / admin.py
│   │   ├── quotes.py / monitoring.py / config.py / reports.py
│   │   └── ws.py                 # WebSocket 推送端点
│   ├── http_utils.py             # HTTP 工具函数
│   ├── mt5_constants.py          # MT5 协议常量与枚举值
│   ├── mt5_utils.py              # 工具函数
│   ├── logging_utils.py          # 日志工具
│   ├── mq_manager.py             # 消息队列管理
│   ├── pb2/                      # 生成的 protobuf/gRPC 代码
│   ├── bases/                    # 基础类
│   └── services/                 # 分离服务
│       ├── base_service.py       # 基础服务类
│       ├── trade_service.py      # 交易服务
│       ├── balance_service.py    # 资金服务
│       ├── batch_trade_service.py # 批量交易与跟单服务
│       ├── query_service.py      # 查询服务
│       ├── admin_service.py      # 管理服务
│       ├── notification_service.py # 通知服务
│       ├── quotes_service.py     # 行情服务
│       ├── monitoring_service.py # 监控服务
│       ├── config_service.py     # 配置服务
│       └── reports_service.py    # 报表服务
├── tests/                        # 测试目录
│   ├── unit/                     # 单元测试
│   ├── integration/              # 集成测试
│   ├── e2e/                      # E2E 测试
│   ├── fuzz/                     # 模糊测试
│   └── stress/                   # 压力测试
└── .github/
    ├── workflows/
    │   └── build-deploy.yml      # CI/CD 流程
    ├── develop.yaml              # Dev 环境配置
    ├── main.yaml                 # Prod 环境配置
    ├── services/                 # 各微服务配置（trade/balance/cache/...）
    └── python-mt5-connect/       # Helm Chart
        ├── Chart.yaml
        ├── values.yaml
        └── templates/
```

## 快速开始

### macOS 通过 Wine 启动完整服务

在 `backend/python-mt5-connect` 目录运行 `make run-wine`。脚本直接执行当前仓库的 `server/server.py`，以 `MT5_SERVICE_MODE=all` 同时启动 gRPC、HTTP 和 WebSocket。该入口包含交易、资金和管理接口，请使用目标测试环境的账号并保护内部令牌。只需风控采集时参见 [RISK_READER.md](RISK_READER.md)。

默认使用 MetaTrader 5 Manager.app 内置的 Wine。可通过 `MT5_WINE_BIN` 指定其他 Wine 可执行文件。运行目录 `MT5_RUNTIME_DIR` 默认为 `~/.config/lex-risk/st/connect`，保存独立的 Wine 前缀、SDK 缓存和本地凭据。

首次使用时，将 Windows x64 Python 3.13 的完整安装目录放到运行目录的 `py/` 下，确认存在 `py/python.exe`。在干净的 Python 环境中用 macOS 上的 uv 安装 Windows 依赖。

```bash
export MT5_RUNTIME_DIR="${MT5_RUNTIME_DIR:-$HOME/.config/lex-risk/st/connect}"
uv pip install --python-platform x86_64-pc-windows-msvc --python-version 3.13 \
  --only-binary :all: --target "$MT5_RUNTIME_DIR/py/Lib/site-packages" -r requirements.txt
```

在运行目录创建权限为 `600` 的 `connect.env`，逐行填写 `KEY=value`，值按原文读取，无需引号。必填项为 `MT5_ACCESS_SERVER`、`MANAGER_LOGIN`、`MANAGER_PASSWORD` 和 `AUTH_INTERNAL_TOKEN`。客户端使用 `X-Internal-Token` 请求头。脚本限定本机回环地址，默认 HTTP/WS 端口为 `18183`，gRPC 端口为 `19001`，可在配置中修改端口。

```bash
make run-wine
# 另开终端检查进程，服务名应为 python-mt5-connect
curl -fsS http://127.0.0.1:18183/health
```

Wine 启动脚本默认启用 `MT5_POOL_SYNC_SYMBOLS=1`，查询连接首次登录时同步品种目录。快照优先使用 SDK 同步的目录，目录为空时回退到远程查询。

若本机已通过后台任务启动此服务，先停止该任务再使用前台命令，避免端口和 Manager 连接重复占用。

### 本地开发（Windows 或 Wine 环境）

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 生成 gRPC 代码
make api

# 3. 配置环境变量
export MT5_ACCESS_SERVER=<mt5-server-address>
export MANAGER_LOGIN=<manager-login>
export MANAGER_PASSWORD=<manager-password>
export MT5_SERVICE_MODE=all

# 4. 启动服务
python server/server.py

# 5. 运行测试 (使用 run_tests.sh 脚本)
cd tests

# 单元测试
./run_tests.sh unit

# 集成测试 (需要 Redis)
./run_tests.sh integration

# E2E 测试（需要 gRPC 服务运行）
./run_tests.sh e2e

# 压力测试
./run_tests.sh stress

# 全部测试 (除了 stress)
./run_tests.sh all

# 覆盖率报告
./run_tests.sh coverage

# 6. 使用 grpcui 调试（可选）
make grpcui  # 访问 http://127.0.0.1:8080
# 自定义端口
GRPCUI_PORT=9090 make grpcui
```

### Docker 本地运行

```bash
# 1. 构建镜像（仅限 x86_64 Linux，Apple Silicon Mac 不支持）
docker build -t metatrader-api/python-mt5-connect:latest .

# 2. 运行容器
docker run --rm -p 9001:9001 -p 9090:9090 \
  -e MT5_ACCESS_SERVER=<mt5-server-address> \
  -e MANAGER_LOGIN=<manager-login> \
  -e MANAGER_PASSWORD=<manager-password> \
  -e MT5_SERVICE_MODE=all \
  -e REDIS_CACHE_ENABLED=false \
  metatrader-api/python-mt5-connect:latest

# 3. 测试 gRPC 连接
# 使用 grpcurl 或 grpcui
```

## 环境变量

### 必需配置

| 变量 | 说明 | 示例 |
|------|------|------|
| `MT5_ACCESS_SERVER` | MT5 服务器地址 | `<mt5-server-address>` |
| `MANAGER_LOGIN` | Manager 登录账号 | `<manager-login>` |
| `MANAGER_PASSWORD` | Manager 密码 | `<manager-password>` |

### 服务配置

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `GRPC_HOST` | gRPC 监听地址 | `0.0.0.0` |
| `GRPC_PORT` | gRPC 端口 | `9001` |
| `GRPC_MAX_WORKERS` | 线程池大小 | `20` |
| `MT5_SERVICE_MODE` | 服务模式 | `all` |
| `HTTP_ENABLED` | 启用 HTTP/WS 服务 | `true` |
| `HTTP_HOST` | HTTP/WS 监听地址 | `0.0.0.0` |
| `HTTP_PORT` | HTTP/WS 监听端口 | `8080` |

### 连接池配置

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `USE_CONNECTION_POOL` | 启用连接池 | `true` |
| `MT5_POOL_MIN_CONNECTIONS` | 最小连接数 | `10` |
| `MT5_POOL_MAX_CONNECTIONS` | 最大连接数 | `20` |
| `MT5_POOL_ACQUIRE_TIMEOUT` | 获取超时(秒) | `30` |
| `MT5_POOL_MAX_AGE` | 连接最大存活时间(秒) | `3600` |

### 高并发交易调度与流式 Dealer 配置

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `MT5_JOURNAL_URL` | Redis 持久化执行账本连接串（开启后启用多键 Lua `EVALSHA` 幂等预占与跨重启对账） | - |
| `MT5_JOURNAL_NAMESPACE` | 执行账本命名空间（标识 MT5 环境与服务器） | - |
| `MT5_TRADE_LANES` | 启用异步交易调度器（需同时配置 `MT5_JOURNAL_URL`） | `0` |
| `MT5_DEALER_STREAMING` | 启用全双工流式异步 Dealer 引擎（消除攒批等待与队头阻塞） | `1` |
| `MT5_DEALER_INPROCESS` | 流式 Dealer 进程内多连接模式（仅非阻塞 `DealerSend`，零 Pipe/pickle 开销；`0` 为独立子进程模式） | `1` |
| `MT5_DEALER_CONNECTIONS` | 进程内流式 Dealer 并发连接数（MT5 服务端会向每条 `ManagerAPI` 连接广播全量 `DealerSend` 回执，`12` 连接配合 EWMA 动态加权分片与自动重建在并发度与 `O(N×M)` 下行广播放大间取得最优平衡） | `12` |
| `MT5_DEALER_EWMA_ALPHA` | 进程内流式 Dealer 分片响应延迟 EWMA 滑动权重（`0.05..0.9`） | `0.3` |
| `MT5_DEALER_RECYCLE_RATIO` | 单分片 EWMA 延迟相对中位数超过该倍数且空闲时触发后台重建（`0` 关闭，>25% 分片同时慢时不触发） | `2.5` |
| `MT5_DEALER_RECYCLE_MIN_MS` | 退化分片后台重建的绝对延迟下限(毫秒)，防止低 RTT 内网误重建 | `2500` |
| `MT5_DEALER_RECYCLE_COOLDOWN_S` | 单分片两次后台重建的最小冷却间隔(秒) | `30` |
| `MT5_DEALER_CONNECTIONS_PER_WORKER` | 子进程模式下每个 Dealer 工作进程的并发连接数 | `4` |
| `MT5_TRADE_RPC_WORKERS` | 交易专用轻量隔离工作进程数（`pump_mode=0`，用于批量撤单、平仓成交结算查询与缓存未命中批量补查，与快照池隔离；收敛为 4 以避免多余 `ManagerAPI` 广播接收） | `4` |
| `MT5_ORDER_CANCEL_BATCH_ENABLED` | 对已在本地 Pumping 校验归属的撤单启用 `OrderCancelBatch` 并行微批通道 | `1` |
| `MT5_ORDER_CANCEL_WORKERS` | 批量撤单单波并行分片数（每片上限 125 单） | `4` |
| `MT5_ORDER_CANCEL_COALESCE_MS` | 批量撤单突发合并窗口(毫秒) | `4` |
| `MT5_CLOSE_DEAL_WAIT_MS` | 平仓后 `OnDealAdd` 实时竞速与小批合并窗口(毫秒)，未命中则并发走专用池 `request_close_deals` 并持续与 `OnDealAdd` 竞速 | `10` |
| `MT5_CLOSE_DEAL_WORKERS` | 平仓成交结算回退查询并发线程数 | `4` |
| `MT5_CLOSE_DEAL_BATCH_SIZE` | 平仓成交结算单批查询上限（票数） | `64` |
| `MT5_JOURNAL_RESOLVE_WORKERS` | 执行账本异步确认并发线程数（单线程合并成单次 Lua `EVALSHA` 批落盘） | `1` |
| `MT5_DEALER_COALESCE_MS` | 批处理 Dealer 合并窗口(毫秒) | `0` |
| `MT5_DEALER_BURST_IDLE_MS` | 批处理 Dealer 突发空闲窗口(毫秒) | `2` |
| `MT5_DEALER_BATCH_SIZE` | 批处理 Dealer 最大批大小 | `128` |
| `MT5_NATIVE_EDGE` | `run-wine.sh` 下启用原生 macOS ARM64 `uvloop`+`httptools` HTTP 边缘网关，消除 Wine Socket/FastAPI 开销 | `1` |
| `MT5_EDGE_COALESCE_MS` | 原生边缘网关突发合并窗口(毫秒) | `2` |
| `MT5_TRADE_BRIDGE_PORT` | Wine 内部本机环回二进制交易桥接端口（由 `run-wine.sh` 自动分配） | `0` |

### Redis 缓存配置

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `REDIS_CACHE_ENABLED` | 启用缓存 | `false` |
| `REDIS_HOST` | Redis 地址 | `localhost` |
| `REDIS_PORT` | Redis 端口 | `6379` |
| `REDIS_DB` | 数据库索引 | `0` |
| `REDIS_KEY_PREFIX` | Key 前缀 | `mt5:` |

### 监控配置

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `PROMETHEUS_METRICS_ENABLED` | 启用指标 | `true` |
| `PROMETHEUS_METRICS_PORT` | 指标端口 | `9090` |
| `OTEL_ENABLED` | 启用 OpenTelemetry | `false` |
| `OTEL_SERVICE_NAME` | 服务名 | `python-mt5-connect` |

### 认证配置

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `AUTH_ENABLED` | 启用认证 | `false` |
| `AUTH_MODE` | 认证模式 | `all` |
| `AUTH_SECRET_KEY` | JWT 密钥 | - |
| `AUTH_INTERNAL_TOKEN` | 内部服务令牌 | - |

### 告警配置

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `LARK_ENABLED` | 启用飞书告警 | `false` |
| `LARK_WEBHOOK_URL` | Webhook URL | - |
| `LARK_ENV` | 环境标识 | `dev` |

## 生产部署

### 远程 Linux 服务器部署

```bash
# 1. 登录服务器并克隆代码
ssh -i /path/to/key.pem ubuntu@server-ip
git clone <repo-url> python-mt5-connect
cd python-mt5-connect

# 2. 构建镜像
docker build -t metatrader-api/python-mt5-connect:$(git rev-parse --short HEAD) .
docker tag metatrader-api/python-mt5-connect:$(git rev-parse --short HEAD) metatrader-api/python-mt5-connect:latest

# 3. 推送到 registry（根据实际配置）
# docker tag metatrader-api/python-mt5-connect:xxx your-registry/python-mt5-connect:xxx
# docker push your-registry/python-mt5-connect:xxx

# 4. 手动部署到 K8s
kubectl set image deployment/mt-manager-api \
  mt-manager-api=metatrader-api/python-mt5-connect:xxx \
  -n metatrader-api

# 查看部署状态
kubectl -n metatrader-api get pods
kubectl -n metatrader-api logs -f deployment/mt-manager-api
```

### GitHub Actions 自动部署

推送到 `develop` 或 `main` 分支时自动触发：

```bash
git push origin develop
# 访问仓库的 GitHub Actions 页面查看构建状态
```

构建完成后自动部署到 K8s，镜像标签为 `metatrader-api/python-mt5-connect:<commit-sha>`

## API 文档

详见 [API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md)

## 相关文档

- [MT5 Manager API Python 文档](docs/MT5-Manager-API-Python.md)
- [服务架构设计](docs/MT5_SERVICE_ARCHITECTURE.md)
- [Windows 部署指南](docs/WINDOWS_DEPLOYMENT.md)
- [服务重构方案](docs/MT5%20Manager%20服务重构方案.md)
- [WebSocket 和 MQ 集成](docs/WEBSOCKET_MQ_GUIDE.md)
- [部署架构](docs/DEPLOYMENT_ARCH.md)
