# generate_grpc.py
import subprocess
import sys
import os
import re


def fix_imports(pb2_dir):
    """修复 pb2 文件的导入路径，改为相对导入"""
    import_pattern = re.compile(r'^import (\w+_pb2) as (\w+)$', re.MULTILINE)
    
    for filename in os.listdir(pb2_dir):
        if filename.endswith('_pb2.py') or filename.endswith('_pb2_grpc.py'):
            filepath = os.path.join(pb2_dir, filename)
            with open(filepath, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # 替换 import xxx_pb2 as yyy 为 from . import xxx_pb2 as yyy
            new_content = import_pattern.sub(r'from . import \1 as \2', content)
            
            if new_content != content:
                with open(filepath, 'w', encoding='utf-8') as f:
                    f.write(new_content)
                print(f"   🔧 修复导入: {filename}")


def generate_grpc():
    """生成所有 proto 文件的 gRPC 代码"""
    
    # 确保输出目录存在
    os.makedirs("./server/pb2", exist_ok=True)
    
    # 所有需要编译的 proto 文件（按依赖顺序）
    proto_files = [
        "proto/common.proto",
        "proto/admin.proto",
        "proto/trade.proto",
        "proto/async_trade.proto",
        "proto/query.proto",
        "proto/quotes.proto",
        "proto/notification.proto",
        "proto/monitoring.proto",
        "proto/config.proto",
        "proto/reports.proto",
        "proto/mt5_service.proto",  # 主服务，必须最后编译
    ]
    
    print("=" * 60)
    print("开始生成 gRPC 代码")
    print("=" * 60)
    
    success_count = 0
    
    for proto_file in proto_files:
        if not os.path.exists(proto_file):
            print(f"⚠️  跳过: {proto_file} (文件不存在)")
            continue
        
        command = [
            sys.executable, "-m", "grpc_tools.protoc",
            "-I./proto",
            "--python_out=./server/pb2",
            "--grpc_python_out=./server/pb2",
            "--pyi_out=./server/pb2",
            proto_file
        ]
        
        print(f"\n📝 编译: {proto_file}")
        
        try:
            result = subprocess.run(command, check=True, capture_output=True, text=True)
            print(f"   ✅ 成功")
            success_count += 1
            if result.stdout:
                print(f"   {result.stdout}")
        except subprocess.CalledProcessError as e:
            print(f"   ❌ 失败:")
            print(f"   {e.stderr}")
            sys.exit(1)
    
    # 修复导入路径
    print("\n🔧 修复 pb2 导入路径...")
    fix_imports("./server/pb2")
    
    print("\n" + "=" * 60)
    print(f"✅ gRPC 代码生成完成! ({success_count}/{len(proto_files)} 个文件)")
    print("=" * 60)


if __name__ == "__main__":
    generate_grpc()