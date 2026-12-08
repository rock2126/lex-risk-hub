import json
import logging
import sys
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterable, Optional, Tuple, Union

from google.protobuf.json_format import MessageToJson
from google.protobuf.message import Message

_trade_id_var: ContextVar[str] = ContextVar("trade_id", default="-")
_CONFIGURED = False


class _TradeContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:  # pragma: no cover - trivial
        record.trade_id = _trade_id_var.get("-")
        return True


def configure_console_logging(level: int = logging.INFO) -> None:
    """
    Configure root logging to stream to stdout and display the trade id context.
    The function is idempotent in case of repeated imports.
    """
    global _CONFIGURED
    if _CONFIGURED:
        return

    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(level)
    handler.addFilter(_TradeContextFilter())
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] trade=%(trade_id)s %(name)s: %(message)s"
    )
    handler.setFormatter(formatter)

    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()
    root.addHandler(handler)

    _CONFIGURED = True


def _generate_trade_id() -> str:
    timestamp = int(time.time() * 1000)
    suffix = uuid.uuid4().hex[:8]
    return f"trade-{timestamp}-{suffix}"


def _metadata_to_dict(
    metadata: Optional[Iterable[Union[Tuple[str, str], object]]]
) -> dict:
    meta_dict = {}
    if not metadata:
        return meta_dict

    for item in metadata:
        key: Optional[str] = None
        value: Optional[str] = None
        if isinstance(item, tuple):
            key, value = item
        else:
            key = getattr(item, "key", None)
            value = getattr(item, "value", None)
        if key is None or value is None:
            continue
        if isinstance(value, bytes):
            try:
                value = value.decode()
            except Exception:  # pragma: no cover - defensive
                value = value.hex()
        meta_dict[key.lower()] = value

    return meta_dict


def resolve_trade_id(request=None, context=None) -> str:
    """
    Try to reuse the trade id supplied either via protobuf fields or gRPC metadata.
    Falls back to generating a unique id when nothing is provided.
    """
    candidate = None
    for attr in ("trade_id", "tradeId", "tradeid"):
        if request is None:
            break
        candidate = getattr(request, attr, None)
        if candidate:
            break

    if not candidate and context is not None:
        metadata = _metadata_to_dict(context.invocation_metadata())
        for key in ("trade-id", "x-trade-id", "x-tradeid", "tradeid"):
            if key in metadata and metadata[key]:
                candidate = metadata[key]
                break

    if candidate is None or (isinstance(candidate, str) and candidate.strip() == ""):
        candidate = _generate_trade_id()

    return str(candidate)


@contextmanager
def trade_logging_context(trade_id: Optional[str] = None):
    """
    Context manager that binds the given trade id (or generates one) to every log record.
    """
    resolved = trade_id or _generate_trade_id()
    token = _trade_id_var.set(resolved)
    try:
        yield resolved
    finally:
        _trade_id_var.reset(token)


def current_trade_id() -> str:
    return _trade_id_var.get("-")


def proto_to_json(message: Optional[Message]) -> str:
    if message is None:
        return ""
    return MessageToJson(message, preserving_proto_field_name=True)


def log_proto(logger: logging.Logger, level: int, template: str, *args, proto: Optional[Message] = None):
    """
    Helper for logging protobuf messages as JSON.
    Example:
        log_proto(logger, logging.INFO, "GetUser success login=%s payload=%s", request.login, proto=response)
    """
    payload = proto_to_json(proto)
    logger.log(level, template, *args, payload)


def object_to_json(obj) -> str:
    if obj is None:
        return ""
    if isinstance(obj, (dict, list, tuple)):
        return json.dumps(obj, ensure_ascii=False, default=str)

    data = {}
    for attr in dir(obj):
        if attr.startswith("_"):
            continue
        try:
            value = getattr(obj, attr)
        except AttributeError:
            continue
        if callable(value):
            continue
        if isinstance(value, (bytes, bytearray)):
            try:
                value = value.decode()
            except Exception:
                value = value.hex()
        data[attr] = value

    return json.dumps(data, ensure_ascii=False, default=str)


def log_object(logger: logging.Logger, level: int, template: str, *args, obj=None):
    payload = object_to_json(obj)
    logger.log(level, template, *args, payload)


