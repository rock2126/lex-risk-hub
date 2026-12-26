# LEX 风控工作台

LEX 面向 MT5 交易平台的风控、交易和运营团队。值班人员可以按服务器查看资金与持仓敞口，追查触发规则的账户或品种，并核对 A/B Book 分仓后的盈亏归因。

[核心功能](#核心功能) · [界面导览](#界面导览) · [一键部署](#一键部署) · [数据源接入](#接入交易数据) · [开发与验证](#开发与验证) · [许可证](#许可证)

## 核心功能

| 工作场景 | 可执行的操作 |
| --- | --- |
| 盘中风险监控 | 查看权益、保证金、浮动盈亏和成交额，按服务器或账户组筛选，定位净敞口集中的品种与货币。 |
| 风控规则与告警处置 | 配置规则阈值与适用范围，接收告警，查看触发证据并记录处置结果。 |
| 对冲与流动性监控 | 按核心品种核对 A-Book 应对冲量与流动性提供商（LP）持仓，查看净持仓（NOP）差额及账户明细。 |
| A/B Book 路由与归因 | 试算账户或品种命中的分仓比例，查看规则修订历史、STP 记录和带仓转事件，按日期导出对账明细。 |
| 账户与交易调查 | 查询账户、持仓和成交记录，通过账户、品种和时间范围缩小异常交易的调查范围。 |
| 权限与审计 | 按角色配置操作权限，按公司和数据源限制可见范围，通过审计记录追踪配置变更。 |

## 界面导览

以下截图均采自 **Demo 工作区**。部署后可打开 [Demo 风险总览](http://127.0.0.1:5180/?mode=demo#/hub-risk)，使用内置数据体验相同流程。

### 风险总览：从资金变化定位敞口

先查看权益、保证金和当日盈亏，再按服务器或账户组筛选，检查品种和货币敞口是否集中。

### 告警中心：从触发记录查看证据

按状态或规则筛选告警，打开一条记录查看触发原因及关联证据，用于判断是否需要处置。

![Demo 告警中心，展示告警筛选条件及触发记录列表](docs/screenshots/alerts.png)

### A/B 归因管理：从每日汇总核对明细

打开「对账」，选择交易日期，查看 A-Book 区间盈亏、LP 盈亏和残差。每日汇总和归因明细可分别导出 CSV，便于复核。

![Demo A/B 归因管理中的日期选择、每日对账汇总和 CSV 导出入口](docs/screenshots/ab-reconciliation.png)

## 技术架构

React / TypeScript 管理端通过同源 `/api` 调用 Java 17 / Spring Boot 服务，风控状态存储在 MySQL 8。开发环境由 Vite 转发请求，部署环境由 Nginx 转发。可选的 [Manager 只读采集入口](backend/python-mt5-connect/RISK_READER.md) 提供身份查询、快照和 WebSocket 事件。

## 一键部署

在本目录运行 `make deploy`。部署主机需要 GNU Make、Docker Compose v2、Python 3.9 及以上版本，以及首次构建时访问镜像和依赖仓库的网络。目标会校验内置 Demo 数据包、构建前后端、初始化 MySQL 结构，并等待 Web 首页和 API 就绪。无需在宿主机安装 Node、Java 或 MySQL。也可以使用 `npm start` 调用同一入口。

默认地址为 <http://127.0.0.1:5180>。首次启动为管理员 `admin` 生成密码，同时生成数据库密码和加密密钥，保存在仅部署用户可读的 `.env`。管理员密码字段为 `LEX_ADMIN_PASSWORD`。复制 `.env.example` 后运行 `make deploy` 也会补齐必需的空凭据。已有部署请保留原 `.env` 和 `LEX_SECRET_KEY`，更换 Compose 项目名、数据库名或用户之前先迁移原库及权限。

部署自有 Live 数据源时，运行 `make deploy ENV_FILE=/path/to/.env`，或将连接参数放在本机的 `.env` 中。仓库自带的 `fixtures/bundle/` 包含 Demo 报表、规则、告警、账户详情及下钻快照，安装时逐一校验四个文件的 SHA-256。Live 连接由部署环境提供。

`LEX_BIND_ADDRESS` 默认绑定回环地址，`LEX_WEB_PORT` 默认 5180。本地 HTTP 启动会设 `LEX_COOKIE_SECURE=false`。生产请通过受信任的 HTTPS 反向代理提供服务，显式设置 `LEX_COOKIE_SECURE=true`，限制直接访问应用端口，检查代理对告警 SSE 的透传和超时。升级前备份原库、配置和密钥，先在隔离环境恢复并核对。历史登录会话缺少新权限字段时会失效，重新登录即可。

部署多实例 API 时在部署环境设置 `LEX_API_REPLICAS=2`。Nginx 通过 Docker DNS 发现实例，登录会话保存在同一个风控 MySQL 中。

使用 `python3 tools/mysql_backup.py --db-container <数据库容器名> <备份文件.sql>` 生成一致性逻辑备份。备份程序以依赖顺序写入视图。恢复时在相同名称的空库中准备原数据库用户，导入 SQL，再核对表结构、告警视图和配置。备份含用户、会话和业务数据，文件权限为 0600。

[schema.sql](backend/src/main/resources/db/schema.sql) 定义 60 张表及 5 个视图。Spring SQL 启动时创建缺失的表、更新视图，并执行 [data.sql](backend/src/main/resources/db/data.sql)。`CREATE TABLE IF NOT EXISTS` 不会自动补齐旧表中缺失的字段或索引。已有部署升级前需要比对结构，保留已有 Flyway 历史。

初始化数据按来源区分，避免重复导入和覆盖本地修改：

| 来源 | 初始化内容 |
| --- | --- |
| `db/data.sql` | 管理员与公司风控只读角色、首次安装的 4 个可编辑角色模板、锁、策略、通知通道、快照来源和演示分仓记录 |
| `rule-schemas.json` | 启动时加载 34 类规则定义 |
| `fixtures/bundle/` | 首次导入 Demo 规则、报表、告警、品种分类、LP 账户和路由配置；后续通过导入标记和版本保留本地修改 |
| 部署环境 | 空账号表创建管理员及可选只读用户；密码哈希、登录会话、SMTP 凭据和采集运行状态不作为初始化数据导出 |

## 用户登录与权限

管理员可以在 Live 的「实时数据源 → 新增数据源」登记事件来源或 MT5 Manager API。先测试服务器身份，再核对时区、保存连接。服务端加密存储令牌，HTTP 和 WebSocket 使用同一个请求头。修改服务地址或身份要重新提供或显式清除令牌。接入外部服务前请阅读[只读采集配置](backend/python-mt5-connect/RISK_READER.md)。

账号存储在风控 MySQL 的 `console_user` 表中，密码使用带盐的 BCrypt 哈希。首次启动在空账号表中创建配置的管理员及可选只读用户，后续重启沿用库中账号。管理员从「管理 → 用户管理」创建、停用、调整角色或重置其他用户的密码。所有用户都可以点击顶部自己的用户名修改密码。

管理员可以在「角色权限」配置报表、规则、告警、数据源、设置、LP 和审计等权限。委派管理员只能管理自己拥有的权限和菜单。共用报表权限的接口会进一步检查菜单及必要的查询范围。修改密码、角色或启用状态会撤销该用户旧会话。写请求需要 CSRF 令牌，活动告警推送在发送前复核权限。Demo 和 Live 共享账号。

首次安装时，若配置 `LEX_VIEWER_PASSWORD`，账号 `viewer` 使用访客模板 `GUEST`。已有旧版 `VIEWER` 账号保留兼容读取能力。删除或编辑预设角色后，重启实例不会将模板重新加回。

管理员在「设置」下管理公司，并在用户行的「公司数据权限」中按工作区分配公司、数据源和规则类型。「公司风控只读」仅可读取授权规则和告警。公司必须启用 RG 产品与对应平台，来源必须启用。首次授权确定来源归属。MT5 配额为 0 时禁止新增归属，已有归属保留。原始采集快照仅管理员可读。

个人资料保存显示名、告警弹窗和提示音选项。登录页和工作台可切换中文和 English。

## Demo 和 Live

浏览器默认进入 Live。通过 `/?mode=demo#/dashboard` 打开 Demo，`/?mode=live#/dashboard` 打开 Live。模式选择仅影响当前标签页。直接调用 API 请显式传 `mode=demo` 或 `mode=live`，省略时兼容旧客户端并进入 Demo。规则、告警、品种分类、筛选方案和审计按模式隔离。

| 数据 | 读取来源 | 在工作台中的用途 |
| --- | --- | --- |
| Demo | 原型快照、规则、告警和报表 | 分页、筛选、明细、CSV、成交重算、规则编辑和事件回放 |
| Live · MT5 DB Snapshot | MT5 SQL 快照库 | 账户、持仓、挂单、成交、余额流水、品种、资产敞口和聚合报表 |
| Live · Manager API | 服务器身份、状态快照和增量成交 | 按来源展示账户、品种及触发规则，事件触发更新，轮询补采 |
| Live · 事件 API | 管理员提交的标准化事件 | 采集事件、维护库存及计算规则 |
| Live · MT5 行情 | 风控后端连接券商 MT5 服务器 | 最新 Bid/Ask、报价中断（规则 6）和价格波动（规则 11） |
| 风控状态 | LEX 自有 MySQL | 结构初始化、规则版本、告警与证据、审计、采集游标、当前状态和规则计算所需的历史 |

顶栏的连接状态表示告警 SSE 连接。券商采集健康度需另看来源、上次成功采集和最新交易时间。掉线后从最近收到的告警 ID 续传。临时网络故障会触发有限的读取重试，写操作不自动重发。处置告警时若其他人已提交，当前修改会被拒绝并保留备注供复制。

在左下角「数据模式」切换 Demo 或 Live，手机从菜单底部切换。两种模式共有的页面保留当前位置。Live 的 MT5 敞口按资产原生单位展示，盈亏按账户币种分组。Live 日切报告从当前持仓反推日切后的逐笔成交，按账户、持仓号和品种展示当日方向及手数。MT5 使用交易服务器时区。

## Live 规则和行情

首次启用已配置的 SQL 快照源时，系统按模板复制 Demo 规则，保留来源对应关系。后续重启保留本地修改和删除。首次接入请核对账号清单、组掩码、阈值、提醒和分仓规则。同一规则不能原地更换类型或数据源，需要复制或新建。

| 来源 | 计算条件 |
| --- | --- |
| SQL 快照 | 规则 6、11 需要实时 Tick，80 需要两路行情。其余规则仍需具备所需字段、历史和样本。 |
| Manager | 缺少 Tick、完整日内估值、身份匹配、开户历史或请求价，禁止启用 6、11、12、66、69、74、79、80。 |
| 原生行情 | 主源计算 6、11。主源和参考源独立配置且都启用才可启用 80。已归档或停用来源不可计算。 |
| 事件来源 | 根据上报字段和历史窗口计算。规则 80 只归属原生主行情源。 |

品种风险限额是监控页面的提示。使用率达到 90% 时预警，达到 100% 时标记超限。该配置本身不触发告警投递或交易拦截。Live 未配置限额时显示未设置。涉及美元折算的汇总只要缺少必要汇率就会显示不可用，仍保留可计算的手数和数量。Live 日度已实现盈亏按平仓口径展示。

引擎状态页展示 MT5 历史成交同步进度。同步按分区分页提交，可在重启后续传。回填写入历史事实和成交时报价，新增成交沿用原有增量游标。MT5 源库使用只读事务。

快照源 103 在已启用历史导入（有 Live 规则模板或启用了规则 74）且基线完成后，按分区循环核对低编号晚到成交。多个实例共享数据库限频，每 9 秒最多启动一次核对，按最久未尝试的分区轮换，失败不推进该分区游标，每次只查一个分区、最多 1,000 行，以当轮已提交的 Deal 游标为上界。按动作、开平标志与成交量分别核对主事件和反向开仓腿（:in），零量无事件时不拉详情。只在缺失时读取该页明细。崩溃只消耗本次时隙，下一次从已提交页恢复。一个 10 万行分区在无失败时至少需要约 15 分钟扫完，实际延迟还包括调度、查询和其他分区等待。补录和核对进度在同一事务提交，不重放实时告警、不修改当前持仓或实时游标。该机制依赖源库保留原始成交，完整轮次耗时随分区和行数增加，不覆盖同编号更正或删除。

Demo 持仓、平仓、日终持仓和余额变化默认每页 50 行。导出按全部筛选结果生成，平仓原始 CSV 末列补充与列表一致的 holdingSeconds，控制台布局沿用原格式。首次升级会为 report_row 增加时间排序列与索引，并为 mt5_history_cursor 增加独立核对进度列。大库升级前应预留建索引的时间与磁盘空间。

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

可使用部署环境初始化快照连接，也可由有数据源编辑权限的用户在 Live 页面更新 JDBC 地址、用户名、密码、TLS 模式和服务器时区。界面仅接受单库 MySQL URL，允许 `connectionTimeZone`、`serverTimezone`、`characterEncoding`、`rewriteBatchedStatements`、`useUnicode`、`zeroDateTimeBehavior` 参数。凭据和 TLS 模式单独设置。更换地址、用户名或 TLS 模式时需重新输入密码。保存前会校验连接和快照表结构，事务成功后切换只读池。停用或未配置时，依赖快照的接口返回带原因码的 503，页面显示对应提示。

MT5 快照通过独立只读连接池和一致性事务读取。`VolumeExt` 按一亿换算为手数，账户号、订单号和成交号以字符串返回。首次采集建立当前状态和每张年度成交表的 Deal 游标。报表可查询源库保留的全部成交，风控历史窗口则从接入后开始积累。净值回撤和持续保证金规则在启用后积累对应账户的采样窗口。增量读取假设源端按递增 Deal 编号发布成交。采集失败保留上次成功状态，告警和游标在风控库的同一事务提交。页面分别显示读取时间与最近的成交或持仓更新时间。

MT5 SQL 快照支持身份关联、休眠历史与规则 79。规则 79 按券商日、成交方向及精度比较历史订单 PriceOrder 与成交 Price，以其他账户的滑点中位数为基准，按账户统计偏离。原始终端请求价未保存在此字段。

### MT5 实时行情

风控后端的 [NativeQuotes](backend/src/main/java/com/mt5/lex/risk/source/NativeQuotes.java) 使用随 API 镜像打包的 MT5 客户端连接券商。在 `.env` 或 `make deploy ENV_FILE=…` 指定的文件中配置以下变量，字段示例见 [.env.example](.env.example)。

| 环境变量 | 用途 |
| --- | --- |
| `LEX_MT5_QUOTE_HOST`、`LEX_MT5_QUOTE_PORT` | 券商连接地址和端口。主机留空时跳过行情采集 |
| `LEX_MT5_QUOTE_SERVER`、`LEX_MT5_QUOTE_LOGIN`、`LEX_MT5_QUOTE_PASSWORD` | 服务器全名、登录号和只读密码。连接后校验服务器名称和账号 |
| `LEX_MT5_QUOTE_SOURCE_ID` | 为兼容旧单源部署，未设置时为 `105`。双源部署的参考源固定为 `105`，请先为主源配置另一未占用编号，示例为 `106`。切换券商也要使用新编号。 |
| `LEX_MT5_QUOTE_SYMBOLS` | 填写券商品种名，用逗号分隔。也可显式填写 `@snapshot`，从已配置的快照库 `mt5_symbols` 表读取候选品种 |

两种订阅方式都只采集券商目录中存在且点值为有限正数的品种。至少一个品种订阅成功并收到报价后，可在 Live 的「实时数据源」打开 `MT5 Quotes · <服务器全名>` 查看最新报价。规则 6 在连接有效且处于该品种报价时段时计算报价中断秒数。规则 11 计算同一连接内指定时间窗口的最高 Bid 与最低 Bid 之差。

## 开发与验证

```sh
make build
```

运行 `make help` 查看命令。`make build-backend` 执行 Java 测试并打包，`make build-frontend` 安装锁定依赖并编译前端，`make test` 运行 Java 测试，`make verify` 运行隔离集成与浏览器测试。宿主机编译使用 Java 17、Maven 3.9、Node.js 24 及以上版本。

后端入口是 `com.mt5.lex.risk.RiskApplication`，默认监听 4180。根目录执行 `npm --prefix frontend run dev` 启动 Vite，通过 `LEX_API_ORIGIN` 指定 API。根目录 `npm run dev` 会启动 Compose 部署。

仓库的 GitHub Actions 工作流在推送及拉取请求时构建前后端，运行规则样例和临时 MySQL 上的 MT5 采集回归。

安装包可用 `python3 tests/deploy_smoke.py` 验证从空库安装和重复部署。`python3 tools/verify.py --portable` 运行随包的鉴权、规则、通知与浏览器回归，GitHub Actions 在推送和拉取请求时执行这套检查。完整原型对照需要开发仓库本机保留的原型接口与 CSV。

本机完整回归使用 `npm ci` 安装 Playwright 后执行 `npm run verify`。如使用系统 Chrome，通过 `CHROME_EXECUTABLE` 指定可执行文件；也可以先执行 `npx playwright install chromium`。回归脚本创建独立的临时 MySQL 卷和随机端口，在结束时清理该测试项目。

- `backend/src/main/java/com/mt5/lex/risk/source` 包含 MT5 快照的读取、时间和数量换算、采集与检查点提交。
- `backend/src/main/java/com/mt5/lex/risk/engine` 按交易事件、持仓、账户表现和跨账户分析组织规则。每条告警保留规则版本和触发证据。
- `backend/src/main/resources/db/schema.sql` 是从现有风控库导出的完整结构，`db/data.sql` 保存必要初始化配置。
- `frontend/src/pages` 包含监控中心、报表、规则编辑、告警处置、数据源和审计。写请求使用会话及 CSRF 令牌，修改规则或告警时校验版本。

`mvn -f backend/pom.xml test` 检查规则、金额和权限等逻辑。集成测试会修改规则、账号、告警和数据源，务必在隔离环境运行。线上只读核对使用下文的 `live_readback.py` 和 `live_ui.mjs`。

## 接口验收

成功的 API 请求统一返回 HTTP 200，包括登录和退出。身份认证、权限、参数校验和版本冲突仍使用各自的错误状态。Spring 控制器测试从方法映射生成接口清单，同时计入由安全过滤器处理的登录和退出。

开发机可按下列步骤验证一次性 Demo 环境和 Live 模拟数据。命令只使用临时数据库及本地模拟采集端，不会使用默认端口上已有的工作台。浏览器测试需要已安装 Chromium 或已指定 `CHROME_EXECUTABLE`。

```sh
npm ci
make build
mkdir -p dist
python3 tests/mt5_snapshot_smoke.py --ui --api-observations dist/fixture.json
python3 tools/verify.py --portable --api-observations dist/isolated.json
python3 tests/api_coverage.py --fixture dist/fixture.json --isolated dist/isolated.json --out dist/api-coverage.json
python3 tools/package_release.py dist/lex-risk.tar.gz
python3 tests/deploy_smoke.py --bundle dist/lex-risk.tar.gz --receipt dist/deployment.json
```

回执按 Spring 方法和路由模板统计 HTTP 200，并单列不同报表及 CSV 分支。命中接口不能单独证明所有参数、业务结果或权限组合正确。安装演练会从本地受信任的源码包构建镜像，检查重复部署、角色保留、双副本会话、并发读取及恢复结果。没有私有原型归档时使用随包样本，只有具备完整归档时才可执行 `--full`。

## 管理和分仓配置

平台管理提供公司管理和邮件服务。管理员可从顶部「设置」进入「功能开关」。SMTP 凭据通过 `LEX_SECRET_KEY`（Base64 编码的 32 字节密钥）加密。首次本机启动会生成该密钥。迁移已有风控库时请通过密钥管理系统同步原密钥。修改 SMTP 主机、端口、用户或 TLS 模式时，须重新输入密码或显式清除。连接测试只尝试建立经过 TLS 验证的 SMTP 会话。

### 配置 Cloudflare Email Sending

在「设置 → 功能开关 → 邮件服务」新增邮件服务，填写以下值：

| 字段 | 值 |
| --- | --- |
| 主机 | `smtp.mx.cloudflare.net` |
| 端口 | `465` |
| TLS | 开启（隐式 TLS） |
| 用户名 | `api_token` |
| 密码 | Cloudflare Email Sending API token |
| 允许的发件人 | 已在 Cloudflare 验证的地址，例如 `alerts@example.com` |

保存后点击「测试连接」。然后在同页的 Email 告警渠道中选择该邮件服务、选择允许的发件人和收件邮箱，并启用渠道。API token 只填写到密码字段，不要写入代码、仓库或公开日志。若 token 曾经出现在聊天、截图或日志中，应先在 Cloudflare 撤销并重新生成。

「A/B 路由记录 → 分仓管理」按优先级和规则编号匹配。规则可以限定服务器、账号、组、品种和品种类别。模式匹配支持 `*`、`?` 和组名中的字面反斜杠。每次修改均保存修订、操作者与生效时间。已配置交易源的 Live 工作区首次导入 Demo 分仓规则，此后独立修订。匹配测试展示给定输入的 A-Book 比例。既有日切、LP 和成交记录沿用各自的历史快照。

## Live 对账与规则复制

部署完成后运行 `python3 tests/live_readback.py`。验收会从部署环境读取连接参数，分别对照源库与已登录的 Live API，输出账户、持仓和成交数量、最近成交时间、上次成功采集时间。同时核对 MT5 挂单。输出只包含汇总信息。浏览器实测入口为 `node tests/live_ui.mjs http://127.0.0.1:5180`，管理员凭据从进程环境传入。

在「实时数据源」登记事件来源后，管理员通过 `POST /api/sources/{id}/events?mode=live` 上报。每批最多 5,000 条，金额、手数、汇率等数值字段须用 JSON 数字，`timeUtc` 使用 ISO 8601 UTC 时间，Live 事件最多可领先服务器 60 秒。托管采集源不接受 Live 手工事件。产品目录按来源展示，交易账户支持按来源、平台、账号、姓名或组筛选。

「风控规则」支持按名称、来源、类型筛选，单条和批量复制只可选择同一数据模式内的平台相同的来源。预览后确认，系统在一个事务中创建停用的副本。提交时重验原规则版本，相同请求重试只创建一次。

告警的在线保留期限按 Demo 和 Live 分别设置。期限从风控库接收告警时计算，过期后从日常队列、报表、推送和待投递任务中排除。调整期限可以恢复历史查询，原始审计记录会保留。为支持原型验收，导入的固定 Demo 告警长期可见。

真实成交回放验收运行 `python3 tools/verify.py --portable --replay-live data/verification/live-risk-replay.json`。它从本机已部署的 Live 读取真实开仓成交，只在这次新建的隔离库设置测试阈值，并核对生成的告警、事件证据和重放结果。

Live 规则 80 比较主行情与 Vantage 参考源（来源 105）的同名、同报价币种合约。主行情批次到达时，系统比较两侧最新中间价，偏离基点为（主中间价 − 参考中间价）÷ 参考中间价 × 10,000。阈值、报价有效期和最大时间差可在规则卡片编辑。告警证据包含两侧买卖价、时间和 Tick 编号。

在 Compose 环境中将 `LEX_MT5_REFERENCE_ENV_FILE` 指向本机受保护的环境文件，设置 `LEX_MT5_REFERENCE_HOST`、`PORT`、`LOGIN`、`PASSWORD`、`SERVER`、`SYMBOLS`（各键均使用 `LEX_MT5_REFERENCE_` 前缀）。主源和参考源使用不同来源编号。参考源的 `SYMBOLS=@snapshot` 会订阅终端可用的 SQL 目录合约。

## 许可证

LEX 采用 [MIT + NO CLAUDE（MITNC-1.0）](LICENSE) 许可证。第三方组件按各自的许可证授权。
