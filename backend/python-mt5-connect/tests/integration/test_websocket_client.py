#!/usr/bin/env python3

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
    if topics is None:
        topics = ["orders", "quotes", "configs"]
    
    print(f"\n{'='*60}")
    print(f"连接到 WebSocket 服务器: {uri}")
    print(f"用户ID: {user_id} (0=所有用户)")
    print(f"订阅主题: {', '.join(topics)}")
    print(f"{'='*60}\n")
    
    try:
        async with websockets.connect(uri, ping_interval=20, ping_timeout=10) as websocket:
            welcome = await websocket.recv()
            print(f"[欢迎消息] {welcome}\n")
            
            subscribe_msg = {
                "action": "subscribe",
                "topics": topics,
                "user_id": user_id,
            }
            await websocket.send(json.dumps(subscribe_msg))
            print(f"[发送] 订阅请求: {subscribe_msg}")
            
            confirmation = await websocket.recv()
            print(f"[接收] {confirmation}\n")
            
            print("开始接收实时通知（按 Ctrl+C 停止）...\n")
            
            message_count = 0
            async for message in websocket:
                try:
                    data = json.loads(message)
                    message_count += 1
                    
                    msg_type = data.get("type", "unknown")
                    timestamp = data.get("timestamp", 0)
                    dt = datetime.fromtimestamp(timestamp / 1000) if timestamp else datetime.now()
                    
                    if msg_type == "notification":
                        topic = data.get("topic", "")
                        notification_data = data.get("data", {})
                        
                        print(f"{'='*60}")
                        print(f"[通知 #{message_count}] {dt.strftime('%H:%M:%S.%f')[:-3]}")
                        print(f"主题: {topic}")
                        print(f"数据: {json.dumps(notification_data, indent=2, ensure_ascii=False)}")
                        print(f"{'='*60}\n")
                    
                    elif msg_type == "pong":
                        print(f"[心跳] {dt.strftime('%H:%M:%S')}")
                    
                    else:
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
    import argparse
    
    parser = argparse.ArgumentParser(description="MT5 WebSocket 客户端测试")
    parser.add_argument("--uri", default="ws://localhost:8765", 
                        help="WebSocket 服务器地址 (默认: ws://localhost:8765)")
    parser.add_argument("--user-id", type=int, default=0, 
                        help="用户ID，0表示接收所有用户的通知 (默认: 0)")
    parser.add_argument("--topics", nargs="+", default=["orders", "quotes", "configs"],
                        help="订阅的主题列表 (默认: orders quotes configs)")
    
    args = parser.parse_args()
    
    asyncio.run(websocket_client_demo(
        uri=args.uri,
        user_id=args.user_id,
        topics=args.topics,
    ))


if __name__ == "__main__":
    main()
