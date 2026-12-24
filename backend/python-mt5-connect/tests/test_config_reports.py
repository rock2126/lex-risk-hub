#!/usr/bin/env python3

import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

import grpc
import pb2 as pb
from pb2.mt5_service_pb2_grpc import MT5ManagerStub


def test_config_service(stub):
    print("\n" + "=" * 60)
    print("测试 ConfigService")
    print("=" * 60)

    print("\n1. GetServerConfig - 获取服务器配置")
    try:
        response = stub.GetServerConfig(pb.GetServerConfigRequest())
        print(f"   返回码: {response.ret_code}")
        if response.ret_code == 0 and response.result:
            print(f"   config_json length: {len(response.result.config_json)}")
        else:
            print(f"   错误: {response.ret_msg}")
    except grpc.RpcError as e:
        print(f"   gRPC错误: {e.code()} - {e.details()}")

    print("\n2. GetHolidays - 获取假期列表")
    try:
        response = stub.GetHolidays(pb.GetHolidaysRequest())
        print(f"   返回码: {response.ret_code}")
        if response.ret_code == 0 and response.result:
            print(f"   假期数量: {len(response.result.holidays)}")
        else:
            print(f"   错误: {response.ret_msg}")
    except grpc.RpcError as e:
        print(f"   gRPC错误: {e.code()} - {e.details()}")

    print("\n3. GetRoutes - 获取路由配置")
    try:
        response = stub.GetRoutes(pb.GetRoutesRequest())
        print(f"   返回码: {response.ret_code}")
        if response.ret_code == 0 and response.result:
            print(f"   路由数量: {len(response.result.routes)}")
        else:
            print(f"   错误: {response.ret_msg}")
    except grpc.RpcError as e:
        print(f"   gRPC错误: {e.code()} - {e.details()}")

    print("\n4. GetFeeders - 获取数据馈送配置")
    try:
        response = stub.GetFeeders(pb.GetFeedersRequest())
        print(f"   返回码: {response.ret_code}")
        if response.ret_code == 0 and response.result:
            print(f"   馈送数量: {len(response.result.feeders)}")
        else:
            print(f"   错误: {response.ret_msg}")
    except grpc.RpcError as e:
        print(f"   gRPC错误: {e.code()} - {e.details()}")


def test_reports_service(stub):
    print("\n" + "=" * 60)
    print("测试 ReportsService")
    print("=" * 60)

    print("\n1. GetAccountSummary - 账户汇总统计")
    try:
        response = stub.GetAccountSummary(pb.GetAccountSummaryRequest(group=""))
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
        response = stub.GetCurrencySummary(pb.GetCurrencySummaryRequest())
        print(f"   返回码: {response.ret_code}")
        if response.ret_code == 0 and response.result:
            print(f"   货币种类: {len(response.result.stats)}")
        else:
            print(f"   错误: {response.ret_msg}")
    except grpc.RpcError as e:
        print(f"   gRPC错误: {e.code()} - {e.details()}")

    print("\n3. GetDailyReport - 日报")
    try:
        response = stub.GetDailyReport(pb.GetDailyReportRequest(date=int(datetime.now().timestamp())))
        print(f"   返回码: {response.ret_code}")
        if response.ret_code == 0 and response.result:
            r = response.result
            print(f"   deals={r.total_deals} volume_lots={r.total_volume_lots:,.2f} profit={r.total_profit:,.2f}")
        else:
            print(f"   错误: {response.ret_msg}")
    except grpc.RpcError as e:
        print(f"   gRPC错误: {e.code()} - {e.details()}")

    print("\n4. GenerateReport - 生成自定义报表")
    try:
        to_time = int(datetime.now().timestamp())
        from_time = to_time - 86400
        response = stub.GenerateReport(
            pb.GenerateReportRequest(report_type="profit_loss", from_time=from_time, to_time=to_time)
        )
        print(f"   返回码: {response.ret_code}")
        if response.ret_code == 0 and response.result:
            print(f"   report_id={response.result.report_id}")
        else:
            print(f"   错误: {response.ret_msg}")
    except grpc.RpcError as e:
        print(f"   gRPC错误: {e.code()} - {e.details()}")

    print("\n5. GetSpreadConfig - 获取点差配置 (AdminService)")
    try:
        response = stub.GetSpreadConfig(pb.GetSpreadConfigRequest(symbol="EURUSD"))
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
        response = stub.GetJournalLogs(
            pb.GetJournalLogsRequest(from_time=from_time, to_time=to_time, level="info")
        )
        print(f"   返回码: {response.ret_code}")
        if response.ret_code == 0 and response.result:
            print(f"   日志条数: {len(response.result.entries)}")
        else:
            print(f"   错误: {response.ret_msg}")
    except grpc.RpcError as e:
        print(f"   gRPC错误: {e.code()} - {e.details()}")


def main():
    host = os.environ.get("MT5_GRPC_HOST", "localhost")
    port = os.environ.get("MT5_GRPC_PORT", "50051")
    channel = grpc.insecure_channel(f"{host}:{port}")
    stub = MT5ManagerStub(channel)
    try:
        test_config_service(stub)
        test_reports_service(stub)
    finally:
        channel.close()


if __name__ == "__main__":
    main()
