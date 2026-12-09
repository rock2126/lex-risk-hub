# lex-risk-hub · LEX 风控工作台

项目由独立的 Java 17 / Spring Boot API 和 React / TypeScript 管理端组成。风控状态存入 MySQL 8。前端通过同源的 `/api` 调用服务，开发环境由 Vite 代理，容器环境由 Nginx 代理。

独立的 MT5 接入工程位于 [python-mt5-connect](backend/python-mt5-connect/README.md)，提供 gRPC、HTTP 和 WebSocket 服务。

## 一键部署

在本目录运行 `make deploy`。部署主机需要 GNU Make、Docker Compose v2、Python 3.9 及以上版本，以及首次构建时访问镜像和依赖仓库的网络。目标会校验内置 Demo 数据包、构建前后端、初始化 MySQL 结构，并等待 Web 首页和 API 就绪。无需在宿主机安装 Node、Java 或 MySQL。也可以使用 `npm start` 调用同一入口。

默认地址为 <http://127.0.0.1:5180>。首次启动生成管理员 `admin`、数据库密码和加密密钥，保存在仅部署用户可读的 `.env`。管理员密码字段为 `LEX_ADMIN_PASSWORD`。部署读取 `LEX_` 环境变量。已有安装更换 Compose 项目名、数据库名或数据库用户时，须先迁移原 MySQL 数据并配置相应权限，再启动新项目。

部署自有 Live 数据源时，运行 `make deploy ENV_FILE=/path/to/.env`，或将连接参数放在本机的 `.env` 中。仓库自带的 `fixtures/bundle/` 包含 Demo 报表、规则、告警、账户详情及下钻快照，安装时逐一校验四个文件的 SHA-256。Live 连接由部署环境提供。

`LEX_BIND_ADDRESS` 默认绑定回环地址。`LEX_WEB_PORT` 默认 5180。在有 HTTPS 反向代理的主机设置 `LEX_COOKIE_SECURE=true`。维护时保留 MySQL 卷、凭据文件和 Live 连接配置。

部署多实例 API 时在部署环境设置 `LEX_API_REPLICAS=2`。Nginx 通过 Docker DNS 发现实例，登录会话保存在同一个风控 MySQL 中。

使用 `python3 tools/mysql_backup.py --db-container <数据库容器名> <备份文件.sql>` 生成一致性逻辑备份。备份程序以依赖顺序写入视图。恢复时在相同名称的空库中准备原数据库用户，导入 SQL，再核对表结构、告警视图和配置。备份含用户、会话和业务数据，文件权限为 0600。

数据库结构来自 2026-12-07 正在运行的风控 MySQL，导出到 [schema.sql](backend/src/main/resources/db/schema.sql)，包含 45 张表的字段、索引、外键及 5 个视图，不含业务数据或凭据。启动使用 Spring SQL 初始化，不再执行 Flyway 版本迁移；已有表不重建，已有配置不覆盖。[data.sql](backend/src/main/resources/db/data.sql) 仅补齐内置角色、策略、MT5 快照来源和演示配置，并清理无法反序列化的旧包名登录会话。旧库的迁移历史表保留为历史记录，不再读取或更新。后续结构变更需要显式升级已有数据库，更新结构快照不会自动修改已有表。

初始化数据按来源区分，避免重复导入和覆盖本地修改：

| 来源 | 初始化内容 |
| --- | --- |
| `db/data.sql` | 3 个内置角色、2 条角色权限、2 个初始化锁、2 个模式策略、12 个通知通道、1 个 MT5 快照来源、10 条演示分仓记录，共 32 条配置 |
| `rule-schemas.json` | 启动时加载 34 类规则定义 |
| `fixtures/bundle/` | 首次导入 Demo 规则、报表、告警、品种分类、LP 账户和路由配置；后续通过导入标记和版本保留本地修改 |
| 部署环境 | 空账号表创建管理员及可选只读用户；密码哈希、登录会话、SMTP 凭据和采集运行状态不作为初始化数据导出 |

## 用户登录与权限

Live 的「实时数据源 → 新增数据源」支持选择 **MT5 Manager API**。填入 API 地址（例如 `https://api.chenwei1996.com`）后可测试连接，读取真实服务器名称和地址；访问令牌可选并加密保存。每个连接使用独立来源 ID，采集账户、持仓、挂单、品种目录和后续成交，WebSocket 事件触发合并更新，并定时补采。服务器名称变化时停止该来源采集，保留原有历史。服务器时区用于将 MT5 交易时间转换为 UTC。

账号存储在风控 MySQL 的 `console_user` 表中，密码使用带盐的 BCrypt 哈希。首次启动在空账号表中创建配置的管理员及可选只读用户，后续重启沿用库中账号。管理员从「管理 → 用户管理」创建、停用、调整角色或重置其他用户的密码。所有用户都可以点击顶部自己的用户名修改密码。

管理员可以在「角色权限」创建自定义角色，为报表、规则、告警、数据源、设置、LP 和审计赋权。内置只读角色可以浏览两个数据模式。自定义角色可见的菜单及其 API 均由相同的权限控制。API 校验会话、角色和写请求的 CSRF 令牌。修改密码、角色或启用状态会撤销该用户旧会话，活动告警推送在下一次发送前复核。Demo 与 Live 共享账号。

「公司风控只读」账号创建后，管理员在用户行的「公司数据权限」中选择当前模式的公司、数据源和规则类型。首次授权确定数据源的所属公司。列表、详情、CSV 和告警推送共同校验所属公司、启停状态及用户授权。

个人资料保存显示名、告警弹窗和提示音选项。登录页和工作台可切换中文和 English。

## Demo 和 Live

左下角的「数据模式」选择器对当前标签页生效。可用 `/?mode=live#/dashboard` 直接打开 Live。API 通过查询参数 `mode=demo` 或 `mode=live` 选择工作区，省略时进入 Demo。规则、告警队列、告警推送、处置、品种分类、筛选方案和审计均按模式隔离。原型中来源编号缺失的历史告警归入 Demo。

| 数据 | 读取来源 | 在工作台中的用途 |
| --- | --- | --- |
| Demo | 原型快照、规则、告警和报表 | 分页、筛选、明细、CSV、成交重算、规则编辑和事件回放 |
| Live · MT5 DB Snapshot | MT5 SQL 快照库（服务器名 `Backup Server`） | 当前账户、持仓、挂单、成交、余额类流水、品种、资产敞口和聚合报表 |
| Live · MT5 行情 | 风控后端连接券商 MT5 服务器 | 最新 Bid/Ask、报价中断（规则 6）和价格波动（规则 11） |
| 风控状态 | LEX 自有 MySQL | 结构初始化、规则版本、告警与证据、审计、采集游标、当前状态和规则计算所需的历史 |

顶栏显示告警推送连接状态、主题按钮和中英文语言入口。告警推送连接中断时，从最近收到的告警 ID 续传。重连成功后，顶栏显示「已连接」，当前页面自动重新读取数据并保留筛选条件。编辑与查看窗口使用当前主题的面板背景。服务器名称按原文显示，例如 `Backup Server`。规则类型、规则名称及触发条件旁的问号支持悬停、点击和键盘查看，配置说明使用当前参数。

在左下角「数据模式」切换 Demo 或 Live，手机从菜单底部切换。两种模式共有的页面保留当前位置。Live 的 MT5 敞口按资产原生单位展示，盈亏按账户币种分组。Live 日切报告从当前持仓反推日切后的逐笔成交，按账户、持仓号和品种展示当日方向及手数。MT5 使用交易服务器时区。

## Live 规则和行情

已配置的交易源在首次启动时复制当前 Demo 风控规则的阈值、作用范围、优先级和提醒设置。需要额外行情或账户字段的规则保留为停用，编辑器说明所缺字段。系统保存模板与 Live 规则的对应关系，后续重启保留本地修改及删除。Demo 中的账号清单及组掩码会原样生效。

引擎状态页展示 MT5 历史成交同步进度。同步按分区分页提交，可在重启后续传。回填写入历史事实和成交时报价，新增成交沿用原有增量游标。MT5 源库使用只读事务。

客户查询的 Markout 按买卖方向计算三个时点的中间价与成交价之差。每个时点取其前一秒内最近的有效报价，同一微秒按序号排序。MT5 支持成交时的买卖报价样本。导入完整逐笔历史可调用管理员接口 `POST /api/admin/quote-history/{source}?mode=live`，请求体为 `{"ticks":[{"symbol":"EURUSD","at":"2026-12-03T10:00:00.123456Z","sequence":1,"bid":1.05,"ask":1.0501}]}`。同一来源、品种、时刻和序号重复提交可重试，价格冲突会回滚整批。单批最多 1,000 笔。

## 接入交易数据

| 环境变量 | 用途 |
| --- | --- |
| `LEX_JDBC_URL`、`LEX_DB_USER`、`LEX_DB_PASSWORD` | 独立风控库的 JDBC 连接。结构初始化及业务写入均使用此连接 |
| `LEX_MT5_SNAPSHOT_JDBC_URL`、`LEX_MT5_SNAPSHOT_USER`、`LEX_MT5_SNAPSHOT_PASSWORD` | 读取 MT5 快照，连接应指向包含 `mt5_accounts` 的 schema，数据库账号应具有 SELECT 权限 |
| `LEX_MT5_SNAPSHOT_SSL_MODE` | 可选的 MySQL Connector/J TLS 模式覆盖；留空使用驱动默认值。只有连接已由可信 SSH 隧道加密时，才考虑设置为 `DISABLED` |
| `LEX_MT5_SERVER_ZONE` | MT5 交易服务器时区。采集器用它将原生 DATETIME 转为 UTC，并校验夏令时歧义 |
| `LEX_POLL_MS` | 快照采集间隔，默认 15000 毫秒 |
| `LEX_ADMIN_USER`、`LEX_ADMIN_PASSWORD`、`LEX_VIEWER_PASSWORD` | 独立管理员与可选只读用户。生产通过 HTTPS 使用 Secure 会话 Cookie |
| `LEX_DEMO_FILE` | 可选原型数据包路径。省略后仍可独立运行 Live |

快照 JDBC 地址、账号、密码和 TLS 模式可先通过部署环境配置，也可在 Live「实时数据源」中编辑 MT5 快照源。界面保存前会测试连接，密码加密存入风控库；保存成功后立即切换只读连接池。交易服务器时区仍通过部署环境配置。通过 SSH 转发读取快照时，API 容器需要能从自身网络访问转发端口。

MT5 快照通过独立只读连接池和一致性事务读取。`VolumeExt` 按一亿换算为手数，账户号、订单号和成交号以字符串返回。首次采集建立当前状态和每张年度成交表的 Deal 游标。报表可查询源库保留的全部成交，风控历史窗口则从接入后开始积累。净值回撤和持续保证金规则在启用后积累对应账户的采样窗口。增量读取假设源端按递增 Deal 编号发布成交。采集失败保留上次成功状态，告警和游标在风控库的同一事务提交。页面分别显示读取时间与最近的成交或持仓更新时间。

MT5 SQL 快照支持身份关联、休眠历史与规则 79。规则 79 按券商日、成交方向及精度比较历史订单 PriceOrder 与成交 Price，以其他账户的滑点中位数为基准，按账户统计偏离。原始终端请求价未保存在此字段。

### MT5 实时行情

风控后端的 [NativeQuotes](backend/src/main/java/com/mt5/lex/risk/source/NativeQuotes.java) 使用随 API 镜像打包的 MT5 客户端连接券商。在 `.env` 或 `make deploy ENV_FILE=…` 指定的文件中配置以下变量，字段示例见 [.env.example](.env.example)。

| 环境变量 | 用途 |
| --- | --- |
| `LEX_MT5_QUOTE_HOST`、`LEX_MT5_QUOTE_PORT` | 券商连接地址和端口。主机留空时跳过行情采集 |
| `LEX_MT5_QUOTE_SERVER`、`LEX_MT5_QUOTE_LOGIN`、`LEX_MT5_QUOTE_PASSWORD` | 服务器全名、登录号和只读密码。连接后校验服务器名称和账号 |
| `LEX_MT5_QUOTE_SOURCE_ID` | 行情来源编号，默认 `105`。切换券商服务器时使用新的未占用编号，使历史告警保留原来源 |
| `LEX_MT5_QUOTE_SYMBOLS` | 填写券商品种名，用逗号分隔。也可显式填写 `@snapshot`，从已配置的快照库 `mt5_symbols` 表读取候选品种 |

两种订阅方式都只采集券商目录中存在且点值为有限正数的品种。至少一个品种订阅成功并收到报价后，可在 Live 的「实时数据源」打开 `MT5 Quotes · <服务器全名>` 查看最新报价。规则 6 在连接有效且处于该品种报价时段时计算报价中断秒数。规则 11 计算同一连接内指定时间窗口的最高 Bid 与最低 Bid 之差。

## 开发与验证

```sh
make build
```

运行 `make` 或 `make help` 查看命令。`make build-backend` 只编译后端，`make build-frontend` 只编译前端，`make test` 执行后端测试，`make verify` 执行完整验证。宿主机编译需要 Java 17、Maven 和 Node.js 24 及以上版本；可通过 `MAVEN`、`NPM` 和 `PYTHON` 覆盖工具命令。根目录的 npm 构建、启动、测试与验证脚本均调用对应 Make 目标。

后端入口是 `com.mt5.lex.risk.RiskApplication`。应用默认监听 4180。前端开发使用 `npm run dev`，可通过 `LEX_API_ORIGIN` 指定 API。旧 Node 服务和静态原型已从项目移除。Demo 导入和回归使用保存的输入数据、接口响应及 CSV。

仓库的 GitHub Actions 工作流在推送及拉取请求时构建前后端，运行规则样例和临时 MySQL 上的 MT5 采集回归。

安装包可用 `python3 tests/deploy_smoke.py` 验证从空库安装和重复部署。`python3 tools/verify.py --portable` 运行随包的鉴权、规则、通知与浏览器回归，GitHub Actions 在推送和拉取请求时执行这套检查。完整原型对照需要开发仓库本机保留的原型接口与 CSV。

本机完整回归使用 `npm ci` 安装 Playwright 后执行 `npm run verify`。如使用系统 Chrome，通过 `CHROME_EXECUTABLE` 指定可执行文件；也可以先执行 `npx playwright install chromium`。回归脚本创建独立的临时 MySQL 卷和随机端口，在结束时清理该测试项目。

- `backend/src/main/java/com/mt5/lex/risk/source` 包含 MT5 快照的读取、时间和数量换算、采集与检查点提交。
- `backend/src/main/java/com/mt5/lex/risk/engine` 按交易事件、持仓、账户表现和跨账户分析组织规则。每条告警保留规则版本和触发证据。
- `backend/src/main/resources/db/schema.sql` 是从现有风控库导出的完整结构，`db/data.sql` 保存必要初始化配置。
- `frontend/src/pages` 包含监控中心、报表、规则编辑、告警处置、数据源和审计。写请求使用会话及 CSRF 令牌，修改规则或告警时校验版本。

`mvn test` 检查 34 类规则的原型样例。`python3 tests/mt5_snapshot_smoke.py` 使用临时 Docker MySQL 验证 SELECT 账号、首次基线、增量告警、故障恢复、重启去重和模式隔离，运行前需先构建后端 JAR。`python3 tests/http_smoke.py http://127.0.0.1:5180` 验证导入、报表、CSV、权限、规则修改、事件重放与告警处置。HTTP 验收会写入一条测试事件和告警，应在一次性演示库中执行，并从运行环境提供管理员及可选只读用户密码。

## 接口验收

成功的 API 请求统一返回 HTTP 200，包括登录和退出。身份认证、权限、参数校验和版本冲突仍使用各自的错误状态。Spring 控制器测试从方法映射生成接口清单，同时计入由安全过滤器处理的登录和退出。

在开发工作区运行下面的命令，可以核对一次性 MySQL 的管理操作和本机已配置 MT5 快照的真实只读报表。测试通过网关发起请求，回执仅记录方法、路由模板和状态码。

```sh
mvn -q -f backend/pom.xml test
python3 tools/verify.py --api-observations /tmp/lex-isolated-api.json
(set -a; . ./.env; set +a; python3 tests/api_coverage.py --isolated /tmp/lex-isolated-api.json --out data/verification/api-status.json)
```

## 管理和分仓配置

平台管理提供公司管理和邮件服务。管理员可从顶部「平台管理」右侧打开「全局设置」。SMTP 凭据通过 `LEX_SECRET_KEY`（Base64 编码的 32 字节密钥）加密。首次本机启动会生成该密钥。迁移已有风控库时请通过密钥管理系统同步原密钥。修改 SMTP 主机、端口、用户或 TLS 模式时，须重新输入密码或显式清除。连接测试只尝试建立经过 TLS 验证的 SMTP 会话。

「A/B 路由记录 → 分仓管理」按优先级和规则编号匹配。规则可以限定服务器、账号、组、品种和品种类别。模式匹配支持 `*`、`?` 和组名中的字面反斜杠。每次修改均保存修订、操作者与生效时间。已配置交易源的 Live 工作区首次导入 Demo 分仓规则，此后独立修订。匹配测试展示给定输入的 A-Book 比例。既有日切、LP 和成交记录沿用各自的历史快照。


## Live 对账与规则复制

部署完成后运行 `python3 tests/live_readback.py`。验收会从部署环境读取连接参数，分别对照源库与已登录的 Live API，输出账户、持仓和成交数量、最近成交时间、上次成功采集时间。同时核对 MT5 挂单。输出只包含汇总信息。浏览器实测入口为 `node tests/live_ui.mjs http://127.0.0.1:5180`，管理员凭据从进程环境传入。

在「实时数据源」可按平台编码登记事件来源，随后使用该页面显示的 API 地址提交数据。「产品目录」按来源切换，MT5 快照支持读取合约主档，其他事件来源显示已观察的品种及随事件提供的合约字段。「交易账户」支持按来源、平台、账号、姓名或组查询，操作列可查看该来源下的账户及最近告警。修改名称或启停需要管理员权限。部署配置的数据库连接由部署环境维护。

「风控规则」支持按名称、来源、类型筛选，单条和批量复制只可选择同一数据模式内的平台相同的来源。预览后确认，系统在一个事务中创建停用的副本。提交时重验原规则版本，相同请求重试只创建一次。


告警的在线保留期限按 Demo 和 Live 分别设置。期限从风控库接收告警时计算，过期后从日常队列、报表、推送和待投递任务中排除。调整期限可以恢复历史查询，原始审计记录会保留。为支持原型验收，导入的固定 Demo 告警长期可见。

真实成交回放验收运行 `python3 tools/verify.py --portable --replay-live data/verification/live-risk-replay.json`。它从本机已部署的 Live 读取真实开仓成交，只在这次新建的隔离库设置测试阈值，并核对生成的告警、事件证据和重放结果。

Live 规则 80 比较主行情与 Vantage 参考源（来源 105）的同名、同报价币种合约。主行情批次到达时，系统比较两侧最新中间价，偏离基点为（主中间价 − 参考中间价）÷ 参考中间价 × 10,000。阈值、报价有效期和最大时间差可在规则卡片编辑。告警证据包含两侧买卖价、时间和 Tick 编号。

在 Compose 环境中将 `LEX_MT5_REFERENCE_ENV_FILE` 指向本机受保护的环境文件，设置 `LEX_MT5_REFERENCE_HOST`、`PORT`、`LOGIN`、`PASSWORD`、`SERVER`、`SYMBOLS`（各键均使用 `LEX_MT5_REFERENCE_` 前缀）。主源和参考源使用不同来源编号。参考源的 `SYMBOLS=@snapshot` 会订阅终端可用的 SQL 目录合约。
