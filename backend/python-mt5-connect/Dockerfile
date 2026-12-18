FROM tobix/pywine:3.13 AS connector

WORKDIR /app

ADD requirements.txt .

# https://github.com/webcomics/pywine/issues/65
RUN wine python -m pip install -r requirements.txt

# 复制proto文件并生成gRPC代码
ADD proto/ ./proto/

# 生成 pb2 文件到 server/pb2 目录
RUN mkdir -p server/pb2 && \
    wine python -m grpc_tools.protoc \
        -I=proto \
        --python_out=server/pb2 \
        --grpc_python_out=server/pb2 \
        --pyi_out=server/pb2 \
        proto/common.proto \
        proto/admin.proto \
        proto/trade.proto \
        proto/async_trade.proto \
        proto/query.proto \
        proto/quotes.proto \
        proto/notification.proto \
        proto/monitoring.proto \
        proto/config.proto \
        proto/reports.proto \
        proto/mt5_service.proto && \
    # 修复导入路径 (Linux sed语法)
    cd server/pb2 && for f in *.py; do \
        sed -i 's/^import \([a-z_]*\)_pb2 as/from pb2 import \1_pb2 as/' "$f"; \
    done && \
    # 生成 __init__.py
    echo "# pb2 模块统一导出" > __init__.py && \
    echo "from .common_pb2 import *" >> __init__.py && \
    echo "from .admin_pb2 import *" >> __init__.py && \
    echo "from .trade_pb2 import *" >> __init__.py && \
    echo "from .async_trade_pb2 import *" >> __init__.py && \
    echo "from .query_pb2 import *" >> __init__.py && \
    echo "from .quotes_pb2 import *" >> __init__.py && \
    echo "from .notification_pb2 import *" >> __init__.py && \
    echo "from .monitoring_pb2 import *" >> __init__.py && \
    echo "from .config_pb2 import *" >> __init__.py && \
    echo "from .reports_pb2 import *" >> __init__.py && \
    echo "from .mt5_service_pb2 import DESCRIPTOR" >> __init__.py && \
    echo "from . import mt5_service_pb2_grpc" >> __init__.py

# Only application code. Keep the generated bindings and exclude developer credentials.
COPY server/ ./server/

FROM connector AS risk-reader
ENTRYPOINT ["wine", "python", "server/risk_reader.py"]

FROM connector AS manager-api
COPY requirements-optional.txt .
RUN wine python -m pip install -r requirements-optional.txt
CMD ["wine", "python", "server/server.py"]
