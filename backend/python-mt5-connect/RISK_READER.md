# 风控采集专用进程

已有 MT5 SQL 快照或事件接入的部署可以跳过本服务。风控工作台的 Compose 不会自动启动 Python 服务。

这条入口只注册三个采集接口和一个进程探活地址，不启动 gRPC、Swagger、后台管理、交易或资金操作接口。完整 Manager 服务仍使用 `server/server.py`。如只供风控使用，请为本进程单独开通只读 Manager 账号，并限制允许访问的账户组。

## 启动

在支持 MT5Manager SDK 的 Windows x64 Python 3.13 环境中，从当前目录执行下列命令。采集进程使用锁定版本的依赖，不需要额外的消息队列客户端。

```sh
python -m pip install -r requirements.txt
python server/risk_reader.py
```

也可在能运行对应 Windows SDK 和 Wine 基础镜像的主机上构建专用目标。默认 Docker 目标仍然启动全功能服务，构建风控入口时请保留 `--target risk-reader`。

```sh
docker build --target risk-reader -t lex-risk-reader .
```

通过主机或容器运行时注入以下变量。不要把凭据放入镜像、命令行或 URL。

| 变量 | 取值或要求 |
| --- | --- |
| `AUTH_ENABLED`、`AUTH_MODE` | 分别设为 `true`、`internal`。鉴权关闭、模式不符或令牌为空时进程拒绝启动。 |
| `AUTH_INTERNAL_TOKEN` | 使用独立生成的高强度可打印 ASCII 密钥。工作台 Manager 连接填写同一个值，HTTP 和 WebSocket 都通过 `X-Internal-Token` 发送。留空 `MT5_WS_AUTH_TOKEN` 或令其完全相同。 |
| `MT5_ACCESS_SERVER`、`MT5_PORT` | 券商服务器主机，端口默认 443。主机包含端口时采用主机中的值。 |
| `MANAGER_LOGIN`、`MANAGER_PASSWORD` | 只读账号及密码。配置连接池最小、最大连接数时，另为事件连接预留会话。 |
| `HTTP_HOST`、`HTTP_PORT` | 默认监听 `127.0.0.1` 的 8080 端口。容器内跨服务访问需要绑定容器网卡，通过专用网络和支持 HTTPS、WSS 的网关限制来源。 |

## 验收

1. `GET /health` 只能证明 HTTP 进程有响应。应确认未携带令牌访问下列查询返回 401，携带错误令牌的事件连接无法订阅。
2. 在工作台 Live 的「实时数据源」中新增 MT5 Manager API，测试并核对服务器名、地址、时区，再保存。身份查询走 `GET /api/v1/monitoring/server-info`。
3. `GET /api/v1/query/source-snapshot` 提供账户、持仓、订单、品种、账户组和增量成交。确认每次成功响应的 `ret_code` 为零，对照同一截止时刻的源端计数、币种和金额。单个集合最多 20,000 行，Java 接收上限为 16 MiB。超过上限会整批失败，禁止将失败当作清空持仓的指令。
4. `/api/v1/ws/events` 使用请求头鉴权，查询参数不会提供凭据。事件只触发重新采集，定时轮询负责补偿。核对事件连接状态、上次成功时间、游标和实际数据更新，不能只看连接灯。
5. 如使用现有全功能 Manager 服务，先更新其 WebSocket 请求头鉴权，再更新 Java。完整服务仍兼容旧查询参数，升级后应清理旧 URL 和访问日志中的敏感信息并轮换令牌。工作台修改服务地址或身份时需要重新提供令牌或明确清除。

本仓库的离线验证使用模拟 SDK 和本地 HTTP、WebSocket 服务，不验证真实经纪商授权、SDK 连接上限、证书、时区或线上数据规模。上线前请在目标网络用只读权限完成上述验收。

## 开发回归

在仓库根目录编译前后端并安装 Playwright 后，使用安装了上述依赖的 Python 3.13 执行下列命令。它会创建独立 MySQL 容器，启动本地 Java、浏览器和 Python 服务，验证授权、只读快照、事件触发及增量成交落库。无需提供券商凭据。

```sh
python tests/mt5_snapshot_smoke.py --reader --ui
```

更新采集依赖时，在开发仓库的 `backend/python-mt5-connect` 中更新并校验 `uv.lock`。保留 `requirements.txt` 的文件头，使用以下命令生成其余内容。

```sh
uv export --frozen --no-emit-project --extra websocket --no-dev --no-hashes --no-annotate --no-header
```
