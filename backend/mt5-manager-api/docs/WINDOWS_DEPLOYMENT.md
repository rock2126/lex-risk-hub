# MT5 Manager Windows 服务器部署指南

## 📦 部署前准备

### 1. Windows服务器要求

- **操作系统**: Windows Server 2019/2022
- **Python版本**: Python 3.7-3.14 (推荐 3.11/3.12)
- **网络**: 确保可以访问 MT5 Access Server (默认端口 443)
- **防火墙**: 开放 gRPC 端口 9001

### 2. 必需组件

- **Visual C++ Redistributable 2015-2022** - Windows C++运行时库
- **MT5Manager Python 包** - MetaTrader 5 Manager API 的官方 Python 封装
- **Python 3.7-3.14** 及依赖包

#### MT5 Manager API (mt5manager.pyd) 说明

**什么是 mt5manager.pyd？**

`mt5manager.pyd` 就是 MetaQuotes 官方提供的 **MT5Manager Python 包**（通过 `pip install mt5manager` 安装）：

1. **Windows 原生 Python 扩展模块**
   - `.pyd` 文件 = Python Dynamic Module（Windows 专用）
   - 包含完整的 native Manager API 功能
   - ⚠️ **仅支持 Windows**，无 Linux/macOS 版本

2. **架构**

   ```
   Python 代码 (server/services/*.py)
       ↓ import MT5Manager
   mt5manager.pyd (包含完整 Manager API)
       ↓ 网络连接 (端口 443)
   MT5 Server
   ```

3. **提供的核心类和方法**

   ```python
   import MT5Manager
   
   # 主要类 (创建对象时必须指定 manager 实例)
   manager = MT5Manager.ManagerAPI()       # Manager API 连接对象
   user = MT5Manager.MTUser(manager)       # 用户对象 (必须传入manager)
   position = MT5Manager.MTPosition        # 持仓对象
   order = MT5Manager.MTOrder              # 订单对象
   deal = MT5Manager.MTDeal                # 成交对象
   
   # 连接方法 (5个参数: 服务器地址, 登录号, 密码, Pump模式, 超时毫秒)
   manager.Connect("192.168.1.100:443", 1001, "password", 
                   MT5Manager.ManagerAPI.EnPumpModes.PUMP_MODE_USERS, 120000)
   
   # 主要方法
   manager.UserGet(login)                  # 从本地数据库获取用户 (需要Pump)
   manager.UserRequest(login)              # 从服务器请求用户 (不需要Pump)
   manager.UserAdd(user, main_pass, invest_pass)  # 添加用户
   manager.DealerBalance(login, amount, action, comment)  # 余额操作
   manager.DealRequest(login, from_date, to_date)  # 请求交易历史
   manager.Disconnect()                    # 断开连接
   ```

   > ⚠️ **注意**: 没有单独的 `Login()` 方法，登录信息已集成在 `Connect()` 中

**为什么必须使用Windows？**

- `mt5manager.pyd` 是**Windows专用**的编译二进制文件
- 依赖Windows DLL和COM组件
- 无法在Linux/macOS上直接运行
- Docker中通过Wine模拟Windows环境（性能较差）

**文件位置要求**

```
C:\mt5_manager\
├── MT5Manager\
│   └── mt5manager.pyd          ← 必须在这个路径
├── server\
│   ├── server.py
│   ├── connection_pool.py / pumping.py / mt5_utils.py 等
│   └── services\               ← import MT5Manager 的各业务服务
└── requirements.txt
```

Python导入时会查找：

```python
import MT5Manager  # Python会在site-packages/MT5Manager/目录下找mt5manager.pyd
```

**如何获取 MT5Manager？**

**推荐方式：从 PyPI 安装**

```powershell
pip install mt5manager
```

> ✅ 官方 PyPI 包: <https://pypi.org/project/MT5Manager/>

**备选方式：手动获取 mt5manager.pyd**

1. 从MetaQuotes官方SDK获取（需要MT5经纪商授权）
2. 从MT5 Manager安装目录复制：

   ```
   C:\Program Files\MetaTrader 5 Manager\API\Python\MT5Manager\mt5manager.pyd
   ```

3. 联系MT5平台提供商获取

**版本兼容性**

- **PyPI 安装**: 支持 Python 3.7-3.14，pip 会自动下载对应版本的 wheel
- **手动安装**: 必须确保 pyd 文件与 Python 版本匹配
- MT5服务器版本必须兼容（通常向后兼容）
- Windows架构必须匹配（x64 only）

**常见问题**

```powershell
# 问题1: 导入失败
ImportError: DLL load failed while importing mt5manager

# 解决: 安装VC++ Redistributable
# https://aka.ms/vs/17/release/vc_redist.x64.exe

# 问题2: 找不到模块
ModuleNotFoundError: No module named 'MT5Manager'

# 解决: 确保MT5Manager目录在正确位置
$env:PYTHONPATH="C:\mt5_manager;$env:PYTHONPATH"
```

### 3. MT5架构说明

#### 系统架构

```
你的Python服务 (Windows服务器)
    ↓ (通过MT5 Manager API)
    连接到
    ↓
MT5 Access Server (mt5-access.live.decodebackoffice.com:443)
    ↓
MT5交易系统 (处理订单、账户管理等)
```

#### 网络要求详解

**"确保可以访问 MT5 Access Server (默认端口 443)"** 的含义：

- Python MT5 Manager服务需要通过**443端口**（HTTPS）连接到MT5交易服务器
- 所有API操作（GetUser、SendOrder、Deposit等）都需要这个连接
- 如果网络不通，会看到错误：`connection error: desc = "error reading server preface..."`

#### 关键配置信息

从环境变量可以看到核心配置：

```powershell
# MT5服务器地址（必须能够访问）
MT5_ACCESS_SERVER="mt5-access.live.decodebackoffice.com"

# MT5管理员账号（用于API认证）
MANAGER_LOGIN="1000"
MANAGER_PASSWORD="OyKnV-F4"
```

**验证网络连通性**：

```powershell
# 在Windows服务器上运行
Test-NetConnection mt5-access.live.decodebackoffice.com -Port 443

# 预期输出
# TcpTestSucceeded : True  ✅
```

如果连接失败，检查：

- ❌ 企业防火墙是否阻止443端口出站
- ❌ DNS是否能解析 mt5-access.live.decodebackoffice.com
- ❌ 服务器网络路由配置

#### 远程访问架构（当前部署）

如果使用SSH隧道访问：

```
本地macOS客户端 (localhost:9001)
    ↓ (SSH隧道/tsh)
Windows服务器:9001 (Python MT5 Manager gRPC)
    ↓ (MT5 Manager API)
MT5 Access Server:443
```

---

## 部署步骤

### Step 1: 安装Python环境

```powershell
# 下载并安装 Python (推荐 3.11 或 3.12，支持 3.7-3.14)
# https://www.python.org/downloads/windows/

# 验证安装
python --version
pip --version
```

### Step 2: 准备项目文件

```powershell
# 创建部署目录
mkdir C:\mt5_manager
cd C:\mt5_manager

# 拷贝项目文件到服务器
# - server/
# - proto/
# - requirements.txt
```

### Step 3: 安装依赖

**requirements.txt 内容（核心部分）:**

```
grpcio
grpcio-tools
grpcio-reflection
grpcio-health-checking
protobuf
numpy==2.2.1
mt5manager          # MT5Manager 官方包 (仅支持 Windows)
prometheus-client>=0.24.1
redis>=7.1.0
opentelemetry-api / opentelemetry-sdk / opentelemetry-instrumentation-grpc
PyJWT>=2.10.1
fastapi>=0.111.0    # HTTP REST API + WebSocket
uvicorn[standard]>=0.29.0
```

```powershell
# 安装Python依赖
pip install -r requirements.txt

# 验证MT5Manager模块（成功会显示 .pyd 文件路径）
python -c "import MT5Manager; print(MT5Manager.__file__)"
# 预期输出: C:\Python311\Lib\site-packages\MT5Manager\mt5manager.pyd
```

> ⚠️ **注意**: MT5Manager 包仅支持 **Windows** 平台，在 macOS/Linux 上会安装失败。

### Step 4: 配置环境变量

**方法1: PowerShell临时设置**

```powershell
$env:MT5_ACCESS_SERVER="mt5-access.live.decodebackoffice.com"
$env:MANAGER_LOGIN="1000"
$env:MANAGER_PASSWORD="OyKnV-F4"
```

**方法2: 系统环境变量（永久）**

```powershell
[Environment]::SetEnvironmentVariable("MT5_ACCESS_SERVER", "mt5-access.live.decodebackoffice.com", "Machine")
[Environment]::SetEnvironmentVariable("MANAGER_LOGIN", "1000", "Machine")
[Environment]::SetEnvironmentVariable("MANAGER_PASSWORD", "OyKnV-F4", "Machine")
```

### Step 5: 验证 Volume 转换（已修复）

> ✅ **注意**: 此问题已在代码中修复，此步骤仅供验证。

MT5 的 Volume 必须是整数（单位 0.0001），客户端传标准手数（如 0.01）需要转换。

**验证 `server/services/trade_service.py`** (SendOrder 方法中):

```python
# SendOrder 方法中 - 已正确转换
# MT5 Volume必须是整数(单位0.0001)，客户端传标准手数(如0.01)
order.Volume = int(request.volume * 10000)  # 0.01手 = 100
```

**Volume 转换规则:**

| 客户端传值 | MT5 实际值 | 说明 |
|-----------|-----------|------|
| 0.01 | 100 | 0.01 标准手 |
| 0.1 | 1000 | 0.1 标准手 |
| 1.0 | 10000 | 1 标准手 |

> ✅ `RequestConfirm` 和 `RequestSend` 方法的 Volume 字段也已做同样的 ×10000 转换。

### Step 6: 测试运行

```powershell
# 进入server目录
cd server

# 启动服务
python server.py
```

**预期输出**:

```
MT5 Manager gRPC Server Starting
  - MT5 Server: mt5-access.live.decodebackoffice.com:443
  - Manager Login: 1000
  - gRPC Port: 9001
  ...
MT5 Manager gRPC server listening on 0.0.0.0:9001
HTTP server started on 0.0.0.0:8080  docs=/docs
```

### Step 7: 验证服务

```powershell
# 使用grpcurl测试
grpcurl -d '{"login": 108289}' -plaintext localhost:9001 mt5.MT5Manager.GetAccount
```

---

## 🔧 配置Windows服务（开机自启）

### 使用NSSM（推荐）

```powershell
# 1. 下载NSSM
# https://nssm.cc/download

# 2. 安装服务
nssm install MT5Manager

# 3. 配置参数
# - Path: C:\Python311\python.exe
# - Startup directory: C:\mt5_manager\server
# - Arguments: server.py
# - Environment:
#   MT5_ACCESS_SERVER=mt5-access.live.decodebackoffice.com
#   MANAGER_LOGIN=1000
#   MANAGER_PASSWORD=OyKnV-F4

# 4. 启动服务
nssm start MT5Manager

# 5. 查看状态
nssm status MT5Manager
```

### 服务管理命令

```powershell
# 停止服务
nssm stop MT5Manager

# 重启服务
nssm restart MT5Manager

# 查看日志
nssm set MT5Manager AppStdout C:\mt5_manager\logs\stdout.log
nssm set MT5Manager AppStderr C:\mt5_manager\logs\stderr.log
```

---

## 监控和日志

### 日志配置

**编辑 `server/server.py`** 添加日志:

```python
import logging

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    handlers=[
        logging.FileHandler('C:/mt5_manager/logs/mt5_manager.log'),
        logging.StreamHandler()
    ]
)
```

### 查看日志

```powershell
# PowerShell实时查看
Get-Content C:\mt5_manager\logs\mt5_manager.log -Wait -Tail 50

# 或使用Windows Event Viewer
eventvwr.msc
```

---

## 🔒 安全配置

### 1. 防火墙规则

```powershell
# 允许gRPC端口9001入站
New-NetFirewallRule -DisplayName "MT5 Manager gRPC" `
    -Direction Inbound `
    -LocalPort 9001 `
    -Protocol TCP `
    -Action Allow

# 如需对外提供 HTTP REST/WebSocket (默认 8080) 或 Prometheus 指标 (默认 9090)，按需开放对应端口
```

### 2. TLS加密（可选）

如需启用TLS，修改 `server.py`:

```python
import grpc
from grpc import ssl_server_credentials

# 加载证书
with open('server.crt', 'rb') as f:
    cert = f.read()
with open('server.key', 'rb') as f:
    key = f.read()

credentials = ssl_server_credentials([(key, cert)])
server.add_secure_port(f"{HOST}:{PORT}", credentials)
```

---

## 🐛 故障排查

### 问题1: `error return without exception set`

**原因**: Volume字段类型错误
**解决**: 参考Step 5，转换逻辑在 `server/services/trade_service.py`（当前代码已修复）

### 问题2: 无法连接MT5 Server

```powershell
# 检查网络连接
Test-NetConnection mt5-access.live.decodebackoffice.com -Port 443

# 检查环境变量
$env:MT5_ACCESS_SERVER
$env:MANAGER_LOGIN
```

### 问题3: Python模块导入失败

```powershell
# 检查mt5manager.pyd是否在正确位置
python -c "import sys; print(sys.path)"

# 确保MT5Manager目录在Python路径中
$env:PYTHONPATH="C:\mt5_manager;$env:PYTHONPATH"
```

### 问题4: gRPC端口被占用

```powershell
# 查看端口占用
netstat -ano | findstr :9001

# 结束进程
taskkill /PID <进程ID> /F
```

---

## 📈 性能优化

### 调整线程池大小

通过环境变量调整（无需改代码）：

```powershell
# gRPC worker 线程数，默认 100
$env:GRPC_MAX_WORKERS="100"
```

### 连接池与超时（已内置）

连接池默认启用（`USE_CONNECTION_POOL=true`），通过环境变量调整：

```powershell
$env:MT5_POOL_MIN_CONNECTIONS="5"     # 最小连接数
$env:MT5_POOL_MAX_CONNECTIONS="20"    # 最大连接数
$env:MT5_POOL_ACQUIRE_TIMEOUT="30"    # 获取连接超时(秒)
$env:MT5_API_CALL_TIMEOUT="10"        # 单次 MT5 API 调用超时(秒)，超时连接会被标记 poisoned 并销毁
```

---

## 🔄 更新部署

```powershell
# 1. 停止服务
nssm stop MT5Manager

# 2. 备份当前版本
Copy-Item -Recurse C:\mt5_manager C:\mt5_manager_backup_$(Get-Date -Format 'yyyyMMdd_HHmmss')

# 3. 更新代码文件
# 拷贝新的 server/ 目录

# 4. 重启服务
nssm start MT5Manager

# 5. 验证
grpcurl -d '{"login": 1000}' -plaintext localhost:9001 mt5.MT5Manager.GetAccount
```

---

## 📞 远程访问配置

### 通过SSH隧道（从macOS客户端）

```bash
# macOS客户端建立SSH隧道
ssh -L 9001:localhost:9001 Administrator@<Windows服务器IP>

# 然后在本地测试
grpcurl -d '{"login": 108289}' -plaintext localhost:9001 mt5.MT5Manager.SendOrder
```

### 直接访问（需配置防火墙）

```bash
# 客户端配置
export MT5_MANAGER_GRPC_ADDR="<Windows服务器IP>:9001"

# Go测试
cd decodefx-api
go test -v ./utils/mt5/tests -run TestGrpcSendOrder
```

---

## 📝 部署检查清单

- [ ] Windows Server已安装Python (3.7-3.14，推荐 3.11/3.12)
- [ ] 已安装VC++ Redistributable
- [ ] 已拷贝所有项目文件到 `C:\mt5_manager`
- [ ] 已安装requirements.txt依赖
- [ ] 已配置环境变量（MT5_ACCESS_SERVER, MANAGER_LOGIN, MANAGER_PASSWORD）
- [ ] ~~已修复trade_service.py的Volume转换问题~~ ✅ 已在代码中修复
- [ ] 已配置防火墙规则（端口9001）
- [ ] 已安装并配置NSSM Windows服务
- [ ] 服务可以正常启动并监听9001端口
- [ ] 客户端可以通过gRPC连接服务
- [ ] SendOrder测试通过
- [ ] 已配置日志输出

---

## 🎯 运维操作

### 日常运维命令

```powershell
# 查看服务状态
nssm status MT5Manager

# 重启服务
nssm restart MT5Manager

# 查看实时日志
Get-Content C:\mt5_manager\logs\mt5_manager.log -Wait -Tail 50

# 测试 API 连通性
grpcurl -d '{"login": 108289}' -plaintext localhost:9001 mt5.MT5Manager.GetAccount
```

### 故障恢复

```powershell
# 如果服务无响应，强制重启
nssm stop MT5Manager
taskkill /F /IM python.exe  # 慎用，会杀死所有 Python 进程
nssm start MT5Manager
```

服务器日志路径: `C:\mt5_manager\logs\mt5_manager.log`
