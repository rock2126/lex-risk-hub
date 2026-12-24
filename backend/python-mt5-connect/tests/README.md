# python-mt5-connect 测试文档

## 访问方式（dev 环境）

通过 Teleport 隧道访问 Envoy Gateway，**单端口同时覆盖 gRPC + HTTP + WebSocket**：

```bash
tsh proxy app dev-mt-manager-api --port 9001 &
# 之后所有示例统一用 127.0.0.1:9001
```

- gRPC: `grpcurl -plaintext 127.0.0.1:9001 ...`
- HTTP: `http://127.0.0.1:9001/api/v1/*`
- WebSocket: `ws://127.0.0.1:9001/api/v1/ws/*`

> 旧文档中的 AWS ELB 域名（`mt5-manager-d5e5476a1f919184.elb...`）已注销，勿再使用。
> 集群内部调用：gRPC 走 `mt-manager-api-<service>.metatrader-api.svc.cluster.local:9001`，
> HTTP/WS 走同名 Service 的 `8080` 端口。

---

## ⚠️ 测试前置：找一个有效交易账户

**写操作（出入金/下单/改用户）必须用 dev MT5 服务器上真实存在的账户**，
否则服务端返回的是业务错误（`用户不存在` / `Invalid data`），接口"有响应"不等于"操作成功"。

### 1. 列出真实账户

```bash
# demo 测试组下的全部账户（dev 上有 140+ 个）
grpcurl -plaintext -d '{"group": "demo\\TEST\\COPY\\DEV\\USD"}' \
  127.0.0.1:9001 mt5.MT5Manager/GetUsersByGroup
```

### 2. 验证账户存在且可交易

```bash
grpcurl -plaintext -d '{"login": 90994021}' 127.0.0.1:9001 mt5.MT5Manager/GetUser
# 期望: "ret_msg": "获取成功"，group=demo\TEST\COPY\DEV\USD，rights=355
# rights 检查: bit0(启用)=1、bit2(禁止交易)=0；组的 Symbols 交易权限需为 Full access
```

### 3. 标准测试账户

| 用途 | 账户 | 说明 |
|------|------|------|
| 读写测试默认账户 | **90994021（Joker APT）** | `demo\TEST\COPY\DEV\USD` 组，可出入金、可交易 |
| 管理员参照账户 | 9527 | `managers\administrators` 组 |
| API 建号实测账户 | 98000001 | 见下方"新建测试账户完整流程"，master 密码 `Mt5@Jk98000001` |

两个全量测试脚本均支持环境变量覆盖：`TEST_LOGIN=90994021 ORDER_SYMBOL=BTCUSD`。

### 4. 交易注意事项

- **周末外汇休市**，下单测试用 7×24 的加密品种（默认 `BTCUSD`，0.01 手需约 $7 保证金）
- 下单前先入金：`Deposit {"login": 90994021, "amount": 1000}`
- **position id ≠ order id**（各自递增）：平仓前必须用 `GetPositions` 查真实持仓号
- 测试完平掉持仓，不要留残仓

### 5. 新建测试账户完整流程（2026-07-12 实测）

从零建一个可用的 MT5 测试账户并入金，全程 4 步（隧道已起、tsh 未过期的前提下）：

```bash
# ① 找空闲 login：GetUser 返回 ret_code=13 "用户不存在" 即可用
grpcurl -plaintext -d '{"login": 98000001}' 127.0.0.1:9001 mt5.MT5Manager/GetUser

# ② 建号（login/master_password/investor_password 必填，不支持自动分配 login）
grpcurl -plaintext -d '{"login": 98000001, "group": "demo\\TEST\\COPY\\DEV\\USD", "name": "Joker Test 98000001", "leverage": 100, "master_password": "Mt5@Jk98000001", "investor_password": "Inv@Jk98000001"}' \
  127.0.0.1:9001 mt5.MT5Manager/AddUser
# → "创建成功"，rights=355（启用+可交易）

# ③ 入金
grpcurl -plaintext -d '{"login": 98000001, "amount": 1000, "comment": "initial deposit"}' \
  127.0.0.1:9001 mt5.MT5Manager/Deposit
# → "deposit success"

# ④ 验证到账
grpcurl -plaintext -d '{"login": 98000001, "force_refresh": true}' 127.0.0.1:9001 mt5.MT5Manager/GetAccount
# → balance=1000, equity=1000, margin_free=1000
```

实测结果：账号 `98000001`（组 `demo\TEST\COPY\DEV\USD`，杠杆 1:100），
master 密码 `Mt5@Jk98000001`，investor 密码 `Inv@Jk98000001`，余额 1000 USD。
MT5 客户端登录 dev 测试服时服务器填 `18.142.170.35:443`（即 dev 部署的
`MT5_ACCESS_SERVER`，见 `.github/develop.yaml`；从公网实测仅 443 端口可达，
1950 及 `18.142.38.75` 均不通，别用后者）。

已知行为/注意点：

- `AddUser` 会把 `name` 同时写进 first_name 和 last_name，返回的全名会重复
  （如 `Joker Test 98000001 Joker Test 98000001`）；介意的话建号后用 `UpdateUser` 修正
- tsh 会话过期时端口 9001 仍可能监听，表现为 grpcurl `context deadline exceeded`——
  先 `tsh status` 看 `Valid until`，过期就 `tsh login`（需真实终端）后重启隧道
- 周末外汇休市 + dev 行情源（oneZero）禁用：客户端图表可能无实时 tick，
  但出入金、下单撮合（BTCUSD 等加密品种）均正常

---

## 全接口测试脚本（推荐）

```bash
tsh proxy app dev-mt-manager-api --port 9001 &
python3 tests/test_all_grpc.py    # gRPC 全接口（grpcurl 驱动）
python3 tests/test_all_http.py    # HTTP + WebSocket 全接口（需 pip install websocket-client）
```

**判定标准**：

- ✅ **PASS**：业务真实成功（`ret_code=0` / success 消息）。写操作全部真实执行：
  出入金到账、真实下单成交、真实平仓、真实创建用户/品种
- 🔎 **PROBE**：故意传无效参数的探活用例，要求返回**结构化业务错误**，单独计数
- ❌ **FAIL**：超时 / 连接错误 / 业务应成功而未成功

### 最近一次实测（2026-07-12，dev）

| 套件 | 业务成功 | 探活 | 失败 |
|------|---------|------|------|
| `test_all_grpc.py`（71 项） | 56 | 15 | **0** |
| `test_all_http.py`（70 项，含 7 个 WS 端点） | 63 | 7 | **0** |

已真实验证的核心链路：入金 → 市价买 0.01 BTCUSD → 查持仓 → 平仓（带真实成交价与盈亏）→ 零残仓；
AddUser（须显式 login + master/investor 密码，服务不支持自动分配）；品种创建/删除。

### 深度业务验证 `tests/deep_verify.py`

冒烟脚本覆盖不到的链路用真实操作验证（自我清理，不留挂单/持仓/测试品种）——
最近实测 **16 ✅ / 1 STUB / 0 ❌**：

| 链路 | 验证内容 |
|------|---------|
| 挂单生命周期 | buy_limit 挂单 → ModifyOrder 改价/SL/TP → GetOrder 读回核对 → CancelOrder |
| 批量交易 | BatchSendOrders 2 笔真实成交 → 真实持仓号 BatchClosePositions |
| 跟单 | master 开仓 → CopyTrade → follower 真实持仓核对 → 双边平仓 |
| 点差 | 临时品种 UpdateSpread 真实生效（曾因调用不存在的 SymbolSet 恒败，已修）|
| WS 数据流 | /ws/quotes 收到真实 tick；/ws/events 挂着时下单，实时收到 order.add/deal.add/position.add |
| gRPC 流 | SubscribeQuotes 收到含 bid/ask 的报价帧 |

> `AddHoliday`/`GetHolidays`/`DeleteHoliday`、`UpdateRoute`、`UpdateServerConfig`
> 这些是 AdminAPI 能力：需要 ADMIN_LOGIN 配置；与 admin 部署共用 Admin 账号时并发调用会互踢会话。
> UpdateServerConfig 仅允许白名单字段（AccountURL/OwnerXxx/LiveUpdateMode 等），只读字段显式拒绝。
> Dealer 请求队列（DealerGetRequest/DealerLockRequest/DealerAnswerRequest）需账户组开启 dealer 确认模式才有真实请求可测，
> 目前仅验证到结构化业务错误。

---

## grpcurl 快速上手

```bash
# 列出所有服务 / 方法 / 消息定义
grpcurl -plaintext 127.0.0.1:9001 list
grpcurl -plaintext 127.0.0.1:9001 list mt5.MT5Manager
grpcurl -plaintext 127.0.0.1:9001 describe mt5.GetDealsRequest

# 查询类
grpcurl -plaintext -d '{"login": 90994021}' 127.0.0.1:9001 mt5.MT5Manager/GetUser
grpcurl -plaintext -d '{"login": 90994021, "force_refresh": false}' 127.0.0.1:9001 mt5.MT5Manager/GetAccount
grpcurl -plaintext -d '{"login": 90994021}' 127.0.0.1:9001 mt5.MT5Manager/GetPositions
grpcurl -plaintext -d '{"login": 90994021, "from_time": 0, "to_time": 9999999999}' 127.0.0.1:9001 mt5.MT5Manager/GetDeals

# 资金类（真实到账，金额用 0.01）
grpcurl -plaintext -d '{"login": 90994021, "amount": 0.01, "comment": "test"}' 127.0.0.1:9001 mt5.MT5Manager/Deposit
grpcurl -plaintext -d '{"login": 90994021, "amount": 0.01, "comment": "test"}' 127.0.0.1:9001 mt5.MT5Manager/Withdraw

# 交易类（周末用 BTCUSD）
grpcurl -plaintext -d '{"login": 90994021, "symbol": "BTCUSD", "volume_lots": 0.01, "order_type": "BUY", "price_order": 0}' \
  127.0.0.1:9001 mt5.MT5Manager/SendOrder
# → "send order success" + order_ticket；随后 GetPositions 查真实持仓号再平仓：
grpcurl -plaintext -d '{"login": 90994021, "position_ticket": <持仓号>, "volume_lots": 0.01}' \
  127.0.0.1:9001 mt5.MT5Manager/ClosePosition
# → "平仓成功" + close_price + profit

# 行情类（数据来自 quotes-kline 实例，pumping mode=symbols，88 个监控品种）
grpcurl -plaintext -d '{"symbol": "BTCUSD"}' 127.0.0.1:9001 mt5.MT5Manager/GetLatestQuote
grpcurl -plaintext -d '{"symbol": "BTCUSD", "timeframe": "M1", "limit": 10}' 127.0.0.1:9001 mt5.MT5Manager/GetChartBars
# GetTicks: tick 列表在 result.data；带时间范围时注意 MT5 服务器时区比 UTC 快约 3h

# 管理类（AdminAPI 权限）
grpcurl -plaintext -d '{"login": 98000001, "group": "demo\\TEST\\COPY\\DEV\\USD", "name": "Test", "leverage": 100, "master_password": "Test@12345678", "investor_password": "Invest@12345678"}' \
  127.0.0.1:9001 mt5.MT5Manager/AddUser   # login 必填，不支持自动分配

# 流式（Ctrl+C 断开）
grpcurl -plaintext -d '{"symbols": ["BTCUSD"]}' 127.0.0.1:9001 mt5.MT5Manager/SubscribeQuotes
```

HTTP 与 WebSocket 对应关系：gRPC 方法在 `/api/v1/{query,trade,balance,batch-trade,admin,quotes,monitoring,reports,config}/*`
均有 REST 等价端点（见 `http://127.0.0.1:9001/docs` Swagger）；实时推送走
`/api/v1/ws/{events,orders,deals,positions,margin-calls,quotes,users}`，
连接后每 15s 收到心跳，客户端可发 `{"action":"ping"}`。

```bash
curl http://127.0.0.1:9001/api/v1/monitoring/health
wscat -c "ws://127.0.0.1:9001/api/v1/ws/quotes?symbols=BTCUSD"
```

---

## 🧪 pytest 测试套件

使用 **uv** 管理环境（Python 3.13）：

```bash
cd tests
uv venv .venv --python 3.13 && source .venv/bin/activate
uv pip install -r requirements-test.txt
cd .. && python generate_grpc.py   # 首次或 proto 更新后生成 pb2
```

| 命令 | 说明 |
|------|------|
| `pytest unit/ -v` | 单元测试（Mock 依赖，355+ 用例）|
| `pytest unit/ --cov=../server --cov-report=html` | 带覆盖率 |
| `RUN_INTEGRATION=true RUN_GRPC_TESTS=1 pytest integration/ -v` | 集成测试（Redis all-in-one：真实 Redis 优先，探测不到自动起进程内 fakeredis，无需 Docker）|
| `MT5_HOST=127.0.0.1 MT5_PORT=9001 pytest e2e/ -v` | E2E（需先起 tsh 隧道；端点不可达时自动整体 skip）|
| `pytest fuzz/ -v --hypothesis-show-statistics` | 模糊测试 |
| `RUN_STRESS=1 MT5_HOST=127.0.0.1 MT5_PORT=9001 pytest stress/test_load_grpc.py -v -s` | 压力测试（只读，隧道口径，见下） |
| `RUN_STRESS=1 RUN_WRITE_STRESS=1 MT5_HOST=... pytest stress/test_write_apis.py -v -s` | **写操作压测**：真实出入金/真实成交/挂单/批量/跟单 CopyTrade+CopyClose/临时品种/流式订阅，全部自清理；双闸门显式开启，只打 dev |

集成测试的 Redis 兜底见 `integration/conftest.py`：探测不到真实 Redis 时自动在
进程内起 fakeredis `TcpFakeServer` 并改写 `REDIS_HOST/REDIS_PORT`，因此
`requires_redis` 用例默认执行（`REDIS_AVAILABLE=false` 可禁用）；CI 里有
redis:7 service 容器时自动用真实实例。

### 压测的两种口径

- **隧道口径**（上面的 pytest / 本机 locust 打 127.0.0.1:9001）：经 Teleport 单条 TCP，
  基线 RTT 175~240ms，~20 RPS 就到客户端天花板——**只能验证功能与稳定性（成功率/降级），
  延迟与吞吐数字失真**，P95/RPS 阈值断言在此口径下会误报。
- **集群内口径（测真实容量用这个）**：GitHub Actions 手动触发 `stress-test` workflow
  （Actions → stress-test → Run workflow，可选 suite=grpc/http/grpc+http/all、users、
  spawn_rate、run_time）。它在 `metatrader-api` namespace 起一个 locust Job
  直连 Envoy Gateway（`mt-manager-api.envoy-gateway.svc:9001`），结果打在 workflow 日志里，
  Job 自动清理。模板：`.github/stress/stress-job.yaml`。
  ⚠️ 只压 dev；压 live 前必须先评估 MT5 服务器承载。

目录：`unit/`（Mock 单测）、`integration/`（Redis/MQ）、`e2e/`（远程 MT5 全流程）、
`fuzz/`、`stress/`（含 locustfile）。

### 环境变量

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `MT5_HOST` / `MT5_PORT` | `127.0.0.1` / `9001` | 先起 tsh 隧道 |
| `TEST_LOGIN` | `90994021` | 写操作测试账户（必须真实存在）|
| `ORDER_SYMBOL` | `BTCUSD` | 下单品种（周末可交易）|
| `LOGIN` | 同 `TEST_LOGIN` | 读接口账户 |
| `REDIS_HOST` / `REDIS_PORT` | `localhost` / `6379` | 集成测试 |
| `RUN_INTEGRATION` | `false` | 开集成测试 |

### CI/CD

GitHub Actions（[`.github/workflows/test.yml`](../.github/workflows/test.yml)）：push/PR 触发
单元测试（junit+coverage）与集成测试；E2E 在端点不可达时整体 skip（GitHub 托管
runner 在 VPC 外）。手动 Run workflow 可选 `all/unit/integration/e2e/stress`。

---

## 故障排查

**连接失败**：确认隧道在跑（`tsh proxy app dev-mt-manager-api --port 9001`），
`nc -zv 127.0.0.1 9001`；tsh 会话过期先 `tsh login`。

**写操作报"用户不存在"/"Invalid data"**：账户不在这台 MT5 上，回到顶部
"测试前置"重新找有效账户。

**下单报错速查**：

| 错误码 | 说明 | 处理 |
|--------|------|------|
| 10017 Trade disabled | 组的 Symbols 交易权限是 Default | MT5 Administrator → Groups → 组 → Symbols → Trade 改 `Full access` |
| 10018 Market closed | 品种休市（周末外汇）| 用 BTCUSD 等加密品种 |
| 10019 Not enough money | 保证金不足 | 先 Deposit 入金 |
| MT5 Error 4 Invalid data | 参数/账户无效 | 核对账户存在、字段名与 proto 一致 |

**行情接口无数据**：K 线/Tick/最新报价由 quotes-kline 实例提供（pumping
mode=symbols），服务重启后需要时间积累；日线从 M1 聚合。

**Redis / proto 问题**：`docker run -d -p 6379:6379 redis:7-alpine`；
proto 更新后在仓库根目录跑 `python generate_grpc.py`。

**查日志（推荐：AI 通过 MCP 直查 VictoriaLogs）**：

```bash
# dev 环境；live 用 tsh proxy app live-victoria-logs-mcp --port 8428
tsh proxy app dev-victoria-logs-mcp --port 8428 &
```

`.vscode/mcp.json`（工作区已配置，新环境照抄即可）：

```json
{
  "servers": {
    "victorialogs": { "type": "http", "url": "http://127.0.0.1:8428/mcp" }
  }
}
```

之后直接让编辑器里的 AI 助手查，例如："查 mt5-monitoring 最近 1 小时的 ERROR"、
"查 login=90994021 的 UpdateUser 调用日志"。日志 Label 使用部署环境配置的服务名（未配置时为 `python-mt5-connect`），
各微服务实例为 `mt5-<service>`（如 `mt5-cache`、`mt5-monitoring`）。

Grafana 备用入口：<https://grafana.dev.decodebackoffice.com/explore>（VictoriaLogs 数据源）。

---

## 相关文档

- Proto 定义: `../proto/mt5_manager.proto`
- 服务部署配置: [`.github/services/*.yaml`](../.github/services/)（各微服务 pumping 模式与连接池）
- WebSocket 使用指南: [`../docs/WEBSOCKET_MQ_GUIDE.md`](../docs/WEBSOCKET_MQ_GUIDE.md)
- 架构说明: [`../docs/SERVICE_ARCHITECTURE.md`](../docs/SERVICE_ARCHITECTURE.md)

---

**更新时间**: 2026-07-12（判定标准：业务成功才算 PASS；新增有效账户前置说明；新增建号+入金完整实测流程）
