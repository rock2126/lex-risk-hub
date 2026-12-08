#!/bin/bash

# 生成所有 proto 文件的 gRPC 代码
echo "开始生成 gRPC 代码..."

# 确保输出目录存在
mkdir -p ./server/pb2

# 编译所有 proto 文件（按依赖顺序）
PROTO_FILES=(
  "proto/common.proto"
  "proto/admin.proto"
  "proto/trade.proto"
  "proto/async_trade.proto"
  "proto/query.proto"
  "proto/quotes.proto"
  "proto/notification.proto"
  "proto/monitoring.proto"
  "proto/config.proto"
  "proto/reports.proto"
  "proto/mt5_service.proto"
)

for proto_file in "${PROTO_FILES[@]}"; do
  if [ -f "$proto_file" ]; then
    echo "编译: $proto_file"
    python -m grpc_tools.protoc \
      -I./proto \
      --python_out=./server/pb2 \
      --grpc_python_out=./server/pb2 \
      --pyi_out=./server/pb2 \
      "$proto_file"
    
    if [ $? -ne 0 ]; then
      echo "❌ 编译失败: $proto_file"
      exit 1
    fi
  else
    echo "⚠️  文件不存在: $proto_file"
  fi
done

echo "✅ gRPC 代码生成完成"