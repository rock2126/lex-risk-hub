# python-mt5-connect 文档（gRPC / HTTP / WebSocket）

> **版本**: v1.0  
> **更新日期**: 2026-07-14  
> **协议**: gRPC / Protocol Buffers  
> **服务名**: `mt5.MT5Manager`

---

## 概述

MT5 Manager 是一个基于 Python 的 gRPC 服务，封装了 MetaTrader 5 Manager API，提供用户管理、账户操作、交易下单、持仓管理、行情查询等功能。服务通过 Envoy Gateway 按 gRPC method 同时以 gRPC、HTTP REST、WebSocket 三种协议对外暴露；下文每个接口条目均标注其 gRPC 方法名及对应的 HTTP（或 WS）等价路径。

### 连接信息

| 环境 | 地址 | 端口 |
|------|------|------|
| DEV | 通过 Teleport 代理 | 9001 (gRPC) |
| PROD | Envoy Gateway 统一入口，按 gRPC method 路由到 12 个微服务 | 9001 (gRPC) / 8080 (HTTP REST+WS) / 9090 (metrics) |

### 通用响应格式

所有 API 响应都包含以下字段：

| 字段 | 类型 | 说明 |
|------|------|------|
| `ret_code` | int64 | 返回码，0 表示成功 |
| `ret_msg` | string | 返回消息 |
| `time_now` | int64 | 服务器时间戳 (Unix) |
| `result` | object | 响应数据 |

### 错误码

完整错误码列表（系统级/认证/用户管理/交易，共 60+ 项）见下方「错误码详解」章节。

---

## 错误码详解

> 本节内容合并自 `docs/ERROR_CODES.md`（该文件保留为精简重定向，避免两处维护）。所有 API 响应中的 `ret_code` 字段均使用本节定义的错误码。`ret_code = 0` 表示成功，其余均为错误。

### 一、系统级错误码（0 - 15）

| 错误码 | 常量 | 含义 | 前端建议处理 |
|--------|------|------|-------------|
| `0` | SUCCESS | **成功** | 正常展示数据 |
| `1` | ERROR_NONE | 成功，但无数据返回 | 展示空状态 |
| `2` | ERROR_GENERIC | 系统内部错误 | 提示"系统异常，请稍后重试" |
| `3` | ERROR_INVALID_PARAM | 请求参数无效 | 提示"参数错误"，检查请求字段 |
| `4` | ERROR_INVALID_DATA | 数据格式错误 | 提示"数据异常" |
| `5` | - | 磁盘错误（MT5 服务器侧） | 提示"系统异常，请稍后重试" |
| `6` | - | 内存错误（MT5 服务器侧） | 提示"系统异常，请稍后重试" |
| `7` | ERROR_NETWORK | 网络错误 | 提示"网络异常，请检查连接" |
| `8` | ERROR_PERMISSIONS | 权限不足 | 提示"无操作权限" |
| `9` | ERROR_TIMEOUT | 请求超时 | 提示"请求超时，请稍后重试" |
| `10` | - | 无连接 | 提示"网络异常，请检查连接" |
| `11` | - | 未找到（与 13 同义，MT5 内部保留两个码） | 提示"账户/订单不存在" |
| `12` | - | 部分完成 | 按部分成功处理，提示"仅部分完成" |
| `13` | ERROR_NOT_FOUND | 资源未找到 | 提示"账户/订单不存在" |
| `14` | - | 已取消 | 提示"操作已取消" |
| `15` | - | 不支持（该操作/字段在当前 SDK 版本下不可用） | 提示"暂不支持该操作" |

### 二、认证错误码（1000 - 1999）

| 错误码 | 含义 | 前端建议处理 |
|--------|------|-------------|
| `1001` | 账户无效 | 提示"账户不存在或无效" |
| `1002` | 账户已禁用 | 提示"该账户已被禁用，请联系客服" |
| `1020` | 未知账户 | 提示"账户信息异常" |

### 三、用户管理错误码（3000 - 3999）

> 主要出现在 `AddUser`、`UpdateUser`、`DeleteUser` 等用户管理接口。

| 错误码 | 常量 | 含义 | 前端建议处理 |
|--------|------|------|-------------|
| `3002` | - | 服务器已无可用账号（登录号耗尽） | 提示"暂无可用账号，请联系管理员" |
| `3003` | - | 该登录号已在另一台服务器保留 | 提示"账号冲突，请换一个登录号" |
| `3004` | ERROR_USER_EXISTS | 该登录号已存在 | 提示"账号已存在，请勿重复创建" |
| `3008` | - | 账户存在未平仓头寸，无法删除 | 提示"该账户有持仓中的订单，请先平仓" |

### 四、交易错误码（10000 - 10999）

> 主要出现在 `SendOrder`、`ModifyOrder`、`ModifyPosition`、`CancelOrder`、`ClosePosition` 等交易接口。
> 这些错误码由 MT5 交易服务器直接返回，透传给前端。

#### 4.1 成功类

| 错误码 | 含义 | 备注 |
|--------|------|------|
| `10009` | 交易请求已完成 | 内部成功码，对外 `ret_code = 0` |
| `10008` | 挂单已提交（等待触发） | 限价单、止损单等挂单成功 |
| `10010` | 部分成交 | 仅完成了请求的部分量 |

#### 4.2 价格/报价类

| 错误码 | 含义 | 前端建议处理 |
|--------|------|-------------|
| `10004` | 重新报价（Requote） | 提示"价格已变动，请确认新价格后重试" |
| `10015` | 无效价格 | 提示"下单价格无效，请检查后重试" |
| `10016` | 止损/止盈价格无效 | 提示"止损或止盈价格设置有误" |
| `10020` | 价格已变动 | 提示"市场价格已变动，请刷新后重试" |
| `10021` | 当前无报价 | 提示"品种暂无报价，请稍后重试" |

#### 4.3 交易量类

| 错误码 | 含义 | 前端建议处理 |
|--------|------|-------------|
| `10014` | 交易量无效 | 提示"交易手数无效，请检查最小/最大手数限制" |
| `10034` | 该品种交易量已达上限 | 提示"该品种持仓量已达上限" |
| `10038` | 平仓量超过当前持仓量 | 提示"平仓手数超过持仓量" |

#### 4.4 账户/资金类

| 错误码 | 常量 | 含义 | 前端建议处理 |
|--------|------|------|-------------|
| `10019` | ERROR_INSUFFICIENT_BALANCE | **余额不足** | 提示"账户余额不足，请充值后重试" |
| `10032` | - | 该操作仅限真实账户 | 提示"模拟账户不支持此操作" |
| `10033` | - | 挂单数量已达上限 | 提示"挂单数量已达上限，请先取消部分挂单" |
| `10040` | - | 持仓数量已达上限 | 提示"持仓数量已达上限" |

#### 4.5 市场状态类

| 错误码 | 含义 | 前端建议处理 |
|--------|------|-------------|
| `10017` | 账户或品种交易已禁用 | 提示"该账户或品种当前禁止交易" |
| `10018` | 市场已关闭 | 提示"当前市场已休市，请在交易时段内操作" |
| `10031` | 与交易服务器断开连接 | 提示"交易服务器连接断开，请稍后重试" |

#### 4.6 订单状态类

| 错误码 | 含义 | 前端建议处理 |
|--------|------|-------------|
| `10006` | 请求被服务器拒绝 | 提示"下单请求被拒绝，请联系客服" |
| `10007` | 请求被用户取消 | 提示"操作已取消" |
| `10011` | 请求处理错误 | 提示"交易处理出错，请重试" |
| `10012` | 请求因超时被取消 | 提示"下单超时，请重试" |
| `10013` | 无效请求 | 提示"请求参数有误" |
| `10022` | 无效到期时间 | 提示"挂单到期时间无效，请重新设置" |
| `10023` | 订单状态已变更 | 提示"订单状态已改变，请刷新后查看" |
| `10024` | 请求过于频繁 | 提示"操作过于频繁，请稍后再试" |
| `10025` | 请求无任何变更 | 提示"未检测到修改内容" |
| `10028` | 请求正在处理中 | 提示"订单处理中，请勿重复操作" |
| `10029` | 订单/头寸已被冻结 | 提示"该订单已被冻结，无法操作" |
| `10035` | 订单类型错误或被禁止 | 提示"该订单类型不支持" |
| `10036` | 头寸已平仓 | 提示"该持仓已平仓" |
| `10039` | 该头寸已存在平仓订单 | 提示"该持仓已有平仓挂单" |
| `10041` | 挂单激活被拒绝 | 提示"挂单触发条件不满足" |

#### 4.7 交易规则类

| 错误码 | 含义 | 前端建议处理 |
|--------|------|-------------|
| `10026` | 服务端禁用了自动交易 | 提示"自动交易已被服务器关闭" |
| `10027` | 客户端禁用了自动交易 | 提示"请在平台设置中开启自动交易" |
| `10030` | 无效的订单成交类型 | 提示"不支持该成交方式（FOK/IOC）" |
| `10042` | 该账户仅允许做多 | 提示"该账户仅支持买入操作" |
| `10043` | 该账户仅允许做空 | 提示"该账户仅支持卖出操作" |
| `10044` | 仅允许平仓操作 | 提示"该账户当前仅允许平仓" |
| `10045` | 须按先进先出（FIFO）规则平仓 | 提示"请按开仓顺序平仓（FIFO规则）" |
| `10046` | 禁止持有反向头寸 | 提示"不允许同时持有同品种多空双向头寸" |

### 五、错误码快速索引

```
0     → 成功
1     → 成功，无数据
2     → 系统内部错误
3     → 参数无效
4     → 数据格式错误
5     → 磁盘错误
6     → 内存错误
7     → 网络错误
8     → 权限不足
9     → 超时
10    → 无连接
11    → 未找到
12    → 部分完成
13    → 未找到
14    → 已取消
15    → 不支持

1001  → 账户无效
1002  → 账户已禁用
1020  → 未知账户

3002  → 无可用账号
3003  → 账号被保留
3004  → 账号已存在
3008  → 存在未平仓头寸

10004 → 重新报价
10006 → 请求被拒绝
10007 → 请求被用户取消
10008 → 挂单已提交
10009 → 成功（内部码）
10010 → 部分成交
10011 → 处理错误
10012 → 超时取消
10013 → 无效请求
10014 → 交易量无效
10015 → 价格无效
10016 → 止损/止盈无效
10017 → 交易已禁用
10018 → 市场已关闭
10019 → 余额不足 ⭐
10020 → 价格已变动
10021 → 无报价
10022 → 到期时间无效
10023 → 订单状态已变更
10024 → 请求过频
10025 → 无变更
10026 → 服务器禁止自动交易
10027 → 客户端禁止自动交易
10028 → 请求锁定中
10029 → 订单已冻结
10030 → 成交类型无效
10031 → 交易服务器断开
10032 → 仅限真实账户
10033 → 挂单数量上限
10034 → 品种交易量上限
10035 → 订单类型错误
10036 → 头寸已平仓
10038 → 平仓量超限
10039 → 已有平仓订单
10040 → 持仓数量上限
10041 → 挂单激活被拒
10042 → 仅允许做多
10043 → 仅允许做空
10044 → 仅允许平仓
10045 → FIFO 平仓规则
10046 → 禁止反向持仓
```

### 六、前端推荐处理策略

```typescript
function handleApiError(retCode: number, retMsg: string): string {
  // 成功
  if (retCode === 0) return "";

  // 系统级
  if (retCode === 9)    return "请求超时，请稍后重试";
  if (retCode === 7)    return "网络异常，请检查连接";
  if (retCode === 2)    return "系统异常，请稍后重试";
  if (retCode === 3)    return "参数错误，请检查输入";
  if (retCode === 8)    return "无操作权限";
  if (retCode === 13)   return "账户或订单不存在";

  // 账户
  if (retCode === 1001) return "账户不存在或无效";
  if (retCode === 1002) return "账户已被禁用，请联系客服";
  if (retCode === 3004) return "账号已存在，请勿重复创建";
  if (retCode === 3008) return "该账户存在未平仓订单";

  // 交易 - 高频错误优先
  if (retCode === 10019) return "账户余额不足，请充值";
  if (retCode === 10018) return "当前市场已休市";
  if (retCode === 10017) return "该账户或品种已禁止交易";
  if (retCode === 10004) return "价格已变动，请刷新后重试";
  if (retCode === 10014) return "交易手数无效";
  if (retCode === 10016) return "止损/止盈价格设置有误";
  if (retCode === 10036) return "该持仓已平仓";
  if (retCode === 10038) return "平仓量超过当前持仓量";
  if (retCode === 10024) return "操作过于频繁，请稍后再试";

  // 兜底：显示服务端原始描述
  return retMsg || "操作失败，请联系客服";
}
```

---

## 一、用户管理 API

### 1.1 AddUser - 创建用户

创建新的 MT5 交易账户。

**HTTP**: `POST /api/v1/admin/users`

**请求参数** `AddUserRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| login | int64 | 否 | 登录 ID（留空则自动分配） |
| group | string | **是** | 交易组名称 |
| name | string | 否 | 用户全名 |
| first_name | string | 否 | 名 |
| last_name | string | 否 | 姓 |
| middle_name | string | 否 | 中间名 |
| email | string | 否 | 邮箱 |
| phone | string | 否 | 电话 |
| company | string | 否 | 公司 |
| city | string | 否 | 城市 |
| leverage | int32 | 否 | 杠杆（默认 100） |
| balance | double | 否 | 初始余额 |
| credit | double | 否 | 初始信用额度 |
| agent | int64 | 否 | 代理账户 |
| rights | string | 否 | 权限标志 |
| master_password | string | 否 | 主密码 |
| investor_password | string | 否 | 投资者密码 |
| comment | string | 否 | 备注 |
| status | string | 否 | 状态 |

**响应** `AddUserResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "login": 108290,
    "group": "real\\USD",
    "name": "Test User",
    "balance": 0,
    "leverage": 100
  }
}
```

---

### 1.2 UpdateUser - 更新用户

更新用户信息。

**HTTP**: `PUT /api/v1/admin/users/{login}`

**请求参数** `UpdateUserRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| login | int64 | **是** | 登录 ID |
| group | string | 否 | 交易组 |
| leverage | int64 | 否 | 杠杆 |
| first_name | string | 否 | 名 |
| last_name | string | 否 | 姓 |
| name | string | 否 | 全名 |
| email | string | 否 | 邮箱 |
| phone | string | 否 | 电话 |
| master_password | string | 否 | 主密码 |
| investor_password | string | 否 | 投资者密码 |
| agent | int64 | 否 | 代理账户 |
| status | string | 否 | 状态 |
| comment | string | 否 | 备注 |

---

### 1.3 GetUser - 获取用户

获取单个用户详细信息。

**HTTP**: `GET /api/v1/query/users/{login}`

**请求参数** `GetUserRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| login | int64 | **是** | 登录 ID |

**响应** `GetUserResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "login": 108289,
    "group": "real\\USD",
    "name": "Test User",
    "email": "test@example.com",
    "balance": 10000.00,
    "leverage": 100,
    "rights": "USER_RIGHT_ENABLED",
    "credit": 0
  }
}
```

---

### 1.4 GetUsersByGroup - 获取组用户

获取指定交易组的所有用户。

**HTTP**: `GET /api/v1/query/users`

**请求参数** `GetUsersByGroupRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| group | string | **是** | 交易组名称 |

**响应** `GetUsersByGroupResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "data": [
      {"login": 1000, "group": "managers\\administrators", "balance": 100000},
      {"login": 1001, "group": "managers\\administrators", "balance": 50000}
    ]
  }
}
```

---

### 1.5 GetUsersTotal - 获取用户总数

获取系统中的用户总数。

**HTTP**: `GET /api/v1/query/users/total`

**请求参数** `GetUsersTotalRequest`: 无

**响应** `GetUsersTotalResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "total": 15234
  }
}
```

---

## 二、账户管理 API

### 2.1 GetAccount - 获取账户信息

获取账户余额、保证金等信息。

**HTTP**: `GET /api/v1/query/accounts/{login}`

**请求参数** `GetAccountRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| login | int64 | **是** | 登录 ID |
| force_refresh | bool | 否 | 是否强制跳过缓存从服务器获取 |

**响应** `GetAccountResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "login": 108289,
    "balance": 10000.00,
    "equity": 10250.50,
    "margin": 500.00,
    "margin_free": 9750.50,
    "margin_level": 2050.10,
    "profit": 250.50,
    "credit": 0
  }
}
```

---

### 2.2 GetAccounts - 批量获取账户

获取指定组的所有账户信息。

**HTTP**: `GET /api/v1/query/accounts`

**请求参数** `GetAccountsRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| group | string | 否 | 交易组过滤 |
| filter | string | 否 | 额外过滤条件 |

---

## 三、资金操作 API

### 3.1 Deposit - 入金

向账户存入资金。

**HTTP**: `POST /api/v1/balance/deposit`

**请求参数** `DepositRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| login | int64 | **是** | 登录 ID |
| amount | double | **是** | 入金金额（正数） |
| comment | string | 否 | 备注（首段作为幂等业务键） |
| enable_trading | bool | 否 | 入金后是否自动开启交易权限 |

**响应** `BalanceOperationResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "入金成功",
  "time_now": 1736899200,
  "result": {
    "login": 108289,
    "deal_ticket": 550012
  }
}
```

---

### 3.2 Withdraw - 出金

从账户提取资金。

**HTTP**: `POST /api/v1/balance/withdraw`

**请求参数** `WithdrawRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| login | int64 | **是** | 登录 ID |
| amount | double | **是** | 出金金额（正数） |
| comment | string | 否 | 备注（首段作为幂等业务键） |

> 注意：出金金额不能超过可用保证金（`margin_free`）

---

### 3.3 CreditDeposit - 信用入金（赠金）

向账户添加信用额度。

**HTTP**: `POST /api/v1/balance/credit-deposit`

**请求参数** `CreditDepositRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| login | int64 | **是** | 登录 ID |
| amount | double | **是** | 信用金额 |
| comment | string | 否 | 备注 |

---

### 3.4 CreditWithdraw - 信用出金

从账户扣除信用额度。

**HTTP**: `POST /api/v1/balance/credit-withdraw`

**请求参数** `CreditWithdrawRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| login | int64 | **是** | 登录 ID |
| amount | double | **是** | 信用金额 |
| comment | string | 否 | 备注 |

---

## 四、交易下单 API

### 4.1 SendOrder - 下单 ⭐

发送交易订单（市价单/限价单）。

**HTTP**: `POST /api/v1/trade/orders`

**请求参数** `SendOrderRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| login | int64 | **是** | 登录 ID |
| symbol | string | **是** | 交易品种（如 EURUSD） |
| volume_lots | double | **是** | 交易量（手数，如 0.01） |
| order_type | string | **是** | 订单类型（见下表） |
| price_order | double | 否 | 委托价格（限价/止损挂单必填） |
| price_trigger | double | 否 | Stop-Limit 触发价 |
| price_sl | double | 否 | 止损价 |
| price_tp | double | 否 | 止盈价 |
| type_time | string | 否 | 过期策略：`GTC`/`DAY`/`SPECIFIED`/`SPECIFIED_DAY` |
| expiration | string | 否 | 挂单到期时间 ISO8601 |
| comment | string | 否 | 订单备注 |

**订单类型** `order_type`:

| 值 | 说明 |
|---|------|
| `BUY` | 市价买入 |
| `SELL` | 市价卖出 |
| `BUY_LIMIT` | 买入限价单 |
| `SELL_LIMIT` | 卖出限价单 |
| `BUY_STOP` | 买入止损单 |
| `SELL_STOP` | 卖出止损单 |
| `BUY_STOP_LIMIT` | 买入止损限价单 |
| `SELL_STOP_LIMIT` | 卖出止损限价单 |

**响应** `SendOrderResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "order_ticket": 1060066,
    "deal_ticket": 550013
  }
}
```

**示例**:

```python
# 市价买入 0.01 手 EURUSD
request = SendOrderRequest(
    login=108289,
    symbol="EURUSD",
    volume_lots=0.01,
    order_type="BUY",
    comment="Test buy order"
)
```

---

### 4.2 GetOpenOrders - 获取当前活跃挂单 ⭐

获取用户的当前活跃挂单列表（底层调用 MT5 `OrderRequestOpen`，不混入持仓）。

**HTTP**: `GET /api/v1/query/open-orders/{login}`

**请求参数** `GetOpenOrdersRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| login | int64 | **是** | 登录 ID |
| force_refresh | bool | 否 | 是否强制跳过缓存 |

**响应** `GetOpenOrdersResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "获取成功",
  "time_now": 1736899200,
  "result": {
    "data": [
      {
        "order": 1060066,
        "login": 108289,
        "symbol": "EURUSD",
        "type": "OP_BUY_LIMIT",
        "volume_initial_lots": 0.01,
        "volume_current_lots": 0.01,
        "price_order": 1.08500,
        "price_current": 1.08550,
        "state": "ORDER_STATE_PLACED",
        "time_setup": 1736899100
      }
    ]
  }
}
```

---

### 4.2.1 GetHistoryOrders - 获取历史订单列表 ⭐

获取指定时间范围内的历史订单（底层调用 MT5 `HistoryRequest`）。

**HTTP**: `GET /api/v1/query/history-orders/{login}`

**请求参数** `GetHistoryOrdersRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| login | int64 | **是** | 登录 ID |
| from_time | int64 | 否 | 起始时间戳 (Unix 秒) |
| to_time | int64 | 否 | 结束时间戳 (Unix 秒) |

---

### 4.3 GetOrder - 获取单个订单

**HTTP**: `GET /api/v1/query/orders/{order_ticket}`

**请求参数** `GetOrderRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| order_ticket | int64 | **是** | 订单票号 |

---

### 4.4 ModifyOrder - 修改挂单

仅修改未成交挂单的委托价、触发价、止损/止盈或过期时间（对应 MT5 `TA_DEALER_ORD_MODIFY`）。如需修改持仓 SL/TP，请使用 `ModifyPosition`。

**HTTP**: `PATCH /api/v1/trade/orders/{order_ticket}`

**请求参数** `ModifyOrderRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| login | int64 | **是** | 登录 ID |
| order_ticket | int64 | **是** | 挂单票号 |
| price_order | optional double | 否 | 新挂单价（未传不修改） |
| price_trigger | optional double | 否 | 新 Stop-Limit 触发价 |
| price_sl | optional double | 否 | 新止损（未传不修改，`0` 清除，正数更新） |
| price_tp | optional double | 否 | 新止盈（未传不修改，`0` 清除，正数更新） |
| type_time | string | 否 | 过期策略：`GTC`/`DAY`/`SPECIFIED`/`SPECIFIED_DAY` |
| time_expiration | int64 | 否 | 到期 Unix 秒时间戳 |
| comment | string | 否 | 备注 |

---

### 4.4.1 ModifyPosition - 修改持仓止损止盈

修改已开仓持仓的止损/止盈（对应 MT5 `TA_DEALER_POS_MODIFY`）。

**HTTP**: `PATCH /api/v1/trade/positions/{position_ticket}`

**请求参数** `ModifyPositionRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| login | int64 | **是** | 登录 ID |
| position_ticket | int64 | **是** | 持仓票号 |
| price_sl | optional double | 否 | 新止损（未传不修改，`0` 清除，正数更新） |
| price_tp | optional double | 否 | 新止盈（未传不修改，`0` 清除，正数更新） |

---

### 4.5 CancelOrder - 撤销挂单

撤销挂单（仅限未成交的挂单，对应 MT5 `OrderCancel` / `TA_DEALER_ORD_REMOVE`）。

**HTTP**: `DELETE /api/v1/trade/orders/{order_ticket}`

**请求参数** `CancelOrderRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| order_ticket | int64 | **是** | 挂单票号 |
| login | int64 | 否 | 登录 ID（用于缓存失效及高并发通道） |

---

## 五、持仓管理 API

### 5.1 GetPositions - 获取持仓 ⭐

获取用户当前持仓列表。

**HTTP**: `GET /api/v1/query/positions/{login}`

**请求参数** `GetPositionsRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| login | int64 | **是** | 登录 ID |

**响应** `GetPositionsResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "data": [
      {
        "position": 1060066,
        "login": 108289,
        "symbol": "EURUSD",
        "action": "POSITION_BUY",
        "volume_lots": 0.01,
        "price_open": 1.08500,
        "price_current": 1.08600,
        "price_sl": 1.08000,
        "price_tp": 1.09000,
        "profit": 10.00,
        "storage": -0.50,
        "time_create": 1736899100
      }
    ]
  }
}
```

---

### 5.2 ClosePosition - 平仓 ⭐

关闭指定持仓。

**HTTP**: `POST /api/v1/trade/positions/{position_ticket}/close`

**请求参数** `ClosePositionRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| login | int64 | **是** | 登录 ID |
| position_ticket | int64 | **是** | 持仓票号 |
| volume_lots | double | 否 | 平仓手数（0 = 全部平仓） |

**响应** `ClosePositionResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "order_ticket": 1060067,
    "deal_ticket": 550014,
    "close_price": 1.08600,
    "close_time": 1736899300,
    "profit": 10.00,
    "profit_confirmed": true
  }
}
```

---

## 六、交易历史 API

### 6.1 GetDeals - 获取成交记录 ⭐

风控批量采集入口为 `GET /api/v1/query/source-snapshot`：返回当前连接名称、UTC 毫秒采集时间，以及 users/accounts/positions/orders/groups/symbols/deals 数组。按组批量读取，不逐账户发起查询。可选 `from_time` / `to_time` 为 MT5 服务器本地时间轴的秒值，按同一组读取成交增量，单次窗口不超过一天；未提供时只读取当前状态。SDK 失败不会返回成功的空快照。

获取用户的成交历史记录。

**HTTP**: `GET /api/v1/query/deals/{login}`

**请求参数** `GetDealsRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| login | int64 | **是** | 登录 ID |
| from_time | int64 | **是** | 起始时间戳 (Unix 秒) |
| to_time | int64 | **是** | 结束时间戳 (Unix 秒) |

**响应** `GetDealsResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "data": [
      {
        "deal": 123456,
        "order": 1060066,
        "login": 108289,
        "symbol": "EURUSD",
        "time": 1736899100,
        "action": "BUY",
        "entry": "IN",
        "volume": 0.01,
        "price": 1.08500,
        "profit": 0,
        "commission": -0.07,
        "storage": 0
      },
      {
        "deal": 123457,
        "order": 1060067,
        "login": 108289,
        "symbol": "EURUSD",
        "time": 1736899300,
        "action": "SELL",
        "entry": "OUT",
        "volume": 0.01,
        "price": 1.08600,
        "profit": 10.00,
        "commission": -0.07,
        "storage": -0.50
      }
    ]
  }
}
```

**Entry 类型说明**:

成交的 `volume_ext` / `volume_closed_ext` 是原始扩展数量（每手 100000000 单位）；`volume_lots` / `volume_closed_lots` 为手数。既有 `volume` / `volume_closed` 仍为手数。

| 值 | 说明 |
|---|------|
| `IN` | 开仓 |
| `OUT` | 平仓 |
| `INOUT` | 反向开仓 |
| `OUT_BY` | 对冲平仓 |

---

## 七、交易品种 API

### 7.1 GetAllSymbols - 获取所有品种

获取所有交易品种配置。

**HTTP**: `GET /api/v1/query/symbols`

**请求参数** `GetAllSymbolsRequest`: 无

**响应** `GetAllSymbolsResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "data": [
      {
        "symbol": "EURUSD",
        "description": "Euro vs US Dollar",
        "currency_base": "EUR",
        "currency_profit": "USD",
        "digits": 5,
        "contract_size": 100000,
        "volume_min": 0.01,
        "volume_max": 100
      }
    ]
  }
}
```

---

### 7.2 GetSymbol - 获取单个品种

**HTTP**: `GET /api/v1/query/symbols/{symbol}`

**请求参数** `GetSymbolRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| symbol | string | **是** | 品种名称 |

---

### 7.3 UpsertSymbol - 创建/更新品种

**HTTP**: `POST /api/v1/admin/symbols`

**请求参数** `UpsertSymbolRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| symbol | MTConSymbol | **是** | 品种配置 |

---

### 7.4 DeleteSymbol - 删除品种

**HTTP**: `DELETE /api/v1/admin/symbols/{symbol}`

**请求参数** `DeleteSymbolRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| symbol | string | **是** | 品种名称 |

---

## 八、行情数据 API

### 8.1 GetTicks - 获取行情

获取指定品种的 Tick 数据。

**HTTP**: `GET /api/v1/quotes/ticks`

**请求参数** `GetTicksRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| symbol | string | **是** | 品种名称 |
| from_time | int64 | 否 | 起始时间戳（0 = 内存最新） |
| to_time | int64 | 否 | 结束时间戳 |
| limit | int32 | 否 | 最大返回条数 |
| raw | bool | 否 | 是否返回原始数据 |

**响应** `GetTicksResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "data": [
      {
        "time": 1736899199,
        "bid": 1.08550,
        "ask": 1.08560,
        "volume": 100,
        "flags": 0
      }
    ]
  }
}
```

---

### 8.2 GetLatestQuote - 获取最新行情

获取单个品种的最新报价（bid/ask/last）。

**HTTP**: `GET /api/v1/quotes/latest`

**请求参数** `GetLatestQuoteRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| symbol | string | **是** | 品种名称 |

**响应** `GetLatestQuoteResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "symbol": "EURUSD",
    "bid": 1.08550,
    "ask": 1.08560,
    "last": 1.08555,
    "volume": 100,
    "time": 1736899199
  }
}
```

---

### 8.3 GetLatestQuotes - 批量获取最新行情

批量获取多个品种的最新报价。

**HTTP**: `GET /api/v1/quotes/latest/batch`

**请求参数** `GetLatestQuotesRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| symbols | repeated string | **是** | 品种名称列表 |

**响应** `GetLatestQuotesResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "data": [
      {"symbol": "EURUSD", "bid": 1.08550, "ask": 1.08560, "last": 1.08555, "volume": 100, "time": 1736899199},
      {"symbol": "GBPUSD", "bid": 1.26400, "ask": 1.26415, "last": 1.26410, "volume": 80, "time": 1736899199}
    ]
  }
}
```

---

### 8.4 GetChartBars - 获取图表 K 线数据

获取指定品种、周期的 K 线（实时聚合，空时自动回退至 MT5 `ChartRequest`）。

**HTTP**: `GET /api/v1/quotes/bars`

**请求参数** `GetChartBarsRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| symbol | string | **是** | 品种名称 |
| timeframe | string | **是** | 周期：`M1`/`M5`/`M15`/`M30`/`H1`/`H4`/`D1`/`W1`（兼容 `1m`/`5m` 等） |
| from_time | int64 | 否 | 起始时间戳（秒） |
| to_time | int64 | 否 | 结束时间戳（秒） |
| limit | int32 | 否 | 返回条数限制 |

**响应** `GetChartBarsResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "bars": [
      {"time": 1736899140, "open": 1.08540, "high": 1.08560, "low": 1.08530, "close": 1.08550, "volume": 42}
    ]
  }
}
```

---

### 8.5 GetHistoryBars - 获取历史 K 线数据

从 MT5 `ChartRequest` 获取历史 K 线（服务端聚合，包含点差与 Tick 成交量）。

**HTTP**: `GET /api/v1/quotes/bars/history`

**请求参数** `GetHistoryBarsRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| symbol | string | **是** | 交易品种 |
| timeframe | string | **是** | 周期：`M1`/`M5`/`M15`/`M30`/`H1`/`H4`/`D1`/`W1` |
| from_time | int64 | **是** | 开始时间戳（秒） |
| to_time | int64 | **是** | 结束时间戳（秒） |

**响应** `GetHistoryBarsResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "bars": [
      {
        "time": 1700000000,
        "open": 1.08540,
        "high": 1.08560,
        "low": 1.08530,
        "close": 1.08550,
        "volume": 42,
        "tick_volume": 120,
        "spread": 10
      }
    ]
  }
}
```

---

### 8.6 GetTickStat - 获取Tick统计（日内OHLC）

获取指定品种当日的 Tick 统计数据（来自 MT5 TickStat API）。

**HTTP**: `GET /api/v1/quotes/tick-stat`

**请求参数** `GetTickStatRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| symbol | string | **是** | 品种名称 |

**响应** `GetTickStatResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "symbol": "EURUSD",
    "datetime": 1736899200,
    "bid_high": 1.08700,
    "bid_low": 1.08300,
    "ask_high": 1.08715,
    "ask_low": 1.08310,
    "last_high": 1.08710,
    "last_low": 1.08305,
    "price_open": 1.08400,
    "price_close": 1.08550,
    "trade_deals": 1520,
    "trade_buy_volume": 8600,
    "trade_sell_volume": 8100
  }
}
```

---

## 九、Dealer 请求 API

### 9.1 GetDealerRequests - 获取所有 Dealer 请求

获取队列中的所有交易请求。

**HTTP**: `GET /api/v1/query/dealer-requests`

**请求参数** `GetDealerRequestsRequest`: 无

---

### 9.2 GetDealerRequest - 获取单个 Dealer 请求

**HTTP**: `GET /api/v1/query/dealer-requests/{request_id}`

**请求参数** `GetDealerRequestRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| request_id | int64 | **是** | 请求 ID |

---

### 9.3 DealerGetRequest - 获取队列首个待处理请求

获取队列中的第一个待处理请求。

**HTTP**: `GET /api/v1/trade/dealer/requests/first`

---

### 9.4 DealerLockRequest - 锁定 Dealer 请求

锁定指定请求以进行处理。

**HTTP**: `POST /api/v1/trade/dealer/requests/{request_id}/lock`

**请求参数** `DealerLockRequestRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| request_id | int64 | **是** | 请求 ID |

---

### 9.5 DealerAnswerRequest - 确认/回复 Dealer 请求

响应交易请求。

**HTTP**: `POST /api/v1/trade/dealer/requests/{request_id}/answer`

**请求参数** `DealerAnswerRequestRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| request_id | int64 | **是** | 请求 ID |
| confirm | MTConfirm | **是** | 确认信息 |

---

### 9.6 GetDealerRequestsTotal - 获取 Dealer 请求总数

获取队列中的请求总数。

**HTTP**: `GET /api/v1/query/dealer-requests/total`

---

## 十、监控 API

### 10.1 HealthCheck - 健康检查

检查连接池、Pumping、Redis 等关键组件的健康状态。

**HTTP**: `GET /api/v1/monitoring/health`

**请求参数** `HealthCheckRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| service | string | 否 | 指定检查的子服务名（留空 = 检查全部） |

**响应** `HealthCheckResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "healthy",
  "time_now": 1736899200,
  "result": {
    "status": "healthy",
    "components": [
      {"name": "connection_pool", "status": "healthy", "message": "healthy"},
      {"name": "pumping", "status": "healthy", "message": "connected"},
      {"name": "redis", "status": "healthy", "message": "healthy"}
    ]
  }
}
```

---

### 10.2 GetServerTime - 获取服务器时间

获取 MT5 服务器当前时间及时区信息（时区信息缓存 5 分钟，服务器时间实时获取）。

**HTTP**: `GET /api/v1/monitoring/server-time`

**请求参数** `GetServerTimeRequest`: 无

**响应** `GetServerTimeResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "server_time": 1736899200,
    "timezone_offset": 3,
    "timezone_name": "EET"
  }
}
```

---

### 10.3 GetConnectionPoolStats - 获取连接池状态

获取 MT5 Manager API 连接池的使用情况。

**HTTP**: `GET /api/v1/monitoring/connection-pool-stats`

**请求参数** `GetConnectionPoolStatsRequest`: 无

**响应** `GetConnectionPoolStatsResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "pool_size": 10,
    "active": 2,
    "idle": 8,
    "timeout_count": 0,
    "avg_wait_time_ms": 1.2,
    "pending": 0
  }
}
```

---

### 10.4 GetSystemMetrics - 获取系统指标

获取 CPU、内存、连接数、订单吞吐等系统级指标。

**HTTP**: `GET /api/v1/monitoring/system-metrics`

**请求参数** `GetSystemMetricsRequest`: 无

**响应** `GetSystemMetricsResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "cpu_usage": 12.5,
    "memory_usage": 38.2,
    "active_connections": 2,
    "pending_orders": 0,
    "orders_per_second": 0.8,
    "uptime_seconds": 86400
  }
}
```

---

### 10.5 GetOnlineUsers - 获取在线用户

获取当前在线（已连接）的用户列表。

**HTTP**: `GET /api/v1/monitoring/online-users`

**请求参数** `GetOnlineUsersRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| group | string | 否 | 交易组过滤（留空 = 全部） |

**响应** `GetOnlineUsersResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "users": [
      {"login": 108289, "group": "real\\USD", "ip": "10.0.0.5", "connected_at": 1736898000}
    ],
    "total": 1
  }
}
```

---

### 10.6 GetServerInfo - 获取当前连接的服务器身份

**gRPC**: `/mt5.MT5Manager/GetServerInfo`（同时定义于 `MonitoringService`）

**HTTP**: `GET /api/v1/monitoring/server-info`，沿用现有 HTTP 认证配置。

**请求参数** `GetServerInfoRequest`: 无

复用连接池中的同一个 Manager 连接，分别调用 `NetworkServer()` 和 `NetworkAddress()`，不依赖 AdminAPI、账户查询或服务器配置枚举。每次请求重新读取，不缓存空名称，也不从连接配置或 `CommonGet().Name` 拼装结果。HTTP 路由在工作线程执行同步查询，不阻塞事件循环。

**HTTP 响应**（gRPC 使用相同的 `result` 字段）：

```json
{
  "ret_code": 0,
  "ret_msg": "Server information retrieved",
  "time_now": 1796702400,
  "result": {
    "server_name": "Broker-Trade",
    "server_address": "192.0.2.10:443"
  }
}
```

| result 字段 | 类型 | 来源与语义 |
|------|------|------|
| `server_name` | optional string | `ManagerAPI.NetworkServer()` 返回的当前平台名称 |
| `server_address` | optional string | `ManagerAPI.NetworkAddress()` 返回的当前连接地址，不是配置中的地址 |

空字符串或纯空白字符串在 Protobuf 中不设置对应字段，HTTP 显式返回 `null`；非空字符串保留 SDK 原值。两者用于识别当前连接，不构成全局唯一、永久稳定的服务器 ID。

调用失败或 SDK 返回非法类型时，`ret_code` 非零且不返回部分身份信息；超时返回 `9` 并丢弃当前连接。HTTP 错误响应的 `result` 为 `null`，遵循现有业务返回码约定。

---

## 十一、报表 API

### 11.1 GetAccountSummary - 账户汇总

获取指定组的账户数量、余额、净值、盈亏汇总统计。

**HTTP**: `GET /api/v1/reports/account-summary`

**请求参数** `GetAccountSummaryRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| group | string | 否 | 交易组过滤（留空 = 全部），如 `demo\TEST\COPY\DEV\USD` |

**响应** `GetAccountSummaryResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "total_accounts": 15234,
    "total_balance": 5230000.00,
    "total_equity": 5281500.50,
    "total_profit": 51500.50,
    "active_positions": 842
  }
}
```

---

### 11.2 GetMarketSummary - 市场持仓汇总

按品种统计客户持仓（净敞口、盈亏），用于替代原 Brokeree `/summary` 接口。

**HTTP**: `GET /api/v1/reports/market-summary`

**请求参数** `GetMarketSummaryRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| symbol | string | 否 | 品种过滤（留空 = 全部品种） |

**响应** `GetMarketSummaryResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "data": [
      {
        "symbol": "EURUSD",
        "digits": 5,
        "position_clients": 128,
        "volume_buy_clients": 65.30,
        "volume_sell_clients": 40.10,
        "volume_net": 25.20,
        "price_buy_clients": 1.08520,
        "price_sell_clients": 1.08610,
        "profit_clients": 3200.50,
        "profit_full_clients": 3150.20,
        "profit_uncovered": 800.00,
        "profit_uncovered_full": 780.00
      }
    ]
  }
}
```

---

### 11.3 GetCurrencySummary - 币种汇总

按结算币种统计账户数量与总余额。

**HTTP**: `GET /api/v1/reports/currency-summary`

**请求参数** `GetCurrencySummaryRequest`: 无

**响应** `GetCurrencySummaryResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "stats": [
      {"currency": "USD", "total_balance": 4800000.00, "account_count": 14000},
      {"currency": "EUR", "total_balance": 430000.00, "account_count": 1234}
    ]
  }
}
```

---

### 11.4 GetDailyReport - 每日报表

获取指定日期、指定组的入金/出金/盈亏/订单/成交汇总。

**HTTP**: `GET /api/v1/reports/daily-report`

**请求参数** `GetDailyReportRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| date | int64 | 否 | 日期时间戳（留空 = 今日） |
| group | string | 否 | 交易组过滤 |

**响应** `GetDailyReportResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "date": 1736812800,
    "total_deposit": 52000.00,
    "total_withdrawal": 18000.00,
    "total_profit": 12500.30,
    "total_orders": 3420,
    "total_deals": 6810
  }
}
```

---

### 11.5 GenerateReport - 生成自定义报表

按类型、时间范围异步生成报表（equity/trades/positions 等），返回报表 ID 与数据。

**HTTP**: `POST /api/v1/reports/generate`

**请求参数** `GenerateReportRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| report_type | string | **是** | 报表类型："profit_loss" / "trading_volume" |
| from_time | int64 | 否 | 起始时间戳 |
| to_time | int64 | 否 | 结束时间戳 |
| group | string | 否 | 交易组过滤 |
| login | int64 | 否 | 账户过滤 |
| format | string | 否 | 输出格式："json"/"csv"（默认 json） |

**响应** `GenerateReportResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "report_id": "rpt-20260714-daily-001",
    "data": "{...}"
  }
}
```

---

### 11.6 GetJournalLogs - 获取日志

获取服务器 Journal 日志，可按级别、时间范围过滤。

**HTTP**: `GET /api/v1/reports/journal-logs`

**请求参数** `GetJournalLogsRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| from_time | int64 | 否 | 起始时间戳 |
| to_time | int64 | 否 | 结束时间戳 |
| level | string | 否 | 日志级别："info"/"warning"/"error"/"all" |
| limit | int32 | 否 | 返回条数限制 |

**响应** `GetJournalLogsResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "entries": [
      {"time": 1736899100, "level": "info", "source": "dealer", "message": "Order 1060066 filled"}
    ]
  }
}
```

---

### 11.7 GetHistoryOrdersByTickets - 按票号批量获取历史订单

按订单票号列表批量查询历史订单详情。

**HTTP**: `GET /api/v1/query/history-orders`

**请求参数** `GetHistoryOrdersByTicketsRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| order_tickets | repeated int64 | **是** | 订单票号列表 |

**响应** `GetHistoryOrdersByTicketsResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "data": [
      {
        "order": 1060066,
        "login": 108289,
        "symbol": "EURUSD",
        "type": "BUY",
        "volume_initial_lots": 0.01,
        "state": "Filled",
        "time_setup": 1736899100,
        "time_done": 1736899105
      }
    ]
  }
}
```

---

### 11.8 GetSubscriberStats - 获取订阅者统计

获取 Pumping 订阅者队列统计（活跃流、僵尸订阅者等），用于诊断行情推送积压。

**HTTP**: `GET /api/v1/monitoring/subscriber-stats`

**请求参数** `GetSubscriberStatsRequest`: 无

**响应** `GetSubscriberStatsResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "subscriber_count": 12,
    "zombie_count": 0,
    "max_queue_size": 1000,
    "active_streams": 12,
    "pumping_connected": true,
    "subscribers": [
      {
        "subscriber_id": "ws-events-108289",
        "queue_size": 3,
        "dropped_count": 0,
        "idle_time": 0.4,
        "get_count": 15820,
        "is_zombie": false
      }
    ]
  }
}
```

---

## 十二、配置管理 API

### 12.1 GetHolidays - 获取假期列表

获取 MT5 服务器的交易假期配置，支持按年份和品种过滤。

**HTTP**: `GET /api/v1/config/holidays`

**请求参数** `GetHolidaysRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| year | int32 | 否 | 年份（`0` 或留空 = 全部；指定年份时会同时包含 `annual=true` 的每年重复假期） |
| symbol | string | 否 | 品种名称/路径/通配符过滤（如 `JPN225`、`Index\US500`、`Forex\*`） |

**响应** `GetHolidaysResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "Holidays retrieved: 1",
  "time_now": 1736899200,
  "result": {
    "holidays": [
      {
        "name": "Christmas",
        "date": 1798156800,
        "full_day": true,
        "start_time": 0,
        "end_time": 0,
        "symbols": ["Index\\US500", "Forex\\*"],
        "enabled": true,
        "annual": false,
        "date_str": "2026-12-25",
        "index": 0
      }
    ]
  }
}
```

---

### 12.2 AddHoliday - 添加假期

通过 `AdminAPI`（`MTConHoliday` / `HolidayUpdate` / `HolidayUpdateBatch`）添加一个或多个交易假期，支持多日区间自动按天展开、指定允许交易时段、品种路径/通配符过滤、启停状态及每年重复（`Year=0`）。允许同一日期为不同品种或时段配置多条假期。

**HTTP**: `POST /api/v1/config/holidays`

**请求参数** `AddHolidayRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| name | string | **是** | 假期名称（不可为纯数字，最长 128 字符） |
| start_date | string | **是** | 开始日期（`YYYY-MM-DD`；`annual=true` 时也支持 `MM-DD`） |
| end_date | string | 否 | 结束日期（留空 = 单日；跨天自动按日展开，单次最多 366 天） |
| full_day | bool | 否 | 是否全天休市（留空时按 `start_time`/`end_time` 是否均为 `0` 自动推断） |
| start_time | int64 / string | 否 | 允许交易开始时间（`WorkFrom`，距 `00:00` 分钟数 `0-1439`；HTTP 也支持 `"HH:MM"`，窗口外休市） |
| end_time | int64 / string | 否 | 允许交易结束时间（`WorkTo`，距 `00:00` 分钟数 `1-1440`；HTTP 也支持 `"HH:MM"`） |
| symbols | string[] | 否 | 生效品种路径/通配符列表（如 `["Index\\US500", "Forex\\*"]`；留空默认 `["*"]` 全品种） |
| enabled | bool | 否 | 是否启用（默认 `true`，对应 `HOLIDAY_ENABLED` / `HOLIDAY_DISABLED`） |
| annual | bool | 否 | 是否每年重复（默认 `false`；`true` 时写入 `Year=0`） |

**响应** `AddHolidayResponse`: 返回 `ret_code`、`ret_msg`、`time_now`、`created_count`。

---

### 12.3 DeleteHoliday - 删除假期

删除指定假期配置；多条同名记录优先通过 `AdminAPI.HolidayDeleteBatch` 批量删除。

**HTTP**: `DELETE /api/v1/config/holidays/{holiday_id}`

**请求参数** `DeleteHolidayRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| holiday_id | string | **是** | 假期 ID（支持 `GetHolidays` 返回的数字 `index`，或按 `name` 批量删除所有同名条目） |

**响应** `DeleteHolidayResponse`: 返回 `ret_code`、`ret_msg`、`time_now`、`deleted_count`。

---

### 12.4 GetRoutes - 获取行情路由

获取品种到行情网关（数据源）的路由配置。

**HTTP**: `GET /api/v1/config/routes`

**请求参数** `GetRoutesRequest`: 无

**响应** `GetRoutesResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "routes": [
      {"name": "EURUSD-Route", "action": "ACTION_DEALER", "type": "TYPE_REQUEST", "enabled": true}
    ]
  }
}
```

---

### 12.5 UpdateRoute - 更新路由状态

启用或禁用指定路由规则。

**HTTP**: `PUT /api/v1/config/routes`

**请求参数** `UpdateRouteRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| route_name | string | **是** | 路由规则名称 |
| enabled | bool | **是** | 是否启用 |

---

### 12.6 GetServerConfig - 获取服务器配置

获取指定分区的服务器配置（JSON 字符串形式）。

**HTTP**: `GET /api/v1/config/server-config`

**请求参数** `GetServerConfigRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| section | string | 否 | 配置分区名（留空 = 全部） |

**响应** `GetServerConfigResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "config_json": "{\"max_connections\": 50, \"enable_pumping\": true}"
  }
}
```

---

### 12.7 UpdateServerConfig - 更新服务器配置

更新指定分区的服务器配置。

**HTTP**: `PUT /api/v1/config/server-config`

**请求参数** `UpdateServerConfigRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| section | string | **是** | 配置分区名 |
| config_json | string | **是** | 配置内容（JSON 字符串） |

---

### 12.8 GetFeeders - 获取行情馈送源列表

获取行情馈送源（MT5 Feeder）的连接状态。

**HTTP**: `GET /api/v1/config/feeders`

**请求参数** `GetFeedersRequest`: 无

**响应** `GetFeedersResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "OK",
  "time_now": 1736899200,
  "result": {
    "feeders": [
      {"name": "oneZero", "module": "FIX", "server": "fix.onezero.com:9880", "connected": true}
    ]
  }
}
```

---

## 十三、批量交易与跟单 API

### 13.1 BatchSendOrders - 批量下单

批量发送多个订单请求，逐单独立执行并返回各自结果。

**HTTP**: `POST /api/v1/batch-trade/orders`

**请求参数** `BatchSendOrdersRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| orders | repeated SendOrderRequest | **是** | 订单请求列表（字段同 4.1 SendOrder） |

**响应** `BatchSendOrdersResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "results": [
      {"order_ticket": 1060066, "deal_ticket": 550013, "success": true, "error": ""},
      {"order_ticket": 0, "deal_ticket": 0, "success": false, "error": "invalid symbol: NOSUCHSYM"}
    ]
  }
}
```

---

### 13.2 BatchClosePositions - 批量平仓

批量关闭多个持仓，逐个独立执行并返回各自结果。

**HTTP**: `POST /api/v1/batch-trade/positions/close`

**请求参数** `BatchClosePositionsRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| login | int64 | **是** | 登录 ID |
| position_tickets | repeated int64 | **是** | 持仓票号列表 |
| volume_lots | double | 否 | 每个持仓的平仓手数（0 = 全部平仓） |

**响应** `BatchClosePositionsResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "results": [
      {"position_ticket": 1060066, "deal_ticket": 550014, "success": true, "error": "", "profit": 10.00, "profit_confirmed": true}
    ]
  }
}
```

---

### 13.3 BatchCancelOrders - 批量撤销挂单

批量撤销多个挂单，逐个独立执行并返回各自结果。

**HTTP**: `DELETE /api/v1/batch-trade/orders`

**请求参数** `BatchCancelOrdersRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| login | int64 | 否 | 登录 ID |
| order_tickets | repeated int64 | **是** | 挂单票号列表 |

**响应** `BatchCancelOrdersResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "results": [
      {"order_ticket": 1060067, "success": false, "error": "order not found"}
    ]
  }
}
```

---

### 13.4 CopyTrade - 跟单

将主账户的一个持仓复制到多个跟随账户（同向或反向），手数按倍数或固定 `fixed_volume_lots`。

**HTTP**: `POST /api/v1/batch-trade/copy-trade`（请求体字段与 gRPC 一致）

**请求参数** `CopyTradeRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| master_login | int64 | **是** | 主账户登录 ID |
| follower_logins | repeated int64 | **是** | 跟随账户登录 ID 列表 |
| master_position_ticket | int64 | **是** | 主账户持仓票号（跟单目标持仓） |
| symbol | string | 否 | 交易品种（留空则从主持仓获取） |
| volume_multiplier | double | 否 | 跟单倍数（默认 1.0） |
| fixed_volume_lots | double | 否 | 固定跟单手数；>0 时优先于 `volume_multiplier` |
| direction | string | 否 | 跟单方向："same"（同向，默认）或 "reverse"（反向） |

**响应** `CopyTradeResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "results": [
      {"follower_login": 108290, "order_ticket": 1060070, "success": true, "error": ""}
    ]
  }
}
```

---

### 13.5 CopyClose - 跟随平仓

带单者平仓后，将各跟随账户上对应的跟单持仓平掉。对应关系由开仓时写入
跟随单的 comment（`copy:{master_login}:{master_position_ticket}`）建立。

**gRPC**: `CopyClose(CopyCloseRequest) returns (CopyTradeResponse)`
**HTTP**: `POST /api/v1/batch-trade/copy-close`

**请求参数** `CopyCloseRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| master_login | int64 | **是** | 主账户登录 ID |
| follower_logins | repeated int64 | **是** | 跟随账户登录 ID 列表 |
| master_position_ticket | int64 | **是** | 开仓跟单时的主仓 ticket |
| volume_lots | double | 否 | >0 部分平仓手数；0（默认）全平 |

**响应**: 同 `CopyTradeResponse`，`results[].order_ticket` 为平仓订单号；
某跟随账户找不到对应持仓时该项 `success=false`。

---

## 十四、品种与分组管理 API

### 14.1 UpdateSpread - 更新点差配置

更新指定品种的点差（普通/结算价）配置。

**HTTP**: `PUT /api/v1/admin/spreads`

**请求参数** `UpdateSpreadRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| symbol | string | **是** | 品种名称 |
| spread | int32 | 否 | 点差（点数） |
| spread_balance | int32 | 否 | 结算点差（点数） |

---

### 14.2 GetSpreadConfig - 获取点差配置

获取品种的点差配置列表。

**HTTP**: `GET /api/v1/admin/spreads`

**请求参数** `GetSpreadConfigRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| symbol | string | 否 | 品种名称过滤（留空 = 全部） |

**响应** `GetSpreadConfigResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "spreads": [
      {"symbol": "EURUSD", "spread": 10, "spread_balance": 10}
    ]
  }
}
```

---

### 14.3 GetAllGroups - 获取所有交易组

获取所有交易组的配置（含保证金规则、点差调整、品种列表）。

**HTTP**: `GET /api/v1/query/groups`

**请求参数** `GetAllGroupsRequest`: 无

**响应** `GetAllGroupsResponse`:

```json
{
  "ret_code": 0,
  "ret_msg": "success",
  "time_now": 1736899200,
  "result": {
    "data": [
      {
        "group": "real\\USD",
        "currency": "USD",
        "company": "Broker Ltd",
        "margin_call": 100,
        "margin_stopout": 50,
        "margin_mode": 0,
        "trade_flags": 1,
        "currency_digits": 2,
        "symbols": [
          {"path": "*", "spread_diff": 0, "spread_diff_balance": 0}
        ]
      }
    ]
  }
}
```

---

## 十五、WebSocket / 推送流 API

以下方法为 gRPC server-streaming 接口，客户端发起一次请求后持续接收服务端推送的事件流；每个方法在 HTTP 层都有对应的 WebSocket 端点（`server/http_routers/ws.py`），鉴权方式与连接参数详见网关文档。

### 15.1 StreamEvents - 通用事件流

推送 Pumping 模式下的原始事件（tick/order.add/position.update 等），可按事件类型和品种过滤。对应 WebSocket: `ws://.../api/v1/ws/events`。

**gRPC**: StreamEvents (server-streaming)
**WS**: `ws://<host>/api/v1/ws/events`

**请求参数** `StreamEventsRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| event_types | repeated string | 否 | 过滤事件类型（如 "tick", "order.add"），留空 = 全部 |
| symbols | repeated string | 否 | 过滤品种，留空 = 全部 |

**推送消息示例** `PumpingEvent`:

```json
{
  "event_id": "evt-9f3a1c",
  "event_type": "order.add",
  "timestamp": 1736899200,
  "data_json": "{\"order\":1060066,\"login\":108289,\"symbol\":\"EURUSD\"}"
}
```

---

### 15.2 SubscribeOrderNotifications - 订单通知流

推送订单创建/更新/删除/成交事件，可按 login 过滤。对应 WebSocket: `ws://.../api/v1/ws/orders`。

**gRPC**: SubscribeOrderNotifications (server-streaming)
**WS**: `ws://<host>/api/v1/ws/orders`

**请求参数** `SubscribeOrderNotificationsRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| login | int64 | 否 | 登录 ID 过滤（0 = 全部用户） |

**推送消息示例** `OrderNotification`:

```json
{
  "notification_type": "ORDER_ADD",
  "timestamp": 1736899200,
  "order_ticket": 1060066,
  "login": 108289,
  "symbol": "EURUSD",
  "message": "order.add: EURUSD",
  "order": {"order": 1060066, "login": 108289, "symbol": "EURUSD", "type": "OP_BUY_LIMIT", "state": "ORDER_STATE_PLACED"}
}
```

---

### 15.3 SubscribeDealNotifications - 成交通知流

推送新增成交（deal）事件，可按 login 过滤。对应 WebSocket: `ws://.../api/v1/ws/deals`。

**gRPC**: SubscribeDealNotifications (server-streaming)
**WS**: `ws://<host>/api/v1/ws/deals`

**请求参数** `SubscribeDealNotificationsRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| login | int64 | 否 | 登录 ID 过滤（0 = 全部用户） |

**推送消息示例** `DealNotification`:

```json
{
  "notification_type": "DEAL_ADD",
  "timestamp": 1736899200,
  "deal_ticket": 123457,
  "order_ticket": 1060067,
  "login": 108289,
  "symbol": "EURUSD",
  "message": "deal.add: EURUSD",
  "deal": {"deal": 123457, "order": 1060067, "login": 108289, "symbol": "EURUSD", "action": "SELL", "entry": "OUT"}
}
```

---

### 15.4 SubscribePositionNotifications - 持仓通知流

推送持仓开仓/更新/平仓事件，可按 login 过滤。对应 WebSocket: `ws://.../api/v1/ws/positions`。

**gRPC**: SubscribePositionNotifications (server-streaming)
**WS**: `ws://<host>/api/v1/ws/positions`

**请求参数** `SubscribePositionNotificationsRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| login | int64 | 否 | 登录 ID 过滤（0 = 全部用户） |

**推送消息示例** `PositionNotification`:

```json
{
  "notification_type": "POSITION_UPDATE",
  "timestamp": 1736899200,
  "position_ticket": 1060066,
  "login": 108289,
  "symbol": "EURUSD",
  "message": "position.update: EURUSD",
  "position": {"position": 1060066, "login": 108289, "symbol": "EURUSD", "action": "POSITION_BUY", "profit": 10.00}
}
```

---

### 15.5 SubscribeMarginCallNotifications - 追保/强平通知流

推送追加保证金预警（MARGIN_CALL）和强制平仓（STOP_OUT）事件，可按 login 过滤。对应 WebSocket: `ws://.../api/v1/ws/margin-calls`。

**gRPC**: SubscribeMarginCallNotifications (server-streaming)
**WS**: `ws://<host>/api/v1/ws/margin-calls`

**请求参数** `SubscribeMarginCallNotificationsRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| login | int64 | 否 | 登录 ID 过滤（0 = 全部用户） |

**推送消息示例** `MarginCallNotification`:

```json
{
  "notification_type": "MARGIN_CALL",
  "timestamp": 1736899200,
  "login": 108289,
  "margin_level": 95.50,
  "equity": 950.00,
  "margin": 995.00,
  "margin_free": -45.00,
  "message": "margin.call: margin_level=95.5%",
  "data_json": "{}"
}
```

---

### 15.6 SubscribeUserNotifications - 用户变更通知流

推送用户创建/修改/删除事件（`USER_ADD`、`USER_UPDATE`、`USER_DELETE`），可按事件类型过滤。对应 WebSocket: `ws://.../api/v1/ws/users`。

**gRPC**: SubscribeUserNotifications (server-streaming)
**WS**: `ws://<host>/api/v1/ws/users`

**请求参数** `SubscribeUserNotificationsRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| event_types | repeated string | 否 | 过滤事件类型："user.add"/"user.update"/"user.delete"，留空 = 全部 |

**推送消息示例** `UserNotification`:

```json
{
  "notification_type": "USER_UPDATE",
  "timestamp": 1736899200,
  "event_type": "user.update",
  "message": "user.update: {...}",
  "data_json": "{\"login\":108289}"
}
```

---

### 15.7 SubscribeQuotes - 行情推送流

推送指定品种（或全部品种）的最新报价，服务端持续下发。对应 WebSocket: `ws://.../api/v1/ws/quotes`。

**gRPC**: SubscribeQuotes (server-streaming)
**WS**: `ws://<host>/api/v1/ws/quotes`

**请求参数** `SubscribeQuotesRequest`:

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| symbols | repeated string | 否 | 订阅品种列表，留空 = 全部品种 |

**推送消息示例** `QuoteNotification`:

```json
{
  "timestamp": 1736899200,
  "quotes": [
    {"symbol": "EURUSD", "bid": 1.08550, "ask": 1.08560, "last": 1.08555, "volume": 100, "time": 1736899200}
  ],
  "message": ""
}
```

---

## 附录

### A. 数据结构定义

#### MTOrder

```protobuf
message MTOrder {
    int64 order = 1;           // 订单 ID
    int64 login = 2;           // 用户 ID
    string symbol = 3;         // 交易品种
    string type = 4;           // 订单类型
    double volume_initial_lots = 5;  // 初始手数
    double volume_current_lots = 6;  // 当前手数
    double price_order = 7;    // 下单价格
    double price_current = 9;  // 当前价格
    double price_sl = 10;      // 止损价
    double price_tp = 11;      // 止盈价
    int64 time_setup = 12;     // 下单时间
    int64 time_done = 14;      // 完成时间
    string state = 15;         // 状态
    string comment = 16;       // 备注
}
```

#### MTPosition

```protobuf
message MTPosition {
    int64 position = 29;       // 持仓 ID
    int64 login = 2;           // 用户 ID
    string symbol = 3;         // 交易品种
    string action = 4;         // 方向 (POSITION_BUY/POSITION_SELL)
    double volume_lots = 34;   // 手数
    double price_open = 10;    // 开仓价
    double price_current = 11; // 当前价
    double price_sl = 12;      // 止损价
    double price_tp = 13;      // 止盈价
    double profit = 15;        // 盈亏
    double storage = 16;       // 隔夜利息
    int64 time_create = 8;     // 开仓时间
}
```

#### MTDeal

```protobuf
message MTDeal {
    int64 deal = 1;            // 成交 ID
    int64 order = 2;           // 订单 ID
    int64 login = 3;           // 用户 ID
    string symbol = 4;         // 交易品种
    int64 time = 5;            // 成交时间
    string action = 7;         // 动作 (BUY/SELL/BALANCE/CREDIT)
    string entry = 8;          // 类型 (IN/OUT/INOUT)
    double volume = 9;         // 成交量
    double price = 10;         // 成交价
    double profit = 11;        // 盈亏
    double commission = 13;    // 手续费
    double storage = 12;       // 隔夜利息
}
```

---

### B. Go 客户端使用示例

```go
import (
    pb "decodefx-api/api/mt5-manager"
    "google.golang.org/grpc"
)

// 连接
conn, _ := grpc.Dial("127.0.0.1:9001", grpc.WithInsecure())
client := pb.NewMT5ManagerClient(conn)

// 下单
resp, err := client.SendOrder(ctx, &pb.SendOrderRequest{
    Login:   108289,
    Symbol:  "EURUSD",
    Volume:  0.01,
    Type:    "BUY",
    Comment: "API Order",
})

// 查询持仓
positions, _ := client.GetPositions(ctx, &pb.GetPositionsRequest{
    Login: 108289,
})

// 平仓
closeResp, _ := client.ClosePosition(ctx, &pb.ClosePositionRequest{
    Login:    108289,
    Position: 1060066,
    Volume:   0,  // 全部平仓
})
```
