# python-mt5-connect — MT5 Manager API Python 实现

> 官方文档: https://support.metaquotes.net/en/docs/mt5/api/managerapi_python  
> PyPI 包: https://pypi.org/project/MT5Manager/

MetaTrader 5 Manager API 包含适用于 Python 语言的官方实现。[MT5Manager 包](https://pypi.org/project/MT5Manager/) 将 Manager API 库的灵活性、强大性和速度与 Python 的简单性相结合，支持将数据传输到机器学习模型并快速实现平台管理脚本。

---

## 目录

1. [安装与准备](#安装与准备)
2. [基本使用示例](#基本使用示例)
3. [API 对应关系](#与原生-manager-api-的对应关系)
4. [数据格式: NumPy 和 CSV](#numpy-数组和-csv-格式)
5. [事件订阅](#事件订阅)
6. [错误处理](#错误处理)
7. [实战示例](#实战示例)
8. [Manager Interface 功能分类](#manager-interface-功能分类)
9. [返回码参考](#返回码参考)
10. [相关链接](#相关链接)

---

## 安装与准备

### 安装

```bash
pip install MT5Manager
```

安装输出示例：
```
Collecting MT5Manager
  Obtaining dependency information for MT5Manager from https://files.pythonhosted.org/packages/.../MT5Manager-5.0.3906-cp310-cp310-win_amd64.whl.metadata
  Downloading MT5Manager-5.0.3906-cp310-cp310-win_amd64.whl.metadata (2.1 kB)
Collecting numpy>=1.7 (from MT5Manager)
  Downloading numpy-1.25.2-cp310-cp310-win_amd64.whl.metadata (5.7 kB)
Using cached MT5Manager-5.0.3906-cp310-cp310-win_amd64.whl (3.8 MB)
Using cached numpy-1.25.2-cp310-cp310-win_amd64.whl (15.6 MB)
Installing collected packages: numpy, MT5Manager
Successfully installed MT5Manager-5.0.3906 numpy-1.25.2
```

### 准备工作

由于此包提供原生 Manager API 的功能，需要执行以下准备步骤：

1. **获取 Manager API 授权** - 需要有效的 MT5 Manager 账户
2. **确保网络连接** - 可连接到 MT5 服务器 (通常是 443 端口)
3. **Manager 权限** - 账户必须有 `RIGHT_MANAGER` 权限 (Connect using MetaTrader 5 Manager)

> ⚠️ 完整准备步骤详见 [官方文档](https://support.metaquotes.net/en/docs/mt5/api/managerapi_preparing)

---

## 基本使用示例

获取管理员列表并显示数量：

```python
# 导入库
import MT5Manager

# 创建管理器接口
manager = MT5Manager.ManagerAPI()

# 连接服务器
if manager.Connect("192.168.1.100:443", 1001, "1234Qwe!", 
                    MT5Manager.ManagerAPI.EnPumpModes.PUMP_MODE_USERS, 120000):
    # 获取服务器上的管理员列表
    managers = manager.UserGetByGroup("managers\\*")
    # 检查获取的列表
    if managers is not False:
        print(f"There are {len(managers)} managers on server")
    else:
        # 获取列表失败
        print(f"Failed to get manager list: {MT5Manager.LastError()}")
    # 断开服务器连接
    manager.Disconnect()
else:
    # 连接服务器失败
    print(f"Failed to connect to server: {MT5Manager.LastError()}")
```

### Connect 参数说明

```python
manager.Connect(server, login, password, pump_mode, timeout)
```

| 参数 | 类型 | 说明 |
|------|------|------|
| server | str | 服务器地址和端口，如 "192.168.1.100:443" |
| login | int | Manager 登录账号 |
| password | str | Manager 密码 |
| pump_mode | EnPumpModes | Pump 模式标志 |
| timeout | int | 超时时间 (毫秒) |

### Pump 模式 (EnPumpModes)

Pump 模式决定连接后自动同步哪些服务器数据到本地。启用 Pump 后可通过 Get/Next 方法快速访问本地数据库，禁用时需用 Request 方法从服务器获取。

> ⚠️ **注意**: 启用订单和持仓的 Pump 会自动启用用户、组和品种的 Pump。Pump 模式不影响 Request 方法。

**常用 Pump 模式:**

```python
MT5Manager.ManagerAPI.EnPumpModes.PUMP_MODE_USERS      # 用户数据
MT5Manager.ManagerAPI.EnPumpModes.PUMP_MODE_ORDERS    # 订单数据
MT5Manager.ManagerAPI.EnPumpModes.PUMP_MODE_POSITIONS # 持仓数据
MT5Manager.ManagerAPI.EnPumpModes.PUMP_MODE_SYMBOLS   # 品种数据
```

**完整 Pump 模式列表:**

| 常量 | 值 | 说明 |
|------|-----|------|
| PUMP_MODE_USERS | 0x00000001 | 用户数据推送 |
| PUMP_MODE_ACTIVITY | 0x00000002 | 用户在线活动推送 |
| PUMP_MODE_MAIL | 0x00000004 | 邮件推送 |
| PUMP_MODE_ORDERS | 0x00000008 | 订单推送 |
| PUMP_MODE_NEWS | 0x00000020 | 新闻推送 |
| PUMP_MODE_POSITIONS | 0x00000080 | 持仓推送 |
| PUMP_MODE_GROUPS | 0x00000100 | 用户组配置推送 |
| PUMP_MODE_SYMBOLS | 0x00000200 | 品种配置推送 |
| PUMP_MODE_HOLIDAYS | 0x00000800 | 节假日配置推送 |
| PUMP_MODE_TIME | 0x00001000 | 时间配置推送 |
| PUMP_MODE_GATEWAYS | 0x00002000 | 网关配置推送 |
| PUMP_MODE_REQUESTS | 0x00004000 | 请求队列推送 (Supervisor 模式需要) |
| PUMP_MODE_PLUGINS | 0x00008000 | 插件配置推送 |
| PUMP_MODE_CLIENTS | 0x00010000 | 客户端推送 |
| PUMP_MODE_SUBSCRIPTIONS | 0x00020000 | 订阅配置推送 |
| PUMP_MODE_FULL | 0xffffffff | 推送所有数据 |

**组合多个 Pump 模式:**

```python
# 同时订阅用户、订单和持仓
pump_mode = (MT5Manager.ManagerAPI.EnPumpModes.PUMP_MODE_USERS |
             MT5Manager.ManagerAPI.EnPumpModes.PUMP_MODE_ORDERS |
             MT5Manager.ManagerAPI.EnPumpModes.PUMP_MODE_POSITIONS)

manager.Connect("192.168.1.100:443", 1001, "password", pump_mode, 120000)

# 订阅所有数据
manager.Connect("192.168.1.100:443", 1001, "password", 
                MT5Manager.ManagerAPI.EnPumpModes.PUMP_MODE_FULL, 120000)
```

### 指定数据目录

默认情况下 Manager API 在启动目录存储数据。如需并行运行多个脚本避免本地数据库访问冲突，可在创建 ManagerAPI 时指定独立的数据目录：

```python
# 创建管理器接口并指定数据目录
manager = MT5Manager.ManagerAPI("C:\\API\\DataFolder1")

# 另一个脚本使用不同目录
manager2 = MT5Manager.ManagerAPI("C:\\API\\DataFolder2")
```

> ⚠️ 并行运行多个脚本时，每个脚本必须使用独立的数据目录，否则会发生本地数据库访问冲突。

---

## 与原生 Manager API 的对应关系

### 主要类对应

| 原生 API (C++) | Python MT5Manager |
|----------------|-------------------|
| IMTManagerAPI | ManagerAPI |
| IMTAdminAPI | AdminAPI |
| IMTUser | MTUser |
| IMTPosition | MTPosition |
| IMTOrder | MTOrder |
| IMTDeal | MTDeal |
| IMTConSymbol | MTConSymbol |
| IMTConGroup | MTConGroup |

### 枚举使用

枚举在 MT5Manager 中作为 IntFlag 类的子类创建，支持比较和位操作：

```python
# 原生: IMTManagerAPI::EnPumpModes
# Python: ManagerAPI.EnPumpModes
MT5Manager.ManagerAPI.EnPumpModes.PUMP_MODE_USERS

# 组合多个 Pump 模式
pump_mode = (MT5Manager.ManagerAPI.EnPumpModes.PUMP_MODE_USERS | 
             MT5Manager.ManagerAPI.EnPumpModes.PUMP_MODE_POSITIONS)
```

### 返回值差异

Python 版本使用返回值而非引用传递（与 C++ 不同）：

```python
# 成功返回对象，失败返回 False
user = manager.UserGet(1400)
if user is False:
    print(f"Failed to get user: {MT5Manager.LastError()}")
else:
    print(user)
```

### 属性读写

对象属性直接对应原生 API 的 getter/setter 方法：

```python
user = manager.UserGet(1400)
print(user.Name)        # 读取 Name 字段
print(user.Login)       # 读取 Login 字段
print(user.Group)       # 读取 Group 字段
print(user.Balance)     # 读取余额
user.Name = "Alisa"     # 写入 Name 字段
```

### 对象创建

创建对象时必须指定 manager 实例：

```python
manager = MT5Manager.ManagerAPI()
user = MT5Manager.MTUser(manager)  # ✅ 正确
user.Name = "Alisa"

# ❌ 错误示例 - 不指定 manager
user = MT5Manager.MTUser()  # !!! 错误，无法使用
```

---

## NumPy 数组和 CSV 格式

MT5Manager 模块支持三种数据格式：对象列表、NumPy 数组、CSV 字符串。

### 对象列表格式 (默认)

```python
managers = manager.UserGetByGroup("managers\\*")
print(managers[0])  # <MT5Manager.MTUser object at 0x00000295675F9530>
print(managers[0].Name)  # 访问属性
```

### NumPy 数组格式 (后缀 NumPy)

```python
managers = manager.UserGetByGroupNumPy("managers\\*")
print(managers[0])
# (1130, b'managers\\administrators', 0, 16385, 1675247009, 1693568566, 
#  b'192.168.1.100', b'Jasmine Robert Garrison', ...)
```

NumPy 数组可以直接传递给机器学习模型和数据处理库。

### CSV 格式 (后缀 CSV)

```python
managers = manager.UserGetByGroupCSV("managers\\*")
print(managers)
# 字段以 tab 分隔，记录以换行符分隔
# 1130\tmanagers\administrators\t0\t16385\t...
```

### 指定字段

NumPy 和 CSV 格式支持指定返回字段：

```python
# 只获取 Login, Name, Group 字段
managers = manager.UserGetByGroupNumPy("managers\\*", "Login,Name,Group")
print(managers[0])
# (1130, b'Jasmine Robert Garrison', b'managers\\administrators')
```

---

## 事件订阅

### 订阅模式

订阅事件需要：
1. 创建包含回调方法的 Sink 类
2. 调用 Subscribe 方法注册
3. 使用支持 Pump 的模式连接服务器
4. 完成后调用 Unsubscribe 取消订阅

### 用户删除事件示例

```python
class UserSink:
    def OnUserDelete(self, user) -> None:
        print(f"User with login: {user.Login} was deleted")

user_sink = UserSink()
if not manager.UserSubscribe(user_sink):
    print(f"Failed: {MT5Manager.LastError()}")
```

### 可用的事件接口

| Sink 类 | 事件方法 |
|---------|----------|
| IMTUserSink | OnUserAdd, OnUserUpdate, OnUserDelete, OnUserClean |
| IMTPositionSink | OnPositionAdd, OnPositionUpdate, OnPositionDelete |
| IMTOrderSink | OnOrderAdd, OnOrderUpdate, OnOrderDelete |
| IMTDealSink | OnDealAdd |
| IMTTickSink | OnTick, OnTickStat |

> ⚠️ **重要**: 事件回调在网络线程中调用，禁止在回调中调用发送命令到服务器的方法 (*Request, *Update, *Delete, *Send 等)，只能使用本地数据方法 (*Get, *Next, *Total 等)。

---

## 错误处理

MT5Manager 模块不生成异常，使用 `False` 或 `None` 表示错误：

```python
error = MT5Manager.LastError()
# 返回元组: (MT5Manager错误码, 原生API错误码, 错误描述)
# 例如: (-1, <EnMTAPIRetcode.MT_RET_ERR_NETWORK: 7>, 'Network error')
```

### 错误检查模式

```python
result = manager.UserGet(login)
if result is False:
    error_code, api_code, description = MT5Manager.LastError()
    print(f"Error: {description} (code: {api_code})")
```

---

## 实战示例

### 1. 添加和更新用户

```python
import MT5Manager

manager = MT5Manager.ManagerAPI()

if manager.Connect("192.168.1.100:443", 1002, "1Ar#pqkj", 0):
    # 创建用户
    user = MT5Manager.MTUser(manager)
    user.Group = "demo\\example"
    user.Leverage = 100
    user.FirstName = "John"
    user.LastName = "Smith"
    
    # 添加用户到服务器
    if not manager.UserAdd(user, "1Ar#pqkj", "1Ar#pqkj"):
        error = MT5Manager.LastError()
        if error[1] == MT5Manager.EnMTAPIRetcode.MT_RET_USR_LOGIN_EXHAUSTED:
            print("No free logins on server")
        elif error[1] == MT5Manager.EnMTAPIRetcode.MT_RET_USR_LOGIN_EXIST:
            print("User with same login already exists")
    else:
        print(f"User {user.Login} was added")
        
        # 入金操作
        deal_id = manager.DealerBalance(user.Login, 100., 
                    MT5Manager.MTDeal.EnDealAction.DEAL_BALANCE, "Start deposit")
        if deal_id is not False:
            print("Balance operation succeeded")
            
            # 更新用户权限
            user.Rights = (MT5Manager.MTUser.EnUsersRights.USER_RIGHT_ENABLED |
                          MT5Manager.MTUser.EnUsersRights.USER_RIGHT_PASSWORD |
                          MT5Manager.MTUser.EnUsersRights.USER_RIGHT_EXPERT)
            manager.UserUpdate(user)
            
            # 修改密码
            manager.UserPasswordChange(
                MT5Manager.MTUser.EnUsersPasswords.USER_PASS_MAIN,
                user.Login, "2Ar#pqkj")
    
    manager.Disconnect()
```

### 2. 请求用户交易历史

```python
import MT5Manager
import datetime

manager = MT5Manager.ManagerAPI()

if manager.Connect("192.168.1.100:443", 1002, "1Ar#pqkj", 0):
    # 设置时间范围
    date_to = datetime.datetime.now()
    date_from = date_to - datetime.timedelta(days=100)
    
    # 请求交易历史
    deals = manager.DealRequest(1065, date_from, date_to)
    if deals is not False:
        print(f"Got {len(deals)} deals")
        for deal in deals:
            if deal.Action == MT5Manager.MTDeal.EnDealAction.DEAL_BALANCE:
                print(deal.Print())
    else:
        print(f"Failed to request deals: {MT5Manager.LastError()}")
    
    manager.Disconnect()
```

**输出示例:**
```
Got 125 deals
#86 balance 100.00 [Deposit]
#92 balance -100.00 [Withdrawal]
#111 balance 10.00 [Deposit]
#115 balance -9.72 [Withdrawal]
#116 balance 1.00 [Deposit]
#119 balance 100.00 [Deposit]
```

### 3. 订阅持仓变化

```python
import MT5Manager
import time

class PositionSink:
    def OnPositionAdd(self, position):
        print(f"Position added: {position.Print()}")
    
    def OnPositionUpdate(self, position):
        print(f"Position updated: {position.Print()}")
    
    def OnPositionDelete(self, position):
        print(f"Position deleted: {position.Print()}")

manager = MT5Manager.ManagerAPI()
sink = PositionSink()

# 订阅持仓变化
if not manager.PositionSubscribe(sink):
    print(f"Failed to subscribe: {MT5Manager.LastError()}")
else:
    # 使用 PUMP_MODE_POSITIONS 模式连接
    if manager.Connect("192.168.1.100:443", 1002, "1Ar#pqkj",
                       MT5Manager.ManagerAPI.EnPumpModes.PUMP_MODE_POSITIONS, 300000):
        print("Connected to server")
        
        # 监控 60 秒
        for s in range(6):
            time.sleep(10)
            print(".")
        
        manager.Disconnect()
    else:
        print(f"Failed to connect: {MT5Manager.LastError()}")
    
    # 取消订阅
    manager.PositionUnsubscribe(sink)
```

**输出示例:**
```
Connected to server
Position added: #13111682 sell 0.0019 EURUSD 1.06567
Position updated: #13111682 sell 0.0019 EURUSD 1.06567
Position added: #13111684 buy 0.0019 EURUSD 1.06563
.
Position updated: #13111684 buy 0.0038 EURUSD 1.065635
.
.
```

### 4. 接收实时行情 Tick

```python
import MT5Manager
import time
import datetime

class TickSink:
    def OnTick(self, symbol, tick: MT5Manager.MTTickShort):
        print(f"tick: {symbol} \t {tick.bid:.5f} \t {tick.ask:.5f}")
    
    def OnTickStat(self, stat: MT5Manager.MTTickStat):
        print(f"stat: {datetime.datetime.fromtimestamp(stat.datetime)} \t "
              f"{stat.bid_high} \t {stat.bid_low} \t {stat.ask_high} \t {stat.ask_low}")

manager = MT5Manager.ManagerAPI()
sink = TickSink()

# 订阅行情
if not manager.TickSubscribe(sink):
    print(f"Failed to subscribe: {MT5Manager.LastError()}")
else:
    # 使用 PUMP_MODE_SYMBOLS 模式连接
    if manager.Connect("192.168.1.100:443", 1002, "1Ar#pqkj",
                       MT5Manager.ManagerAPI.EnPumpModes.PUMP_MODE_SYMBOLS):
        print("Connected to server")
        
        # ⚠️ 重要: 必须使用 SelectedAdd 添加品种才能接收该品种的 Tick 数据
        # 不调用 SelectedAdd 将无法收到任何行情推送
        if not manager.SelectedAdd("EURUSD"):
            print(f"Failed to select symbol: {MT5Manager.LastError()}")
        
        # 等待 60 秒接收数据
        time.sleep(60)
        manager.Disconnect()
    else:
        print(f"Failed to connect: {MT5Manager.LastError()}")
    
    manager.TickUnsubscribe(sink)
```

**输出示例:**
```
Connected to server
stat: 2023-09-22 12:55:06    1.0668     1.06149    1.0668     1.0615
tick: EURUSD     1.06484     1.06484
tick: EURUSD     1.06483     1.06483
tick: EURUSD     1.06484     1.06485
```

### 5. 获取所有用户列表

```python
import MT5Manager

manager = MT5Manager.ManagerAPI()

if manager.Connect("192.168.1.100:443", 1002, "password", 0):
    # 获取所有用户 (使用通配符)
    users = manager.UserGetByGroup("*")
    if users is not False:
        print(f"Total users: {len(users)}")
        for user in users[:10]:  # 只显示前10个
            print(f"Login: {user.Login}, Name: {user.Name}, Group: {user.Group}, Balance: {user.Balance}")
    
    manager.Disconnect()
```

### 6. 获取在线用户

```python
import MT5Manager

manager = MT5Manager.ManagerAPI()

if manager.Connect("192.168.1.100:443", 1002, "password", 
                   MT5Manager.ManagerAPI.EnPumpModes.PUMP_MODE_USERS):
    # 获取在线连接总数
    total = manager.OnlineTotal()
    print(f"Online connections: {total}")
    
    # 遍历在线用户
    for i in range(total):
        online = manager.OnlineNext(i)
        if online is not False:
            print(f"Login: {online.Login}, IP: {online.IP}")
    
    manager.Disconnect()
```

---

## Manager Interface 功能分类

IMTManagerAPI 接口按功能分为以下几类：

| 分类 | 说明 | 常用方法 |
|------|------|----------|
| **Common Functions** | 通用功能 | Version, Release |
| **Connection** | 服务器连接 | Connect, Disconnect, IsConnected |
| **Configuration** | 配置数据库 | SymbolGet, GroupGet, TimeGet |
| **Selected Symbols** | 选中品种 | SelectedAdd, SelectedDelete, SelectedTotal |
| **Clients** | 客户管理 | ClientGet, ClientAdd, ClientUpdate |
| **Users** | 用户管理 | UserGet, UserAdd, UserUpdate, UserDelete, UserGetByGroup |
| **Online Connections** | 在线连接 | OnlineTotal, OnlineNext, OnlineGet |
| **Trade Databases** | 交易数据库 | PositionGet, OrderGet, DealGet, DealRequest |
| **History Data** | 历史数据 | ChartRequest, ChartAdd |
| **Tick Data** | Tick 数据 | TickRequest, TickAdd |
| **Mail Database** | 邮件数据库 | MailSend, MailRequest |
| **News Database** | 新闻数据库 | NewsGet, NewsTotal |
| **Trade Activity** | 交易操作 | DealerBalance, DealerCharge |
| **Depth of Market** | 市场深度 | BookGet, BookSubscribe |
| **Summary Positions** | 汇总持仓 | SummaryGet, SummaryGetBySymbol |
| **Exposure** | 风险敞口 | ExposureGet |
| **Daily Reports** | 日报表 | DailyGet, DailyRequest |
| **Subscriptions** | 事件订阅 | UserSubscribe, PositionSubscribe, TickSubscribe |
| **Geo Services** | 地理服务 | GeoResolve, GeoResolveBatch |

---

## 返回码参考

### 常见错误码 (2-999)

| 常量 | 值 | 说明 |
|------|-----|------|
| MT_RET_OK | 0 | 成功 |
| MT_RET_OK_NONE | 1 | 成功，无数据 |
| MT_RET_ERROR | 2 | 通用错误 |
| MT_RET_ERR_PARAMS | 3 | 无效参数 |
| MT_RET_ERR_DATA | 4 | 无效数据 |
| MT_RET_ERR_DISK | 5 | 磁盘错误 |
| MT_RET_ERR_MEM | 6 | 内存错误 |
| MT_RET_ERR_NETWORK | 7 | 网络错误 |
| MT_RET_ERR_PERMISSIONS | 8 | 权限不足 |
| MT_RET_ERR_TIMEOUT | 9 | 超时 |
| MT_RET_ERR_CONNECTION | 10 | 无连接 |
| MT_RET_ERR_NOSERVICE | 11 | 服务不可用 |
| MT_RET_ERR_FREQUENT | 12 | 请求过于频繁 |
| MT_RET_ERR_NOTFOUND | 13 | 未找到 |
| MT_RET_ERR_PARTIAL | 14 | 部分错误 |
| MT_RET_ERR_SHUTDOWN | 15 | 服务器关闭中 |
| MT_RET_ERR_CANCEL | 16 | 操作已取消 |
| MT_RET_ERR_DUPLICATE | 17 | 重复数据 |

### 认证错误码 (1000-1999)

| 常量 | 值 | 说明 |
|------|-----|------|
| MT_RET_AUTH_CLIENT_INVALID | 1000 | 终端类型无效 |
| MT_RET_AUTH_ACCOUNT_INVALID | 1001 | 账户无效 |
| MT_RET_AUTH_ACCOUNT_DISABLED | 1002 | 账户已禁用 |
| MT_RET_AUTH_ADVANCED | 1003 | 需要扩展认证 |
| MT_RET_AUTH_CERTIFICATE | 1004 | 需要证书 |
| MT_RET_AUTH_CERTIFICATE_BAD | 1005 | 证书无效 |
| MT_RET_AUTH_NOTCONFIRMED | 1006 | 证书未确认 |
| MT_RET_AUTH_SERVER_INTERNAL | 1007 | 尝试连接非接入服务器 |
| MT_RET_AUTH_SERVER_BAD | 1008 | 服务器未认证 |
| MT_RET_AUTH_UPDATE_ONLY | 1009 | 仅允许更新 |
| MT_RET_AUTH_CLIENT_OLD | 1010 | 客户端版本过旧 |
| MT_RET_AUTH_MANAGER_NOCONFIG | 1011 | Manager 账户未创建配置 |
| MT_RET_AUTH_MANAGER_IPBLOCK | 1012 | Manager IP 地址无效 |
| MT_RET_AUTH_GROUP_INVALID | 1013 | 组未初始化 (需重启服务器) |
| MT_RET_AUTH_CA_DISABLED | 1014 | 证书生成已禁用 |
| MT_RET_AUTH_INVALID_ID | 1015 | ID 无效或服务器已禁用 |
| MT_RET_AUTH_INVALID_IP | 1016 | 服务器 IP 地址无效 |
| MT_RET_AUTH_INVALID_TYPE | 1017 | 服务器类型错误 |
| MT_RET_AUTH_SERVER_BUSY | 1018 | 服务器繁忙 |
| MT_RET_AUTH_SERVER_CERT | 1019 | 服务器证书无效 |
| MT_RET_AUTH_ACCOUNT_UNKNOWN | 1020 | 未知账户 |
| MT_RET_AUTH_SERVER_OLD | 1021 | 服务器版本过旧 |
| MT_RET_AUTH_SERVER_LIMIT | 1022 | 许可证限制无法连接 |
| MT_RET_AUTH_MOBILE_DISABLED | 1023 | 许可证不允许移动设备连接 |
| MT_RET_AUTH_MANAGER_TYPE | 1024 | Manager 不允许此类型连接 |
| MT_RET_AUTH_DEMO_DISABLED | 1025 | 模拟账户创建已禁用 |
| MT_RET_AUTH_RESET_PASSWORD | 1026 | 必须修改主密码 |
| MT_RET_AUTH_OTP_INVALID | 1027 | 一次性密码无效 |
| MT_RET_AUTH_OTP_NEED_SECRET | 1028 | 未指定一次性密码密钥 |
| MT_RET_AUTH_MIGRATION_MT4 | 1029 | 从 MT4 导入需修改密码 |
| MT_RET_AUTH_MIGRATION_MT5 | 1030 | 从 MT5 导入需修改密码 |
| MT_RET_AUTH_INVALID_VERIFY | 1031 | 验证码无效或已过期 |
| MT_RET_AUTH_VERIFY_BAD_EMAIL | 1032 | 无法发送邮件验证码 |
| MT_RET_AUTH_VERIFY_BAD_PHONE | 1033 | 无法发送手机验证码 |
| MT_RET_AUTH_API_DISABLED | 1034 | 账户禁止 API 连接 |

### 配置管理错误码 (2000-2999)

| 常量 | 值 | 说明 |
|------|-----|------|
| MT_RET_CFG_LAST_ADMIN | 2000 | 删除最后一个管理员配置 |
| MT_RET_CFG_LAST_ADMIN_GROUP | 2001 | 无法删除最后一个管理员组 |
| MT_RET_CFG_NOT_EMPTY | 2003 | 组包含账户或交易操作 |
| MT_RET_CFG_INVALID_RANGE | 2004 | 无效的账户或交易操作范围 |
| MT_RET_CFG_NOT_MANAGER_LOGIN | 2005 | Manager 账户不属于 Manager 组 |
| MT_RET_CFG_BUILTIN | 2006 | 内置受保护配置 |
| MT_RET_CFG_DUPLICATE | 2007 | 重复配置 |
| MT_RET_CFG_LIMIT_REACHED | 2008 | 已达配置数量上限 |
| MT_RET_CFG_NO_ACCESS_TO_MAIN | 2009 | 网络配置错误 |
| MT_RET_CFG_DEALER_ID_EXIST | 2010 | 相同 ID 的 Dealer 已存在 |
| MT_RET_CFG_BIND_ADDR_EXIST | 2011 | 连接地址已存在 |
| MT_RET_CFG_WORKING_TRADE | 2012 | 尝试删除工作中的交易服务器 |
| MT_RET_CFG_GATEWAY_NAME_EXIST | 2013 | 相同名称的网关已存在 |
| MT_RET_CFG_SWITCH_TO_BACKUP | 2014 | 正在切换到备份服务器 |
| MT_RET_CFG_NO_BACKUP_MODULE | 2015 | 无备份服务器 |
| MT_RET_CFG_NO_TRADE_MODULE | 2016 | 无交易服务器 |
| MT_RET_CFG_NO_HISTORY_MODULE | 2017 | 无历史服务器 |
| MT_RET_CFG_ANOTHER_SWITCH | 2018 | 备份切换进程已启动 |
| MT_RET_CFG_NO_LICENSE_FILE | 2019 | 无许可证文件 |
| MT_RET_CFG_GATEWAY_LOGIN_EXIST | 2020 | 登录号已被网关使用 |
| MT_RET_CFG_INVALID_COMPANY | 2021 | 公司名称与许可证或白标不符 |

### 用户管理错误码 (3000-3999)

| 常量 | 值 | 说明 |
|------|-----|------|
| MT_RET_USR_LAST_ADMIN | 3001 | 最后一个管理员账户已被删除 |
| MT_RET_USR_LOGIN_EXHAUSTED | 3002 | 登录号范围已耗尽 |
| MT_RET_USR_LOGIN_PROHIBITED | 3003 | 登录号在另一台服务器上被保留 |
| MT_RET_USR_LOGIN_EXIST | 3004 | 账户已存在 |
| MT_RET_USR_SUICIDE | 3005 | 尝试自我删除 |
| MT_RET_USR_INVALID_PASSWORD | 3006 | 账户密码不正确 |
| MT_RET_USR_LIMIT_REACHED | 3007 | 已达用户数量上限 |
| MT_RET_USR_HAS_TRADES | 3008 | 账户有未平仓头寸 |
| MT_RET_USR_DIFFERENT_SERVERS | 3009 | 尝试将账户移动到另一台服务器 |
| MT_RET_USR_DIFFERENT_CURRENCY | 3010 | 尝试将账户移动到使用不同存款货币的组 |
| MT_RET_USR_IMPORT_BALANCE | 3011 | 导入账户余额失败 |
| MT_RET_USR_IMPORT_GROUP | 3012 | 账户使用错误的组导入 |
| MT_RET_USR_ACCOUNT_EXIST | 3013 | 指定登录号的外部交易账户已存在 |
| MT_RET_USR_IMPORT_ACCOUNT | 3014 | 导入账户交易数据失败 |
| MT_RET_USR_IMPORT_POSITIONS | 3015 | 导入账户交易持仓失败 |
| MT_RET_USR_IMPORT_ORDERS | 3016 | 导入账户挂单失败 |
| MT_RET_USR_IMPORT_DEALS | 3017 | 导入账户成交历史失败 |
| MT_RET_USR_IMPORT_HISTORY | 3018 | 导入账户订单历史失败 |
| MT_RET_USR_API_LIMIT_REACHED | 3019 | 已达 API 用户数量上限 (100) |

### 交易请求错误码 (10000-10999)

| 常量 | 值 | 说明 |
|------|-----|------|
| MT_RET_REQUEST_INWAY | 10001 | 请求发送中 |
| MT_RET_REQUEST_ACCEPTED | 10002 | 请求已接受 |
| MT_RET_REQUEST_PROCESS | 10003 | 请求已处理 |
| MT_RET_REQUEST_REQUOTE | 10004 | 重新报价 |
| MT_RET_REQUEST_PRICES | 10005 | 价格响应 |
| MT_RET_REQUEST_REJECT | 10006 | 请求被拒绝 |
| MT_RET_REQUEST_CANCEL | 10007 | 请求已取消 |
| MT_RET_REQUEST_PLACED | 10008 | 订单已挂入 |
| MT_RET_REQUEST_DONE | 10009 | 请求已完成 |
| MT_RET_REQUEST_DONE_PARTIAL | 10010 | 请求部分完成 |
| MT_RET_REQUEST_ERROR | 10011 | 请求通用错误 |
| MT_RET_REQUEST_TIMEOUT | 10012 | 请求超时 |
| MT_RET_REQUEST_INVALID | 10013 | 无效请求 |
| MT_RET_REQUEST_INVALID_VOLUME | 10014 | 无效交易量 |
| MT_RET_REQUEST_INVALID_PRICE | 10015 | 无效价格 |
| MT_RET_REQUEST_INVALID_STOPS | 10016 | 止损/止盈位置错误 |
| MT_RET_REQUEST_TRADE_DISABLED | 10017 | 交易已禁用 |
| MT_RET_REQUEST_MARKET_CLOSED | 10018 | 市场已关闭 |
| MT_RET_REQUEST_NO_MONEY | 10019 | 资金不足 |
| MT_RET_REQUEST_PRICE_CHANGED | 10020 | 价格已变化 |
| MT_RET_REQUEST_PRICE_OFF | 10021 | 无报价 |
| MT_RET_REQUEST_INVALID_EXP | 10022 | 无效的订单过期时间 |
| MT_RET_REQUEST_ORDER_CHANGED | 10023 | 订单已变更 |
| MT_RET_REQUEST_TOO_MANY | 10024 | 交易请求过多 (单个 API 实例最多 128 个) |
| MT_RET_REQUEST_NO_CHANGES | 10025 | 请求无变更 |
| MT_RET_REQUEST_AT_DISABLED_SERVER | 10026 | 服务器禁用自动交易 |
| MT_RET_REQUEST_AT_DISABLED_CLIENT | 10027 | 客户端禁用自动交易 |
| MT_RET_REQUEST_LOCKED | 10028 | 请求被交易员锁定 |
| MT_RET_REQUEST_FROZEN | 10029 | 订单或持仓接近市价无法修改 |
| MT_RET_REQUEST_INVALID_FILL | 10030 | 不支持的成交模式 |
| MT_RET_REQUEST_CONNECTION | 10031 | 无连接 |
| MT_RET_REQUEST_ONLY_REAL | 10032 | 仅限真实账户 |
| MT_RET_REQUEST_LIMIT_ORDERS | 10033 | 已达订单数量上限 |
| MT_RET_REQUEST_LIMIT_VOLUME | 10034 | 已达交易量上限 |
| MT_RET_REQUEST_INVALID_ORDER | 10035 | 无效或禁止的订单类型 |
| MT_RET_REQUEST_POSITION_CLOSED | 10036 | 持仓已平仓 |
| MT_RET_REQUEST_INVALID_CLOSE_VOLUME | 10038 | 平仓量超过当前持仓量 |
| MT_RET_REQUEST_CLOSE_ORDER_EXIST | 10039 | 平仓订单已存在 |
| MT_RET_REQUEST_LIMIT_POSITIONS | 10040 | 已达持仓数量上限 |
| MT_RET_REQUEST_REJECT_CANCEL | 10041 | 请求被拒绝，订单已取消 |
| MT_RET_REQUEST_LONG_ONLY | 10042 | 只允许多头持仓 |
| MT_RET_REQUEST_SHORT_ONLY | 10043 | 只允许空头持仓 |
| MT_RET_REQUEST_CLOSE_ONLY | 10044 | 只允许平仓 |
| MT_RET_REQUEST_PROHIBITED_BY_FIFO | 10045 | FIFO 规则禁止平仓 |
| MT_RET_REQUEST_HEDGE_PROHIBITED | 10046 | 禁止对冲持仓 |

### Dealer 错误码 (11000-11999)

| 常量 | 值 | 说明 |
|------|-----|------|
| MT_RET_REQUEST_RETURN | 11000 | 请求已返回队列 |
| MT_RET_REQUEST_DONE_CANCEL | 11001 | 请求部分成交，剩余已取消 |
| MT_RET_REQUEST_REQUOTE_RETURN | 11002 | 请求已重新报价并返回队列 |

---

## 注意事项

1. **平台限制**: MT5Manager 包仅支持 Windows 平台
2. **Python 版本**: 需要 Python 3.x (推荐 3.13)
3. **依赖**: 自动安装 numpy >= 1.7
4. **线程安全与 GIL**: 事件回调虽在网络线程中执行，但由于 Python 的 GIL (Global Interpreter Lock) 机制，所有 Python 代码都在 GIL 下运行，因此**无需使用线程同步原语** (如 Lock、Semaphore 等)。回调函数可以安全地访问共享数据。
5. **数据目录**: 并行运行多个脚本时，必须为每个脚本指定独立的数据目录
6. **选中品种**: 接收 Tick 行情前必须调用 `SelectedAdd()` 添加品种到监控列表
7. **回调限制**: 事件回调中禁止调用发送命令到服务器的方法 (*Request, *Update, *Delete, *Send 等)

---

## 相关链接

- [Manager API 概述](https://support.metaquotes.net/en/docs/mt5/api/managerapi)
- [准备工作](https://support.metaquotes.net/en/docs/mt5/api/managerapi_preparing)
- [示例代码](https://support.metaquotes.net/en/docs/mt5/api/managerapi_examples)
- [.NET 实现](https://support.metaquotes.net/en/docs/mt5/api/managerapi_net)
- [IMTManagerAPI 接口](https://support.metaquotes.net/en/docs/mt5/api/imtmanagerapi)
- [返回码参考](https://support.metaquotes.net/en/docs/mt5/api/reference_retcodes)
- [PyPI MT5Manager](https://pypi.org/project/MT5Manager/)
