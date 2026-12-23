"""Translate a single Manager API dealer request into an immutable callback result."""

import logging
import time
from dataclasses import asdict, dataclass
from threading import Event, Lock

import MT5Manager as mt5
from mt5_utils import get_mt5_retcode_desc

logger = logging.getLogger(__name__)

PLACED = 10008
DONE = 10009
PARTIAL = 10010


@dataclass(frozen=True, slots=True)
class DealerAnswer:
    retcode: int
    order_id: int
    deal_id: int
    price: float
    volume_ext: int

    @classmethod
    def from_request(cls, request):
        return cls(
            retcode=int(request.ResultRetcode),
            order_id=int(request.ResultOrder),
            deal_id=int(request.ResultDeal),
            price=float(request.ResultPrice),
            volume_ext=int(request.ResultVolumeExt),
        )

    def outcome(self, *, pending: bool) -> dict:
        fields = asdict(self)
        if self.retcode == DONE or (pending and self.retcode == PLACED):
            return dict(fields, status="ok")
        if self.retcode == PLACED:
            message = "请求已受理，尚未确认成交，请核对订单和持仓"
        elif self.retcode == PARTIAL:
            message = "部分执行，请核对成交量，勿整笔重发"
        else:
            message = get_mt5_retcode_desc(self.retcode)
        return dict(fields, status="sink_exception", message=f"MT5 {self.retcode}: {message}")


class DealerSink:
    """One sink per DealerSend. Only the calling thread waits for completion."""

    def __init__(self):
        self._ready = Event()
        self.received_at = 0.0
        self._lock = Lock()
        self._answer: DealerAnswer | None = None

    def OnDealerResult(self, result):
        # 兼容旧回调。以 OnDealerAnswer 的 Result* 字段为准。
        pass

    def OnDealerAnswer(self, request):
        try:
            answer = DealerAnswer.from_request(request)
        except (AttributeError, TypeError, ValueError, OverflowError):
            logger.exception("Invalid dealer response; execution status is unknown")
            answer = None
        with self._lock:
            if not self._ready.is_set():
                self.received_at = time.perf_counter()
                self._answer = answer
                self._ready.set()

    def wait(self, timeout: float) -> DealerAnswer | None:
        return self._answer if self._ready.wait(timeout) else None


def send_dealer_request(api, fields: dict, wait_timeout: float) -> dict:
    order = mt5.MTRequest(api)
    for name, value in fields.items():
        setattr(order, name, value)

    sink = DealerSink()
    if not api.DealerSend(order, sink):
        return {"status": "send_failed"}
    answer = sink.wait(wait_timeout)
    if answer is None:
        try:
            api.DealerUnsubscribe(sink)
        except Exception:
            logger.exception("Could not unsubscribe from the expired dealer request")
        return {"status": "wait_timeout"}
    pending = fields["Action"] == int(mt5.MTRequest.EnTradeActions.TA_DEALER_ORD_PENDING)
    return answer.outcome(pending=pending)
