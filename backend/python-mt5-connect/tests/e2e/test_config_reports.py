#!/usr/bin/env python3

import os
import sys
from datetime import datetime

import grpc

_server_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "server")
_pb2_dir = os.path.join(_server_dir, "pb2")
if _server_dir not in sys.path:
    sys.path.insert(0, _server_dir)
if _pb2_dir not in sys.path:
    sys.path.insert(0, _pb2_dir)

from pb2 import admin_pb2, config_pb2, reports_pb2
from pb2 import mt5_service_pb2_grpc as rpc


def test_config_service(grpc_stub):
    print("\n" + "=" * 60)
    print("测试 ConfigService")
    print("=" * 60)

    print("\n1. GetServerConfig - 获取服务器配置")
    try:
        response = grpc_stub.GetServerConfig(config_pb2.GetServerConfigRequest())
        print(f"   返回码: {response.ret_code}")
        if response.ret_code == 0 and response.result:
            print(f"   配置 JSON 长度: {len(response.result.config_json)}")
        else:
            print(f"   错误: {response.ret_msg}")
    except grpc.RpcError as e:
        print(f"   gRPC错误: {e.code()} - {e.details()}")

    print("\n2. GetHolidays - 获取假期列表")
    try:
        response = grpc_stub.GetHolidays(config_pb2.GetHolidaysRequest())
        print(f"   返回码: {response.ret_code}")
        if response.ret_code == 0 and response.result:
            print(f"   假期数量: {len(response.result.holidays)}")
        else:
            print(f"   错误: {response.ret_msg}")
    except grpc.RpcError as e:
        print(f"   gRPC错误: {e.code()} - {e.details()}")

    print("\n3. GetRoutes - 获取路由配置")
    try:
        response = grpc_stub.GetRoutes(config_pb2.GetRoutesRequest())
        print(f"   返回码: {response.ret_code}")
        if response.ret_code == 0 and response.result:
            print(f"   路由数量: {len(response.result.routes)}")
        else:
            print(f"   错误: {response.ret_msg}")
    except grpc.RpcError as e:
        print(f"   gRPC错误: {e.code()} - {e.details()}")

    print("\n4. GetFeeders - 获取数据馈送配置")
    try:
        response = grpc_stub.GetFeeders(config_pb2.GetFeedersRequest())
        print(f"   返回码: {response.ret_code}")
        if response.ret_code == 0 and response.result:
            print(f"   馈送数量: {len(response.result.feeders)}")
        else:
            print(f"   错误: {response.ret_msg}")
    except grpc.RpcError as e:
        print(f"   gRPC错误: {e.code()} - {e.details()}")


def test_reports_service(grpc_stub):
    print("\n" + "=" * 60)
    print("测试 ReportsService")
    print("=" * 60)

    print("\n1. GetAccountSummary - 账户汇总统计")
    try:
        response = grpc_stub.GetAccountSummary(reports_pb2.GetAccountSummaryRequest(group=""))
        print(f"   返回码: {response.ret_code}")
        if response.ret_code == 0 and response.result:
            r = response.result
            print(f"   账户数量: {r.total_accounts} 余额={r.total_balance:,.2f} 权益={r.total_equity:,.2f}")
        else:
            print(f"   错误: {response.ret_msg}")
    except grpc.RpcError as e:
        print(f"   gRPC错误: {e.code()} - {e.details()}")

    print("\n2. GetCurrencySummary - 货币汇总")
    try:
        response = grpc_stub.GetCurrencySummary(reports_pb2.GetCurrencySummaryRequest())
        print(f"   返回码: {response.ret_code}")
        if response.ret_code == 0 and response.result:
            print(f"   货币种类: {len(response.result.stats)}")
            for stat in response.result.stats[:5]:
                print(f"     - {stat.currency}: 余额={stat.total_balance:,.2f}, 账户数={stat.account_count}")
        else:
            print(f"   错误: {response.ret_msg}")
    except grpc.RpcError as e:
        print(f"   gRPC错误: {e.code()} - {e.details()}")

    print("\n3. GetDailyReport - 日报")
    try:
        response = grpc_stub.GetDailyReport(
            reports_pb2.GetDailyReportRequest(date=int(datetime.now().timestamp()))
        )
        print(f"   返回码: {response.ret_code}")
        if response.ret_code == 0 and response.result:
            r = response.result
            dt = datetime.fromtimestamp(r.date) if r.date else datetime.now()
            print(
                f"   日期: {dt.strftime('%Y-%m-%d')} deals={r.total_deals} "
                f"volume_lots={r.total_volume_lots:,.2f} profit={r.total_profit:,.2f}"
            )
        else:
            print(f"   错误: {response.ret_msg}")
    except grpc.RpcError as e:
        print(f"   gRPC错误: {e.code()} - {e.details()}")

    print("\n4. GenerateReport - 生成自定义报表")
    try:
        to_time = int(datetime.now().timestamp())
        from_time = to_time - 86400
        response = grpc_stub.GenerateReport(
            reports_pb2.GenerateReportRequest(
                report_type="profit_loss",
                from_time=from_time,
                to_time=to_time,
            )
        )
        print(f"   返回码: {response.ret_code}")
        if response.ret_code == 0 and response.result:
            print(f"   report_id={response.result.report_id} bytes={len(response.result.data)}")
        else:
            print(f"   错误: {response.ret_msg}")
    except grpc.RpcError as e:
        print(f"   gRPC错误: {e.code()} - {e.details()}")

    print("\n5. GetSpreadConfig - 获取点差配置 (AdminService)")
    try:
        response = grpc_stub.GetSpreadConfig(admin_pb2.GetSpreadConfigRequest(symbol="EURUSD"))
        print(f"   返回码: {response.ret_code}")
        if response.ret_code == 0 and response.result:
            print(f"   点差记录数: {len(response.result.spreads)}")
        else:
            print(f"   错误: {response.ret_msg}")
    except grpc.RpcError as e:
        print(f"   gRPC错误: {e.code()} - {e.details()}")

    print("\n6. GetJournalLogs - 查询服务器日志")
    try:
        to_time = int(datetime.now().timestamp())
        from_time = to_time - 3600
        response = grpc_stub.GetJournalLogs(
            reports_pb2.GetJournalLogsRequest(from_time=from_time, to_time=to_time, level="info")
        )
        print(f"   返回码: {response.ret_code}")
        if response.ret_code == 0 and response.result:
            print(f"   日志条数: {len(response.result.entries)}")
        else:
            print(f"   错误: {response.ret_msg}")
    except grpc.RpcError as e:
        print(f"   gRPC错误: {e.code()} - {e.details()}")


def main():
    host = os.environ.get("MT5_HOST", "127.0.0.1")
    port = os.environ.get("MT5_PORT", "9001")
    channel = grpc.insecure_channel(f"{host}:{port}")
    stub = rpc.MT5ManagerStub(channel)
    try:
        test_config_service(stub)
        test_reports_service(stub)
    finally:
        channel.close()


if __name__ == "__main__":
    main()
