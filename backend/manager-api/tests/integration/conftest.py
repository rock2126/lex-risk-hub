# -*- coding: utf-8 -*-
"""integration 目录专用配置

Redis all-in-one：优先探测真实 Redis（REDIS_HOST/REDIS_PORT，默认 localhost:6379，
如 CI 的 redis:7 service 容器），不可达时自动在本进程内起 fakeredis TcpFakeServer
兜底并改写 REDIS_HOST/REDIS_PORT，使集成测试无需 Docker / 本地 Redis 即可运行。
"""
import os
import socket
import threading

import pytest


def _redis_reachable(host: str, port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


@pytest.fixture(scope="session", autouse=True)
def ensure_redis():
    """确保有可用的 Redis：真实实例优先，进程内 fakeredis 兜底"""
    host = os.environ.get("REDIS_HOST", "localhost")
    port = int(os.environ.get("REDIS_PORT", "6379"))

    if _redis_reachable(host, port):
        yield f"redis://{host}:{port}"
        return

    from fakeredis import TcpFakeServer

    server = TcpFakeServer(("127.0.0.1", 0), server_type="redis")
    actual_port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    os.environ["REDIS_HOST"] = "127.0.0.1"
    os.environ["REDIS_PORT"] = str(actual_port)

    yield f"fakeredis://127.0.0.1:{actual_port}"

    server.shutdown()
