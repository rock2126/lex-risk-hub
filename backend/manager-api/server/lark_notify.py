"""Lark/飞书报警通知

支持发送告警到 Lark/飞书机器人:
1. 简单文本消息
2. 富文本消息 (Post)
3. 卡片消息 (Interactive Card)

环境变量:
    LARK_WEBHOOK_URL: Lark Bot Webhook URL
    LARK_ENABLED: 是否启用 (default: true if webhook configured)
    LARK_SERVICE_NAME: 服务名称 (default: mt5-manager)
    LARK_ENV: 环境标识 (default: dev)
"""
import json
import logging
import os
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from urllib.request import Request, urlopen
from urllib.error import URLError

logger = logging.getLogger(__name__)


class AlertLevel(str, Enum):
    """告警级别"""
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


class CardColor(str, Enum):
    """卡片颜色"""
    BLUE = "blue"
    GREEN = "green"
    YELLOW = "yellow"
    ORANGE = "orange"
    RED = "red"
    PURPLE = "purple"
    GREY = "grey"


# 级别到颜色的映射
LEVEL_COLORS = {
    AlertLevel.INFO: CardColor.BLUE,
    AlertLevel.WARNING: CardColor.YELLOW,
    AlertLevel.ERROR: CardColor.ORANGE,
    AlertLevel.CRITICAL: CardColor.RED,
}

# 级别到 emoji 的映射
LEVEL_EMOJIS = {
    AlertLevel.INFO: "ℹ️",
    AlertLevel.WARNING: "⚠️",
    AlertLevel.ERROR: "❌",
    AlertLevel.CRITICAL: "🔥",
}


@dataclass
class LarkMessage:
    """Lark 消息"""
    title: str
    content: str
    level: AlertLevel = AlertLevel.INFO
    fields: Dict[str, str] = field(default_factory=dict)
    trace_id: Optional[str] = None
    error: Optional[str] = None
    stack_trace: Optional[str] = None
    action_url: Optional[str] = None
    action_text: str = "查看详情"


class LarkNotifier:
    """Lark 通知器"""
    
    def __init__(
        self,
        webhook_url: Optional[str] = None,
        enabled: bool = True,
        service_name: str = "mt5-manager",
        environment: str = "dev",
        timeout: float = 10.0,
        async_send: bool = True,
    ):
        """初始化通知器
        
        Args:
            webhook_url: Lark Bot Webhook URL
            enabled: 是否启用
            service_name: 服务名称
            environment: 环境标识
            timeout: HTTP 请求超时
            async_send: 是否异步发送
        """
        self.webhook_url = webhook_url
        self.enabled = enabled and bool(webhook_url)
        self.service_name = service_name
        self.environment = environment
        self.timeout = timeout
        self.async_send = async_send
        self.pod = os.environ.get("HOSTNAME", "unknown")
        self.pid = os.getpid()
        
        if self.enabled:
            logger.info(
                "LarkNotifier initialized: service=%s, env=%s",
                service_name, environment
            )
        else:
            logger.info("LarkNotifier disabled (no webhook configured)")
    
    @classmethod
    def from_env(cls) -> "LarkNotifier":
        """从环境变量创建"""
        webhook_url = os.environ.get("LARK_WEBHOOK_URL")
        return cls(
            webhook_url=webhook_url,
            enabled=os.environ.get("LARK_ENABLED", "true").lower() in ("true", "1", "yes") if webhook_url else False,
            service_name=os.environ.get("LARK_SERVICE_NAME", os.environ.get("OTEL_SERVICE_NAME", "mt5-manager")),
            environment=os.environ.get("LARK_ENV", os.environ.get("DEPLOYMENT_ENV", "dev")),
            timeout=float(os.environ.get("LARK_TIMEOUT", "10")),
            async_send=os.environ.get("LARK_ASYNC_SEND", "true").lower() in ("true", "1", "yes"),
        )
    
    def send(self, message: LarkMessage):
        """发送消息"""
        if not self.enabled:
            logger.debug("Lark notification skipped (disabled)")
            return
        
        if self.async_send:
            thread = threading.Thread(target=self._send_sync, args=(message,), daemon=True)
            thread.start()
        else:
            self._send_sync(message)
    
    def _send_sync(self, message: LarkMessage):
        """同步发送消息"""
        try:
            payload = self._build_card_message(message)
            self._post(payload)
            logger.debug("Lark notification sent: %s", message.title)
        except Exception as e:
            logger.error("Failed to send Lark notification: %s", e)
    
    def _build_card_message(self, message: LarkMessage) -> dict:
        """构建卡片消息"""
        color = LEVEL_COLORS.get(message.level, CardColor.BLUE)
        emoji = LEVEL_EMOJIS.get(message.level, "📢")
        
        # 构建字段
        fields = []
        
        # 基础字段
        fields.append({
            "is_short": True,
            "text": {
                "tag": "lark_md",
                "content": f"**服务**\n{self.service_name}"
            }
        })
        fields.append({
            "is_short": True,
            "text": {
                "tag": "lark_md",
                "content": f"**环境**\n{self.environment}"
            }
        })
        fields.append({
            "is_short": True,
            "text": {
                "tag": "lark_md",
                "content": f"**Pod**\n{self.pod} (pid={self.pid})"
            }
        })
        fields.append({
            "is_short": True,
            "text": {
                "tag": "lark_md",
                "content": f"**级别**\n{emoji} {message.level.value.upper()}"
            }
        })
        fields.append({
            "is_short": True,
            "text": {
                "tag": "lark_md",
                "content": f"**时间**\n{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
            }
        })
        
        # 自定义字段
        for key, value in message.fields.items():
            fields.append({
                "is_short": True,
                "text": {
                    "tag": "lark_md",
                    "content": f"**{key}**\n{value}"
                }
            })
        
        # TraceId
        if message.trace_id:
            fields.append({
                "is_short": False,
                "text": {
                    "tag": "lark_md",
                    "content": f"**Trace ID**\n`{message.trace_id}`"
                }
            })
        
        # 构建元素
        elements = [
            {"tag": "div", "fields": fields},
            {"tag": "hr"},
            {
                "tag": "div",
                "text": {
                    "tag": "lark_md",
                    "content": message.content
                }
            }
        ]
        
        # 错误信息
        if message.error:
            elements.append({
                "tag": "div",
                "text": {
                    "tag": "lark_md",
                    "content": f"**错误信息**\n```\n{message.error}\n```"
                }
            })
        
        # 堆栈信息 (截断)
        if message.stack_trace:
            stack = message.stack_trace[:1000]
            if len(message.stack_trace) > 1000:
                stack += "\n... (truncated)"
            elements.append({
                "tag": "div",
                "text": {
                    "tag": "lark_md",
                    "content": f"**堆栈**\n```\n{stack}\n```"
                }
            })
        
        # 操作按钮
        if message.action_url:
            elements.append({
                "tag": "action",
                "actions": [{
                    "tag": "button",
                    "text": {
                        "tag": "plain_text",
                        "content": message.action_text
                    },
                    "url": message.action_url,
                    "type": "primary"
                }]
            })
        
        # 构建卡片
        card = {
            "config": {"wide_screen_mode": True},
            "header": {
                "title": {
                    "tag": "plain_text",
                    "content": f"{emoji} {message.title}"
                },
                "template": color.value
            },
            "elements": elements
        }
        
        return {
            "msg_type": "interactive",
            "card": card
        }
    
    def _build_text_message(self, text: str) -> dict:
        """构建简单文本消息"""
        return {
            "msg_type": "text",
            "content": {"text": text}
        }
    
    def _post(self, payload: dict):
        """发送 HTTP POST 请求"""
        data = json.dumps(payload).encode("utf-8")
        req = Request(
            self.webhook_url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        
        try:
            with urlopen(req, timeout=self.timeout) as resp:
                result = json.loads(resp.read().decode("utf-8"))
                if result.get("code") != 0:
                    logger.warning("Lark API error: %s", result)
        except URLError as e:
            logger.error("Lark request failed: %s", e)
            raise
    
    # ============== 便捷方法 ==============
    
    def info(self, title: str, content: str, **kwargs):
        """发送信息通知"""
        self.send(LarkMessage(
            title=title,
            content=content,
            level=AlertLevel.INFO,
            **kwargs
        ))
    
    def warning(self, title: str, content: str, **kwargs):
        """发送警告通知"""
        self.send(LarkMessage(
            title=title,
            content=content,
            level=AlertLevel.WARNING,
            **kwargs
        ))
    
    def error(self, title: str, content: str, error: Optional[str] = None, **kwargs):
        """发送错误通知"""
        self.send(LarkMessage(
            title=title,
            content=content,
            level=AlertLevel.ERROR,
            error=error,
            **kwargs
        ))
    
    def critical(self, title: str, content: str, error: Optional[str] = None, **kwargs):
        """发送严重告警"""
        self.send(LarkMessage(
            title=title,
            content=content,
            level=AlertLevel.CRITICAL,
            error=error,
            **kwargs
        ))
    
    def exception(
        self, 
        title: str, 
        exception: Exception, 
        content: Optional[str] = None,
        trace_id: Optional[str] = None,
    ):
        """发送异常通知"""
        import traceback
        
        self.send(LarkMessage(
            title=title,
            content=content or "服务发生异常",
            level=AlertLevel.ERROR,
            error=str(exception),
            stack_trace=traceback.format_exc(),
            trace_id=trace_id,
        ))
    
    def service_start(self):
        """服务启动通知"""
        self.info(
            title=f"{self.service_name} 服务启动",
            content=f"服务已在 **{self.environment}** 环境启动",
            fields={
                "PID": str(os.getpid()),
                "Host": os.environ.get("HOSTNAME", "unknown"),
            }
        )
    
    def service_stop(self, reason: str = "正常关闭"):
        """服务停止通知"""
        self.warning(
            title=f"{self.service_name} 服务停止",
            content=f"服务已停止: {reason}",
        )
    
    def connection_error(self, target: str, error: str):
        """连接错误通知"""
        self.error(
            title=f"{self.service_name} 连接失败",
            content=f"无法连接到 **{target}**",
            error=error,
            fields={"目标": target}
        )
    
    def pool_exhausted(self, pool_name: str, stats: dict):
        """连接池耗尽告警"""
        self.critical(
            title=f"{self.service_name} 连接池耗尽",
            content=f"连接池 **{pool_name}** 已耗尽，请检查连接使用情况",
            fields={
                "活跃连接": str(stats.get("active", 0)),
                "最大连接": str(stats.get("max", 0)),
                "等待请求": str(stats.get("waiting", 0)),
            }
        )


# ============== 全局实例 ==============

_notifier: Optional[LarkNotifier] = None


def get_notifier() -> Optional[LarkNotifier]:
    """获取全局通知器"""
    return _notifier


def init_notifier() -> LarkNotifier:
    """初始化全局通知器"""
    global _notifier
    if _notifier is None:
        _notifier = LarkNotifier.from_env()
    return _notifier


def notify_error(title: str, content: str, **kwargs):
    """快捷方法：发送错误通知"""
    notifier = get_notifier()
    if notifier:
        notifier.error(title, content, **kwargs)


def notify_exception(title: str, exception: Exception, **kwargs):
    """快捷方法：发送异常通知"""
    notifier = get_notifier()
    if notifier:
        notifier.exception(title, exception, **kwargs)


# ============== 日志处理器 ==============

class LarkLogHandler(logging.Handler):
    """Lark 日志处理器
    
    将 ERROR 及以上级别的日志发送到 Lark
    """
    
    # 最多保留多少个 key (避免内存泄漏)
    MAX_CACHE_SIZE = 1000
    
    def __init__(
        self, 
        notifier: Optional[LarkNotifier] = None,
        min_level: int = logging.ERROR,
        rate_limit: float = 60.0,  # 同一消息最小间隔秒数
    ):
        super().__init__(level=min_level)
        self.notifier = notifier
        self.rate_limit = rate_limit
        self._last_sent: Dict[str, float] = {}
        self._lock = threading.Lock()
    
    def emit(self, record: logging.LogRecord):
        if not self.notifier or not self.notifier.enabled:
            return
        
        # 速率限制
        key = f"{record.name}:{record.lineno}:{record.msg[:50]}"
        with self._lock:
            now = time.time()
            if key in self._last_sent and now - self._last_sent[key] < self.rate_limit:
                return
            self._last_sent[key] = now
            
            # 防止内存泄漏：清理过期的 key
            if len(self._last_sent) > self.MAX_CACHE_SIZE:
                # 删除过期的 key (超过 rate_limit 时间的)
                expired_keys = [k for k, v in self._last_sent.items() if now - v > self.rate_limit]
                for k in expired_keys:
                    del self._last_sent[k]
                # 如果还是太多，删除最老的一半
                if len(self._last_sent) > self.MAX_CACHE_SIZE:
                    sorted_keys = sorted(self._last_sent.items(), key=lambda x: x[1])
                    for k, _ in sorted_keys[:len(sorted_keys) // 2]:
                        del self._last_sent[k]
        
        # 确定级别
        level = AlertLevel.ERROR
        if record.levelno >= logging.CRITICAL:
            level = AlertLevel.CRITICAL
        elif record.levelno >= logging.ERROR:
            level = AlertLevel.ERROR
        elif record.levelno >= logging.WARNING:
            level = AlertLevel.WARNING
        
        # 发送
        # 格式化异常堆栈（使用 logging.Formatter 的方法）
        stack_trace = None
        if record.exc_info:
            import traceback
            stack_trace = ''.join(traceback.format_exception(*record.exc_info))
        
        message = LarkMessage(
            title=f"日志告警: {record.name}",
            content=self.format(record),
            level=level,
            fields={
                "Logger": record.name,
                "File": f"{record.filename}:{record.lineno}",
            },
            error=str(record.exc_info[1]) if record.exc_info else None,
            stack_trace=stack_trace,
        )
        
        self.notifier.send(message)
