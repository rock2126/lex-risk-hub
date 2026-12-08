"""MT5 管理服务

处理管理操作:
- AddUser / UpdateUser: 用户管理
- CreateOrUpdateSymbol / DeleteSymbol: 品种管理
- GetSpreadConfig / UpdateSpread: 点差配置

特点:
- 独立连接池（管理操作配置）
- 需要较高权限的 Manager 账号
- 操作审计日志记录
- 写操作会自动失效相关缓存
- 启动时预热 Symbols 缓存（避免首次请求慢）
"""
import logging
import threading
import time
from contextlib import contextmanager
from typing import Optional

import MT5Manager as mt5manager
import pb2 as pb
from pb2 import mt5_service_pb2_grpc as rpc

from .base_service import BaseService, with_pool_connection
from connection_pool import MT5ConnectionPool
from cache import RedisCache, CacheKeys
from mt5_timeout import mt5_call_with_timeout, MT5TimeoutError
from mt5_utils import (
    SUCCESS, ERROR_INVALID_PARAM, ERROR_TIMEOUT, ERROR_GENERIC,
    ERROR_USER_EXISTS, ERROR_USER_NOT_FOUND, GOOD_RET_CODES,
    get_current_timestamp, mt5_error, get_mt5_error_code, get_mt5_error_message,
    build_user_detail, build_mt_con_symbol, validate_password, get_mt5_retcode_desc,
)
from .trade_service import DealerSink

logger = logging.getLogger(__name__)


class AdminService(BaseService, rpc.MT5ManagerServicer):
    """MT5 管理服务

    包含的方法:
    - User: AddUser, UpdateUser
    - Symbol: CreateOrUpdateSymbol, DeleteSymbol (写操作需要 AdminAPI)
    - Spread: GetSpreadConfig, UpdateSpread (读写都需要 AdminAPI)
    """
    
    # 服务包含的方法列表 (根据 SERVICE_SPLIT_ARCHITECTURE.md 文档)
    METHODS = [
        # User
        "AddUser", "UpdateUser",
        # Symbol (写操作需要 AdminAPI)
        "CreateOrUpdateSymbol", "DeleteSymbol",
        # Spread (读写都需要 AdminAPI 的 SymbolGet/SymbolUpdate)
        "GetSpreadConfig", "UpdateSpread",
    ]
    
    def __init__(self, pool: MT5ConnectionPool, 
                 admin_host: str = None, admin_port: int = None,
                 admin_login: int = None, admin_password: str = None,
                 admin_timeout_ms: int = 120000,
                 cache: Optional[RedisCache] = None):
        """初始化 AdminService
        
        Args:
            pool: ManagerAPI 连接池（用于用户管理、余额操作等）
            admin_host: AdminAPI 服务器地址
            admin_port: AdminAPI 服务器端口
            admin_login: AdminAPI 登录账号
            admin_password: AdminAPI 密码
            admin_timeout_ms: AdminAPI 连接超时毫秒
            cache: Redis 缓存
        """
        super().__init__(pool)
        
        # AdminAPI 单例连接配置（MT5 只支持 Admin 账号单连接）
        self._admin_host = admin_host
        self._admin_port = admin_port
        self._admin_login = admin_login
        self._admin_password = admin_password
        self._admin_timeout_ms = admin_timeout_ms
        self._admin_api = None  # 单例 AdminAPI 连接
        self._admin_lock = threading.Lock()  # 保护 AdminAPI 连接
        # 🔴 新增：锁超时配置，防止 MT5 卡住时阻塞所有线程
        self._admin_lock_timeout = 30.0  # 最大等待 30 秒
        
        # Redis cache for invalidation on write operations
        self._cache = cache
        cache_status = "enabled" if cache and cache.enabled else "disabled"
        admin_status = "enabled" if admin_host and admin_login else "disabled"
        logger.info("AdminService initialized with %d methods (cache=%s, admin=%s)", 
                    len(self.METHODS), cache_status, admin_status)
    
    def warmup_symbols_cache(self):
        """预热 Symbols Redis 缓存 - 在服务启动时调用
        
        从 MT5 加载所有品种到 Redis 缓存，避免首次请求慢（~15s）
        """
        logger.info("[Warmup] Starting symbols cache warmup...")
        start_time = time.time()
        
        try:
            with self._get_admin_connection() as admin_api:
                symbols = admin_api.SymbolGetArray()
                
                if not symbols:
                    # Fallback: 使用 SymbolTotal + SymbolNext 遍历
                    symbols = []
                    total = admin_api.SymbolTotal()
                    for pos in range(total if total else 0):
                        symbol = admin_api.SymbolNext(pos)
                        if symbol:
                            symbols.append(symbol)
                
                symbol_list = [build_mt_con_symbol(s) for s in symbols]
                
                response = pb.GetAllSymbolsResponse(
                    ret_code=SUCCESS,
                    ret_msg="获取成功",
                    time_now=get_current_timestamp(),
                    result=pb.GetAllSymbolsResponse.Result(data=symbol_list, total=len(symbol_list))
                )
                
                # 写入 Redis 缓存
                if self._cache and self._cache.enabled:
                    from cache import CacheTTL
                    self._cache.set(CacheKeys.SYMBOLS_ALL, response, ttl=CacheTTL.SYMBOLS)
                
                elapsed = time.time() - start_time
                logger.info("[Warmup] Symbols cache warmed up: %d symbols in %.2fs", len(symbol_list), elapsed)
                return len(symbol_list)
                
        except Exception as e:
            elapsed = time.time() - start_time
            logger.exception("[Warmup] Failed to warmup symbols cache after %.2fs: %s", elapsed, e)
            return 0
    
    def _timeout_error_response(self, method_name: str, error_msg: str):
        """生成超时错误响应"""
        response_map = {
            "AddUser": lambda: pb.AddUserResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.UserDetail()),
            "UpdateUser": lambda: pb.UpdateUserResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.UserDetail()),
            "Deposit": lambda: pb.DepositResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.AccountDetail()),
            "Withdraw": lambda: pb.WithdrawResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.AccountDetail()),
            "CreditDeposit": lambda: pb.CreditDepositResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.AccountDetail()),
            "CreditWithdraw": lambda: pb.CreditWithdrawResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.AccountDetail()),
            "CreateOrUpdateSymbol": lambda: pb.CreateOrUpdateSymbolResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp(), result=pb.MTConSymbol()),
            "DeleteSymbol": lambda: pb.DeleteSymbolResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp()),
            "UpdateOrder": lambda: pb.UpdateOrderResponse(ret_code=ERROR_TIMEOUT, ret_msg=f"连接池超时: {error_msg}", time_now=get_current_timestamp()),
        }
        if method_name not in response_map:
            raise ValueError(f"Unknown method: {method_name}")
        return response_map[method_name]()
    
    def _unknown_error_response(self, method_name: str, error_msg: str):
        """生成未知错误响应"""
        response_map = {
            "AddUser": lambda: pb.AddUserResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.UserDetail()),
            "UpdateUser": lambda: pb.UpdateUserResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.UserDetail()),
            "Deposit": lambda: pb.DepositResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.AccountDetail()),
            "Withdraw": lambda: pb.WithdrawResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.AccountDetail()),
            "CreditDeposit": lambda: pb.CreditDepositResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.AccountDetail()),
            "CreditWithdraw": lambda: pb.CreditWithdrawResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.AccountDetail()),
            "CreateOrUpdateSymbol": lambda: pb.CreateOrUpdateSymbolResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp(), result=pb.MTConSymbol()),
            "DeleteSymbol": lambda: pb.DeleteSymbolResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp()),
            "UpdateOrder": lambda: pb.UpdateOrderResponse(ret_code=ERROR_GENERIC, ret_msg=f"系统异常: {error_msg}", time_now=get_current_timestamp()),
        }
        if method_name not in response_map:
            raise ValueError(f"Unknown method: {method_name}")
        return response_map[method_name]()
    
    def _invalidate_user_cache(self, login: int):
        """失效用户相关缓存

        AddUser/UpdateUser 会改变组成员构成（建号/换组），组成员列表
        无法按 login 定位到具体组（换组时旧组也要失效），整体清掉。
        """
        if self._cache and self._cache.enabled:
            try:
                self._cache.delete(CacheKeys.user(login))
                self._cache.delete(CacheKeys.account(login))
                self._cache.delete_pattern("users_group:*")
                logger.debug("Invalidated cache for user %d", login)
            except Exception as e:
                logger.warning("Failed to invalidate user cache for %d: %s", login, e)
    
    def _invalidate_symbol_cache(self, symbol: str = None):
        """失效品种相关缓存"""
        if self._cache and self._cache.enabled:
            try:
                if symbol:
                    self._cache.delete(CacheKeys.symbol(symbol))
                # 总是失效全部品种缓存
                self._cache.delete(CacheKeys.SYMBOLS_ALL)
                logger.debug("Invalidated cache for symbol %s", symbol or "ALL")
            except Exception as e:
                logger.warning("Failed to invalidate symbol cache: %s", e)
    
    def _get_admin_connection(self):
        """获取 AdminAPI 连接（单例 + 互斥锁）
        
        MT5 服务器限制 Admin 账号只能有一个并发连接，
        所以使用单例模式 + 锁来确保线程安全。
        
        Returns:
            上下文管理器，使用 with 语句获取连接
            
        Example:
            with self._get_admin_connection() as api:
                symbols = api.SymbolGetArray()
        """
        if not self._admin_host or not self._admin_login:
            raise Exception("AdminAPI not configured")
        return self._AdminConnectionContext(self)
    
    class _AdminConnectionContext:
        """AdminAPI 连接上下文管理器
        
        🔴 使用带超时的锁，防止 MT5 卡住时阻塞所有线程
        """
        
        def __init__(self, service: 'AdminService'):
            self.service = service
            self._lock_acquired = False
            
        def __enter__(self):
            # 获取锁（带超时保护）
            self._lock_acquired = self.service._admin_lock.acquire(
                timeout=self.service._admin_lock_timeout
            )
            if not self._lock_acquired:
                raise TimeoutError(
                    f"Failed to acquire admin_lock within {self.service._admin_lock_timeout}s, "
                    "possible deadlock or slow MT5 response"
                )
            
            try:
                # 懒创建或重连
                if self.service._admin_api is None:
                    self.service._admin_api = self._create_connection()
                return self.service._admin_api
            except Exception:
                self.service._admin_lock.release()
                self._lock_acquired = False
                raise
                
        def __exit__(self, exc_type, exc_val, exc_tb):
            # 如果有异常，断开连接以便下次重连
            if exc_type is not None:
                try:
                    if self.service._admin_api:
                        self.service._admin_api.Disconnect()
                except Exception:
                    pass
                self.service._admin_api = None
            
            if self._lock_acquired:
                self.service._admin_lock.release()
            return False
            
        def _create_connection(self):
            """创建新的 AdminAPI 连接"""
            svc = self.service
            server_address = f"{svc._admin_host}:{svc._admin_port}"
            
            api = mt5manager.AdminAPI()
            logger.debug("Creating AdminAPI connection to %s", server_address)
            
            start_time = time.time()
            if not api.Connect(
                server_address,
                svc._admin_login,
                svc._admin_password,
                svc._admin_timeout_ms
            ):
                error = mt5manager.LastError()
                raise Exception(f"Failed to connect AdminAPI: {error}")
            
            elapsed = time.time() - start_time
            logger.info("AdminAPI connected in %.3fs", elapsed)
            return api
    
    def _parse_rights(self, rights_str):
        """将字符串形式的 rights 转换为枚举值"""
        if not rights_str:
            return mt5manager.MTUser.EnUsersRights.USER_RIGHT_DEFAULT

        if isinstance(rights_str, mt5manager.MTUser.EnUsersRights):
            return rights_str

        rights_str = str(rights_str).strip().upper()
        rights_map = {
            "USER_RIGHT_NONE": mt5manager.MTUser.EnUsersRights.USER_RIGHT_NONE,
            "USER_RIGHT_ENABLED": mt5manager.MTUser.EnUsersRights.USER_RIGHT_ENABLED,
            "USER_RIGHT_PASSWORD": mt5manager.MTUser.EnUsersRights.USER_RIGHT_PASSWORD,
            "USER_RIGHT_TRADE_DISABLED": mt5manager.MTUser.EnUsersRights.USER_RIGHT_TRADE_DISABLED,
            "USER_RIGHT_INVESTOR": mt5manager.MTUser.EnUsersRights.USER_RIGHT_INVESTOR,
            "USER_RIGHT_CONFIRMED": mt5manager.MTUser.EnUsersRights.USER_RIGHT_CONFIRMED,
            "USER_RIGHT_TRAILING": mt5manager.MTUser.EnUsersRights.USER_RIGHT_TRAILING,
            "USER_RIGHT_EXPERT": mt5manager.MTUser.EnUsersRights.USER_RIGHT_EXPERT,
            "USER_RIGHT_OBSOLETE": mt5manager.MTUser.EnUsersRights.USER_RIGHT_OBSOLETE,
            "USER_RIGHT_REPORTS": mt5manager.MTUser.EnUsersRights.USER_RIGHT_REPORTS,
            "USER_RIGHT_DEFAULT": mt5manager.MTUser.EnUsersRights.USER_RIGHT_DEFAULT,
            "USER_RIGHT_READONLY": mt5manager.MTUser.EnUsersRights.USER_RIGHT_READONLY,
            "USER_RIGHT_RESET_PASS": mt5manager.MTUser.EnUsersRights.USER_RIGHT_RESET_PASS,
            "USER_RIGHT_OTP_ENABLED": mt5manager.MTUser.EnUsersRights.USER_RIGHT_OTP_ENABLED,
            "USER_RIGHT_SPONSORED_HOSTING": mt5manager.MTUser.EnUsersRights.USER_RIGHT_SPONSORED_HOSTING,
            "USER_RIGHT_API_ENABLED": mt5manager.MTUser.EnUsersRights.USER_RIGHT_API_ENABLED,
            "USER_RIGHT_PUSH_NOTIFICATION": mt5manager.MTUser.EnUsersRights.USER_RIGHT_PUSH_NOTIFICATION,
            "USER_RIGHT_TECHNICAL": mt5manager.MTUser.EnUsersRights.USER_RIGHT_TECHNICAL,
            "USER_RIGHT_EXCLUDE_REPORTS": mt5manager.MTUser.EnUsersRights.USER_RIGHT_EXCLUDE_REPORTS,
            "USER_RIGHT_ALL": mt5manager.MTUser.EnUsersRights.USER_RIGHT_ALL,
        }
        return rights_map.get(rights_str, mt5manager.MTUser.EnUsersRights.USER_RIGHT_DEFAULT)
    
    def _check_user_exists_response(self, api, login):
        """检查用户是否存在，如果存在则返回错误响应"""
        try:
            existing_user = mt5_call_with_timeout(
                lambda: api.UserRequest(login),
                timeout=10,  # 较短超时，只是检查
                operation="UserRequest(check_exists)"
            )
            if existing_user:
                logger.warning("AddUser: user already exists login=%s", login)
                return pb.AddUserResponse(
                    ret_code=ERROR_USER_EXISTS,
                    ret_msg="该登录账号已存在",
                    time_now=get_current_timestamp(),
                    result=pb.UserDetail()
                )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.warning("AddUser: UserGet check timeout login=%s: %s", login, e)
        except Exception as e:
            logger.info("AddUser: UserGet check failed (may be normal) login=%s err=%s", login, str(e))
        return None
    
    # ========== User APIs ==========
    @with_pool_connection
    def AddUser(self, request, context):
        """创建新用户
        
        根据 MT5 Manager API Python 文档:
        - UserAdd(user, master_password, investor_password) 返回结构化结果对象，
          通过 result.ok 判断成功/失败，result.assigned_login 获取实际分配的登录号
        - 成功后 user.Login 会被 MT5 更新为实际分配的登录号
        - 不支持 login=0 自动分配，必须指定有效的登录号
        """
        
        logger.info("[AddUser][1] 收到创建用户请求 login=%s group=%s leverage=%s agent=%s",
                    request.login, request.group, request.leverage, request.agent)
        
        # 参数验证 - login 必须提供且 > 0
        if not request.login or request.login <= 0:
            return pb.AddUserResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Login 必须是正整数，不支持自动分配",
                time_now=get_current_timestamp(),
                result=pb.UserDetail()
            )
        
        if not request.group or request.group.strip() == "":
            return pb.AddUserResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Group 不能为空",
                time_now=get_current_timestamp(),
                result=pb.UserDetail()
            )
        
        is_valid, error_msg = validate_password(request.master_password)
        if not is_valid:
            return pb.AddUserResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg=error_msg,
                time_now=get_current_timestamp(),
                result=pb.UserDetail()
            )
        
        is_valid, error_msg = validate_password(request.investor_password)
        if not is_valid:
            return pb.AddUserResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg=error_msg,
                time_now=get_current_timestamp(),
                result=pb.UserDetail()
            )
        
        if request.leverage <= 0:
            return pb.AddUserResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="杠杆必须>0",
                time_now=get_current_timestamp(),
                result=pb.UserDetail()
            )
        
        first_name = request.first_name if request.first_name else request.name
        last_name = request.last_name if request.last_name else request.name
        
        api = self.api
        
        # 检查用户是否已存在
        exists_response = self._check_user_exists_response(api, request.login)
        if exists_response:
            return exists_response
        
        # 构建 MTUser 字段 dict —— MTUser(api) 构造函数需要绑定真实连接，
        # 不能跨进程传对象构造，迁移到 worker 内的复合操作（user_add）。
        user_fields = {
            "Login": request.login,
            "Group": request.group,
            "Leverage": request.leverage,
            "FirstName": first_name,
            "LastName": last_name,
            "Rights": 355,
        }
        if request.middle_name:
            user_fields["MiddleName"] = request.middle_name
        if request.email:
            user_fields["EMail"] = request.email
        if request.phone:
            user_fields["Phone"] = request.phone
        if request.company:
            user_fields["Company"] = request.company
        if request.city:
            user_fields["City"] = request.city
        if request.comment:
            user_fields["Comment"] = request.comment
        if request.phone_password:
            user_fields["PhonePassword"] = request.phone_password
        if request.status:
            user_fields["Status"] = request.status
        if request.agent > 0:
            user_fields["Agent"] = request.agent
        if request.limit_orders > 0:
            user_fields["LimitOrders"] = request.limit_orders

        # 调用 UserAdd - 返回结构化结果对象，通过 add_result.ok 判断成功/失败，
        # add_result.assigned_login 获取实际分配的登录号
        # 🔴 使用超时保护，防止 MT5 API 调用永久阻塞
        try:
            logger.info("[AddUser][2] 调用 MT5 API UserAdd login=%s group=%s", request.login, request.group)
            add_result = mt5_call_with_timeout(
                lambda: api.user_add(user_fields, request.master_password, request.investor_password),
                timeout=20,
                operation="UserAdd"
            )

            if not add_result.ok:
                # UserAdd 失败
                error = mt5_error()
                if error is None:
                    # 检查是否用户实际上已存在
                    exists_response = self._check_user_exists_response(api, request.login)
                    if exists_response:
                        return exists_response
                    last_error = mt5manager.LastError()
                    logger.error("[AddUser][3] UserAdd 失败无错误信息 login=%s group=%s leverage=%s agent=%s LastError=%s",
                                 request.login, request.group, request.leverage, request.agent, last_error)
                    return pb.AddUserResponse(
                        ret_code=ERROR_GENERIC,
                        ret_msg=f"创建用户失败: {last_error if last_error else '未知错误'}",
                        time_now=get_current_timestamp(),
                        result=pb.UserDetail()
                    )

                error_code = get_mt5_error_code(error)
                error_msg = get_mt5_error_message(error)
                logger.error("[AddUser][4] UserAdd 失败 login=%s group=%s leverage=%s agent=%s err_code=%s err_msg=%s",
                             request.login, request.group, request.leverage, request.agent, error_code, error_msg)
                return pb.AddUserResponse(
                    ret_code=error_code,
                    ret_msg=error_msg,
                    time_now=get_current_timestamp(),
                    result=pb.UserDetail()
                )

            # UserAdd 成功 - 实际分配的 login 由 worker 内 user.Login 带回
            created_login = add_result.assigned_login
            logger.info("[AddUser][5] UserAdd 成功 created_login=%s (requested=%s)", created_login, request.login)

        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)  # 挂死连接销毁不回池
            logger.error("[AddUser][6] MT5 API 超时 login=%s group=%s agent=%s err=%s", request.login, request.group, request.agent, e)
            return pb.AddUserResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.UserDetail()
            )
        except SystemError as e:
            error_str = str(e)
            logger.error("[AddUser][7] SystemError 异常 login=%s group=%s agent=%s err=%s", request.login, request.group, request.agent, error_str)
            
            # 检查是否用户实际上已创建
            exists_response = self._check_user_exists_response(api, request.login)
            if exists_response:
                return exists_response
            
            last_error = mt5manager.LastError()
            error_msg = f"创建用户失败: {error_str}"
            if last_error:
                error_msg += f" (LastError: {last_error})"
            return pb.AddUserResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=error_msg,
                time_now=get_current_timestamp(),
                result=pb.UserDetail()
            )
        except Exception as e:
            logger.error("[AddUser][8] 未知异常 login=%s group=%s agent=%s err=%s", request.login, request.group, request.agent, str(e))
            return pb.AddUserResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"创建用户异常: {str(e)}",
                time_now=get_current_timestamp(),
                result=pb.UserDetail()
            )
        
        # 获取创建的用户信息
        try:
            logger.info("[AddUser][9] 获取创建的用户信息 login=%s", created_login)
            created_user = mt5_call_with_timeout(
                lambda: api.UserRequest(created_login),
                timeout=10,
                operation="UserRequest"
            )
            if created_user is False or created_user is None:
                # UserGet 失败，但用户可能已创建成功
                logger.warning("[AddUser][10] UserGet 返回空但用户可能已创建 login=%s", created_login)
                # 返回基本信息
                return pb.AddUserResponse(
                    ret_code=SUCCESS,
                    ret_msg="创建成功",
                    time_now=get_current_timestamp(),
                    result=pb.UserDetail(
                        login=created_login,
                        group=request.group,
                        leverage=request.leverage,
                        first_name=first_name,
                        last_name=last_name
                    )
                )
            
            user_detail = build_user_detail(created_user)
            logger.info("[AddUser][11] 创建用户成功 login=%s group=%s", created_login, user_detail.group)
            # 失效用户缓存（如果之前有缓存）
            self._invalidate_user_cache(created_login)
            return pb.AddUserResponse(
                ret_code=SUCCESS,
                ret_msg="创建成功",
                time_now=get_current_timestamp(),
                result=user_detail
            )
        except Exception as e:
            logger.error("[AddUser][12] 获取用户详情失败但用户已创建 login=%s err=%s", created_login, str(e))
            # 用户已创建成功，只是获取详情失败，返回成功
            return pb.AddUserResponse(
                ret_code=SUCCESS,
                ret_msg="创建成功，但获取用户详情失败",
                time_now=get_current_timestamp(),
                result=pb.UserDetail(
                    login=created_login,
                    group=request.group,
                    leverage=request.leverage,
                    first_name=first_name,
                    last_name=last_name
                )
            )
    
    @with_pool_connection
    def UpdateUser(self, request, context):
        """更新用户信息"""
        
        logger.info("UpdateUser request login=%s", request.login)
        
        if not request.login or request.login <= 0:
            return pb.UpdateUserResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Login 必须是正整数",
                time_now=get_current_timestamp(),
                result=pb.UserDetail()
            )
        
        if request.master_password:
            is_valid, error_msg = validate_password(request.master_password)
            if not is_valid:
                return pb.UpdateUserResponse(
                    ret_code=ERROR_INVALID_PARAM,
                    ret_msg=error_msg,
                    time_now=get_current_timestamp(),
                    result=pb.UserDetail()
                )
        if request.investor_password:
            is_valid, error_msg = validate_password(request.investor_password)
            if not is_valid:
                return pb.UpdateUserResponse(
                    ret_code=ERROR_INVALID_PARAM,
                    ret_msg=error_msg,
                    time_now=get_current_timestamp(),
                    result=pb.UserDetail()
                )
        
        api = self.api

        # 更新字段 dict —— UserRequest(取)→改字段→UserUpdate(提交) 这段
        # 原地在 worker 内完成（取到的 MTUser 绑定着 worker 进程里的连接，
        # 不能跨进程传递去改字段再传回来提交），迁移到 user_update 复合操作。
        changes = {}
        if request.group:
            changes["Group"] = request.group
        if request.first_name:
            changes["FirstName"] = request.first_name
        if request.last_name:
            changes["LastName"] = request.last_name
        if request.middle_name:
            changes["MiddleName"] = request.middle_name
        if request.agent > 0:
            changes["Agent"] = request.agent
        if request.status:
            changes["Status"] = request.status
        if request.email:
            changes["EMail"] = request.email
        if request.phone:
            changes["Phone"] = request.phone
        if request.company:
            changes["Company"] = request.company
        if request.city:
            changes["City"] = request.city
        if request.comment:
            changes["Comment"] = request.comment
        if request.leverage > 0:
            changes["Leverage"] = request.leverage

        # 🔴 使用超时保护获取+更新用户
        try:
            update_result = mt5_call_with_timeout(
                lambda: api.user_update(request.login, changes),
                timeout=10,
                operation="UserUpdate"
            )
        except MT5TimeoutError as e:
            self._mark_conn_poisoned(e.operation)
            logger.error("UpdateUser timeout login=%s: %s", request.login, e)
            return pb.UpdateUserResponse(
                ret_code=ERROR_TIMEOUT,
                ret_msg=f"MT5 API 超时: {e}",
                time_now=get_current_timestamp(),
                result=pb.UserDetail()
            )

        if update_result is None:
            return pb.UpdateUserResponse(
                ret_code=ERROR_USER_NOT_FOUND,
                ret_msg="用户不存在",
                time_now=get_current_timestamp(),
                result=pb.UserDetail()
            )

        if not update_result.ok:
            error = mt5_error()
            logger.error("UpdateUser failed login=%s err=%s desc=%s", request.login, error, get_mt5_error_message(error))
            return pb.UpdateUserResponse(
                ret_code=get_mt5_error_code(error),
                ret_msg=get_mt5_error_message(error),
                time_now=get_current_timestamp(),
                result=pb.UserDetail()
            )

        user = update_result.user
        
        # 更新密码
        if request.master_password:
            try:
                pwd_result = mt5_call_with_timeout(
                    lambda: api.UserPasswordChange(
                        int(mt5manager.MTUser.EnUsersPasswords.USER_PASS_MAIN),
                        request.login,
                        request.master_password
                    ),
                    timeout=10,
                    operation="UserPasswordChange"
                )
            except MT5TimeoutError as e:
                self._mark_conn_poisoned(e.operation)
                logger.error("UpdateUser change main password timeout login=%s: %s", request.login, e)
                return pb.UpdateUserResponse(
                    ret_code=ERROR_TIMEOUT,
                    ret_msg=f"主密码修改超时: {e}",
                    time_now=get_current_timestamp(),
                    result=pb.UserDetail()
                )
            
            if not pwd_result:
                pwd_error = mt5_error()
                logger.error("UpdateUser change main password failed login=%s err=%s desc=%s", request.login, pwd_error, get_mt5_error_message(pwd_error))
                return pb.UpdateUserResponse(
                    ret_code=get_mt5_error_code(pwd_error),
                    ret_msg=f"主密码修改失败: {get_mt5_error_message(pwd_error)}",
                    time_now=get_current_timestamp(),
                    result=pb.UserDetail()
                )
        
        if request.investor_password:
            try:
                inv_pwd_result = mt5_call_with_timeout(
                    lambda: api.UserPasswordChange(
                        int(mt5manager.MTUser.EnUsersPasswords.USER_PASS_INVESTOR),
                        request.login,
                        request.investor_password
                    ),
                    timeout=10,
                    operation="UserPasswordChange"
                )
            except MT5TimeoutError as e:
                self._mark_conn_poisoned(e.operation)
                logger.error("UpdateUser change investor password timeout login=%s: %s", request.login, e)
                return pb.UpdateUserResponse(
                    ret_code=ERROR_TIMEOUT,
                    ret_msg=f"投资者密码修改超时: {e}",
                    time_now=get_current_timestamp(),
                    result=pb.UserDetail()
                )
            
            if not inv_pwd_result:
                pwd_error = mt5_error()
                logger.error("UpdateUser change investor password failed login=%s err=%s desc=%s", request.login, pwd_error, get_mt5_error_message(pwd_error))
                return pb.UpdateUserResponse(
                    ret_code=get_mt5_error_code(pwd_error),
                    ret_msg=f"投资者密码修改失败: {get_mt5_error_message(pwd_error)}",
                    time_now=get_current_timestamp(),
                    result=pb.UserDetail()
                )
        
        logger.info("UpdateUser success login=%s", request.login)
        # 失效用户缓存
        self._invalidate_user_cache(request.login)
        return pb.UpdateUserResponse(
            ret_code=SUCCESS,
            ret_msg="更新成功",
            time_now=get_current_timestamp(),
            result=build_user_detail(user)
        )
    
    # ========== Symbol APIs (写操作，需要 AdminAPI) ==========
    
    def CreateOrUpdateSymbol(self, request, context):
        """创建或更新品种（使用 AdminAPI）"""
        
        logger.info("CreateOrUpdateSymbol request symbol=%s", 
                    request.symbol.symbol if request.symbol else "None")
        
        if not request.symbol or not request.symbol.symbol:
            return pb.CreateOrUpdateSymbolResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Symbol 必须提供且包含 symbol",
                time_now=get_current_timestamp(),
                result=pb.MTConSymbol()
            )
        
        try:
            with self._get_admin_connection() as admin_api:
                # 先取已存在的品种对象再在其基础上改动（真正的 merge 语义）。
                # 之前这里直接 new 一个空白 MTConSymbol 只设置请求里给的字段，
                # SymbolUpdate 是整体替换不是按字段 patch，导致请求里没提到的字段
                # （TradeMode、交易时段 sessions_trade/quote 等）每次更新都被清空——
                # 曾造成 EURUSD 的 trade_mode 被其他测试的 UpdateSymbol 调用意外清零。
                # 品种不存在（新建场景）时才退回空白对象。
                try:
                    existing = mt5_call_with_timeout(
                        lambda: admin_api.SymbolGet(request.symbol.symbol),
                        timeout=10,
                        operation="SymbolGet(pre-update)"
                    )
                except MT5TimeoutError:
                    existing = None
                symbol = existing if existing else mt5manager.MTConSymbol(admin_api)
                symbol.Symbol = request.symbol.symbol
                # Note: MTConSymbol 没有 Name 属性，只有 Symbol

                if request.symbol.description:
                    symbol.Description = request.symbol.description
                if request.symbol.currency_base:
                    symbol.CurrencyBase = request.symbol.currency_base
                if request.symbol.currency_profit:
                    symbol.CurrencyProfit = request.symbol.currency_profit
                if request.symbol.currency_margin:
                    symbol.CurrencyMargin = request.symbol.currency_margin
                if request.symbol.digits > 0:
                    symbol.Digits = request.symbol.digits
                # Note: Point 是只读属性（readOnly: true），由 MT5 根据 Digits 自动计算
                if request.symbol.contract_size > 0:
                    symbol.ContractSize = request.symbol.contract_size
                # VolumeMin/Max/Step 在 MT5 API 中是 int64，单位是 0.0001 手，需要乘以 10000
                # 使用 round() 避免浮点精度问题，如 0.01 * 10000 = 100.00000000000001
                if request.symbol.volume_min > 0:
                    symbol.VolumeMin = int(round(request.symbol.volume_min * 10000))
                if request.symbol.volume_max > 0:
                    symbol.VolumeMax = int(round(request.symbol.volume_max * 10000))
                if request.symbol.volume_step > 0:
                    symbol.VolumeStep = int(round(request.symbol.volume_step * 10000))
                if request.symbol.margin_initial > 0:
                    symbol.MarginInitial = request.symbol.margin_initial
                if request.symbol.margin_maintenance > 0:
                    symbol.MarginMaintenance = request.symbol.margin_maintenance
                if request.symbol.spread >= 0:
                    symbol.Spread = request.symbol.spread
                
                # MT5 API 属性名是 TradeMode, StopsLevel, FreezeLevel
                if request.symbol.trade_mode:
                    symbol.TradeMode = request.symbol.trade_mode
                if request.symbol.stops_level:
                    symbol.StopsLevel = request.symbol.stops_level
                if request.symbol.freeze_level:
                    symbol.FreezeLevel = request.symbol.freeze_level
                
                # 🔴 使用超时保护更新品种
                try:
                    update_result = mt5_call_with_timeout(
                        lambda: admin_api.SymbolUpdate(symbol),
                        timeout=10,
                        operation="SymbolUpdate"
                    )
                except MT5TimeoutError as e:
                    self._mark_conn_poisoned(e.operation)
                    logger.error("CreateOrUpdateSymbol timeout symbol=%s: %s", request.symbol.symbol, e)
                    return pb.CreateOrUpdateSymbolResponse(
                        ret_code=ERROR_TIMEOUT,
                        ret_msg=f"MT5 API 超时: {e}",
                        time_now=get_current_timestamp(),
                        result=pb.MTConSymbol()
                    )
                
                if not update_result:
                    error = mt5_error()
                    logger.error("CreateOrUpdateSymbol failed symbol=%s err=%s desc=%s",
                                request.symbol.symbol, error, get_mt5_error_message(error))
                    return pb.CreateOrUpdateSymbolResponse(
                        ret_code=get_mt5_error_code(error) if error else ERROR_GENERIC,
                        ret_msg=f"更新失败: {get_mt5_error_message(error)}",
                        time_now=get_current_timestamp(),
                        result=pb.MTConSymbol()
                    )
                
                # 🔴 使用超时保护获取更新后的品种
                try:
                    updated_symbol = mt5_call_with_timeout(
                        lambda: admin_api.SymbolGet(symbol.Symbol),
                        timeout=10,
                        operation="SymbolGet"
                    )
                except MT5TimeoutError:
                    self._mark_conn_poisoned("timeout")
                    updated_symbol = None
                symbol_detail = build_mt_con_symbol(updated_symbol) if updated_symbol else build_mt_con_symbol(symbol)
            
            logger.info("CreateOrUpdateSymbol success symbol=%s", request.symbol.symbol)
            # 失效品种缓存
            self._invalidate_symbol_cache(request.symbol.symbol)
            return pb.CreateOrUpdateSymbolResponse(
                ret_code=SUCCESS,
                ret_msg="更新成功",
                time_now=get_current_timestamp(),
                result=symbol_detail
            )
        except Exception as e:
            logger.exception("CreateOrUpdateSymbol exception")
            return pb.CreateOrUpdateSymbolResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"系统异常: {str(e)}",
                time_now=get_current_timestamp(),
                result=pb.MTConSymbol()
            )
    
    def DeleteSymbol(self, request, context):
        """删除品种（使用 AdminAPI）"""
        
        logger.info("DeleteSymbol request symbol=%s", request.symbol)
        
        if not request.symbol:
            return pb.DeleteSymbolResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="Symbol name 必须提供",
                time_now=get_current_timestamp()
            )
        
        try:
            with self._get_admin_connection() as admin_api:
                # 🔴 使用超时保护删除品种
                try:
                    delete_result = mt5_call_with_timeout(
                        lambda: admin_api.SymbolDelete(request.symbol),
                        timeout=10,
                        operation="SymbolDelete"
                    )
                except MT5TimeoutError as e:
                    self._mark_conn_poisoned(e.operation)
                    logger.error("DeleteSymbol timeout symbol=%s: %s", request.symbol, e)
                    return pb.DeleteSymbolResponse(
                        ret_code=ERROR_TIMEOUT,
                        ret_msg=f"MT5 API 超时: {e}",
                        time_now=get_current_timestamp()
                    )
                
                if not delete_result:
                    error = mt5_error()
                    logger.error("DeleteSymbol failed symbol=%s err=%s desc=%s",
                                request.symbol, error, get_mt5_error_message(error))
                    return pb.DeleteSymbolResponse(
                        ret_code=get_mt5_error_code(error) if error else ERROR_GENERIC,
                        ret_msg=f"删除失败: {get_mt5_error_message(error)}",
                        time_now=get_current_timestamp()
                    )
            
            logger.info("DeleteSymbol success symbol=%s", request.symbol)
            # 失效品种缓存
            self._invalidate_symbol_cache(request.symbol)
            return pb.DeleteSymbolResponse(
                ret_code=SUCCESS,
                ret_msg="删除成功",
                time_now=get_current_timestamp()
            )
        except Exception as e:
            logger.exception("DeleteSymbol exception symbol=%s", request.symbol)
            return pb.DeleteSymbolResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"系统异常: {str(e)}",
                time_now=get_current_timestamp()
            )

    def GetSpreadConfig(self, request, context):
        """获取点差配置 (AdminAPI)"""
        if not request.symbol:
            return pb.GetSpreadConfigResponse(
                ret_code=ERROR_INVALID_PARAM,
                ret_msg="symbol is required",
                time_now=get_current_timestamp(),
            )
        logger.info("GetSpreadConfig symbol=%s", request.symbol)
        try:
            with self._get_admin_connection() as admin_api:
                symbol = admin_api.SymbolGet(request.symbol)
            if symbol:
                spread_config = pb.GetSpreadConfigResponse.SpreadConfig(
                    symbol=request.symbol,
                    spread=getattr(symbol, 'Spread', 0),
                    spread_balance=getattr(symbol, 'SpreadBalance', 0),
                )
                return pb.GetSpreadConfigResponse(
                    ret_code=SUCCESS,
                    ret_msg="获取成功",
                    time_now=get_current_timestamp(),
                    result=pb.GetSpreadConfigResponse.Result(spreads=[spread_config])
                )
            else:
                return pb.GetSpreadConfigResponse(
                    ret_code=ERROR_INVALID_PARAM,
                    ret_msg=f"Symbol '{request.symbol}' not found",
                    time_now=get_current_timestamp(),
                )
        except Exception as e:
            logger.error("GetSpreadConfig failed symbol=%s: %s", request.symbol, e, exc_info=True)
            return pb.GetSpreadConfigResponse(
                ret_code=ERROR_GENERIC,
                ret_msg=f"Get spread config failed: {str(e)}",
                time_now=get_current_timestamp(),
            )

    def UpdateSpread(self, request, context):
        """更新点差配置 (AdminAPI)"""
        if not request.symbol:
            return pb.CommonResponse(ret_code=ERROR_INVALID_PARAM, ret_msg="symbol is required")
        logger.info("UpdateSpread symbol=%s spread=%s", request.symbol, request.spread)
        try:
            with self._get_admin_connection() as admin_api:
                symbol = mt5_call_with_timeout(
                    lambda: admin_api.SymbolGet(request.symbol),
                    timeout=10,
                    operation="SymbolGet(spread)",
                )
                if not symbol:
                    return pb.CommonResponse(
                        ret_code=ERROR_INVALID_PARAM,
                        ret_msg=f"Symbol '{request.symbol}' not found"
                    )
                symbol.Spread = request.spread
                # AdminAPI 没有 SymbolSet 方法，正确的写入是 SymbolUpdate
                # （与 CreateOrUpdateSymbol 相同，深度验证实测发现）
                mt5_call_with_timeout(
                    lambda: admin_api.SymbolUpdate(symbol),
                    timeout=10,
                    operation="SymbolUpdate(spread)",
                )
            return pb.CommonResponse(
                ret_code=SUCCESS,
                ret_msg=f"Spread for '{request.symbol}' updated to {request.spread}"
            )
        except Exception as e:
            logger.error("UpdateSpread failed symbol=%s: %s", request.symbol, e, exc_info=True)
            return pb.CommonResponse(ret_code=ERROR_GENERIC, ret_msg=f"Update spread failed: {str(e)}")
