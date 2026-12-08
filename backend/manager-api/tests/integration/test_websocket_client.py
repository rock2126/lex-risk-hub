#!/usr/bin/env python3
"""WebSocket 客户端测试脚本

这是一个手动测试脚本，用于连接到 MT5 WebSocket 服务器并接收实时通知。
不是自动化测试，需要手动运行：python test_websocket_client.py

注意：此文件不会被 pytest 自动收集，因为 async 函数不是测试。
"""

import asyncio
import json
import sys
from datetime import datetime

try:
    import websockets
except ImportError:
    print("Please install websockets: pip install websockets")
    sys.exit(1)


async def websocket_client_demo(uri="ws://localhost:8765", user_id=0, topics=None):
    """测试 WebSocket 客户端
    
    Args:
        uri: WebSocket 服务器地址
        user_id: 用户ID（0表示接收所有用户的通知）
        topics: 订阅的主题列表 (orders, quotes, configs等)
    """
    if topics is None:
        topics = ["orders", "quotes", "configs"]
    
    print(f"\n{'='*60}")
    print(f"连接到 WebSocket 服务器: {uri}")
    print(f"用户ID: {user_id} (0=所有用户)")
    print(f"订阅主题: {', '.join(topics)}")
    print(f"{'='*60}\n")
    
    try:
        async with websockets.connect(uri, ping_interval=20, ping_timeout=10) as websocket:
            # 1. 接收欢迎消息
            welcome = await websocket.recv()
            print(f"[欢迎消息] {welcome}\n")
            
            # 2. 发送订阅请求
            subscribe_msg = {
                "action": "subscribe",
                "topics": topics,
                "user_id": user_id,
            }
            await websocket.send(json.dumps(subscribe_msg))
            print(f"[发送] 订阅请求: {subscribe_msg}")
            
            # 3. 接收订阅确认
            confirmation = await websocket.recv()
            print(f"[接收] {confirmation}\n")
            
            print("开始接收实时通知（按 Ctrl+C 停止）...\n")
            
            # 4. 接收实时通知
            message_count = 0
            async for message in websocket:
                try:
                    data = json.loads(message)
                    message_count += 1
                    
                    msg_type = data.get("type", "unknown")
                    timestamp = data.get("timestamp", 0)
                    dt = datetime.fromtimestamp(timestamp / 1000) if timestamp else datetime.now()
                    
                    if msg_type == "notification":
                        # 业务通知
                        topic = data.get("topic", "")
                        notification_data = data.get("data", {})
                        
                        print(f"{'='*60}")
                        print(f"[通知 #{message_count}] {dt.strftime('%H:%M:%S.%f')[:-3]}")
                        print(f"主题: {topic}")
                        print(f"数据: {json.dumps(notification_data, indent=2, ensure_ascii=False)}")
                        print(f"{'='*60}\n")
                    
                    elif msg_type == "pong":
                        # 心跳响应
                        print(f"[心跳] {dt.strftime('%H:%M:%S')}")
                    
                    else:
                        # 其他消息
                        print(f"[{msg_type}] {message}")
                
                except json.JSONDecodeError:
                    print(f"[错误] 无效的JSON: {message}")
                except Exception as e:
                    print(f"[错误] 处理消息失败: {e}")
    
    except websockets.exceptions.ConnectionClosed as e:
        print(f"\n连接关闭: {e}")
    except KeyboardInterrupt:
        print(f"\n用户中断，共接收 {message_count} 条消息")
    except Exception as e:
        print(f"\n错误: {e}")
        import traceback
        traceback.print_exc()


def main():
    """主函数"""
    import argparse
    
    parser = argparse.ArgumentParser(description="MT5 WebSocket 客户端测试")
    parser.add_argument("--uri", default="ws://localhost:8765", 
                        help="WebSocket 服务器地址 (默认: ws://localhost:8765)")
    parser.add_argument("--user-id", type=int, default=0, 
                        help="用户ID，0表示接收所有用户的通知 (默认: 0)")
    parser.add_argument("--topics", nargs="+", default=["orders", "quotes", "configs"],
                        help="订阅的主题列表 (默认: orders quotes configs)")
    
    args = parser.parse_args()
    
    # 运行异步客户端
    asyncio.run(websocket_client_demo(
        uri=args.uri,
        user_id=args.user_id,
        topics=args.topics,
    ))


if __name__ == "__main__":
    main()
