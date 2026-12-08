import { t } from "../i18n/locale";
import { Button, Table } from "antd";
import { useResource } from "../api/client";
import type { Source } from "../api/types";
import { Failure } from "../components/Results";
import SourceStatus from "../components/SourceStatus";
export default function EngineStatus() {
  const data = useResource<
    (Source & {
      configured: boolean;
      quoteFeed?: {
        state: string;
        subscribed: number;
        symbols: { symbol: string; state: string; lastTickMs?: number }[];
      };
      historyPartitions?: {
        partitionName: string;
        lastDeal: string;
        throughDeal: string;
        complete: boolean;
      }[];
    })[]
  >("/sources");
  return (
    <>
      <div className="heading">
        <h1>{t("引擎状态")}</h1>
        <Button onClick={data.reload}>{t("刷新")}</Button>
      </div>
      <Failure error={data.error} retry={data.reload} />
      <div className="panel">
        <Table
          rowKey="id"
          size="small"
          loading={data.loading}
          dataSource={data.data}
          pagination={false}
          scroll={{ x: 760 }}
          columns={[
            { title: t("数据源"), dataIndex: "name" },
            { title: t("平台"), dataIndex: "platform" },
            ...(data.data?.some((s) => s.quoteFeed)
              ? [
                  {
                    title: t("行情订阅"),
                    key: "quotes",
                    render: (
                      _: unknown,
                      s: NonNullable<typeof data.data>[number],
                    ) => {
                      const feed = s.quoteFeed;
                      if (!feed) return null;
                      return (
                        <details>
                          <summary>
                            {feed.state} · {feed.subscribed} /{" "}
                            {feed.symbols.length}
                          </summary>
                          {feed.symbols.map((row) => (
                            <div key={row.symbol}>
                              {row.symbol} ·{" "}
                              {row.state === "UNAVAILABLE"
                                ? t("终端不支持")
                                : row.lastTickMs
                                  ? new Date(row.lastTickMs).toISOString()
                                  : t("等待首笔报价")}
                            </div>
                          ))}
                        </details>
                      );
                    },
                  },
                ]
              : []),
            ...(data.data?.some((s) => s.historyPartitions?.length)
              ? [
                  {
                    title: t("历史成交同步"),
                    key: "history",
                    render: (
                      _: unknown,
                      s: NonNullable<typeof data.data>[number],
                    ) =>
                      s.historyPartitions?.map((p) => (
                        <div key={p.partitionName}>
                          {p.partitionName} ·{" "}
                          {p.complete
                            ? t("已完成")
                            : p.lastDeal + " / " + p.throughDeal}
                        </div>
                      )),
                  },
                ]
              : []),
            {
              title: t("状态"),
              render: (_, source) => <SourceStatus source={source} />,
            },
            {
              title: t("上次成功采集（UTC）"),
              dataIndex: "lastSuccessAt",
              render: (v) => v ?? "—",
            },
            {
              title: t("最近源数据（UTC）"),
              dataIndex: "sourceAsOf",
              render: (v) => v ?? "—",
            },
            {
              title: t("最近错误"),
              dataIndex: "lastError",
              render: (v) => v ?? "—",
            },
          ]}
        />
      </div>
    </>
  );
}
