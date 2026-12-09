import { t } from "../i18n/locale";
import { Button, Input, Table } from "antd";
import { dataMode } from "../api/mode";
import { useEffect, useState } from "react";
import { useResource } from "../api/client";
import type { Source } from "../api/types";
import { Failure } from "../components/Results";

import SourceStatus from "../components/SourceStatus";

type SourceRecord = Source & {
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
};

export default function Sources() {
  const sources = useResource<SourceRecord[]>("/sources");
  const demo = dataMode() === "demo";
  const [search, setSearch] = useState("");
  const hasManagerSources = Boolean(
    sources.data?.some((source) => source.intake === "mt5-manager"),
  );
  useEffect(() => {
    if (demo || !hasManagerSources) return;
    const timer = window.setInterval(sources.reload, 5000);
    return () => window.clearInterval(timer);
  }, [demo, hasManagerSources, sources.reload]);
  return (
    <>
      <div className="heading">
        <h1>{t("实时数据源")}</h1>
        <div>
          <Button onClick={sources.reload}>{t("刷新")}</Button>
        </div>
      </div>
      <Failure error={sources.error} retry={sources.reload} />
      <div className="panel">
        <div className="table-toolbar">
          <Input.Search
            style={{ maxWidth: 300 }}
            allowClear
            placeholder={t("搜索数据源")}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <Table<SourceRecord>
          size="small"
          rowKey="id"
          loading={sources.loading}
          pagination={false}
          scroll={{ x: 1120 }}
          dataSource={sources.data?.filter((s) =>
            (s.name + " " + (s.serverName ?? "") + " " + s.platform + " " + s.id)
              .toLowerCase()
              .includes(search.trim().toLowerCase()),
          )}
          columns={[
            { title: "ID", dataIndex: "id" },
            {
              title: t("数据源"),
              dataIndex: "name",
              render: (name: string) => name,
            },
            { title: t("平台"), dataIndex: "platform" },
            { title: t("服务器名称"), dataIndex: "serverName", render: (value) => value || "—" },
            { title: t("规则"), dataIndex: "ruleCount" },
            { title: t("告警"), dataIndex: "alertCount" },
            ...(sources.data?.some((s) => s.quoteFeed)
              ? [
                  {
                    title: t("行情订阅"),
                    key: "quotes",
                    render: (_: unknown, s: SourceRecord) => {
                      const feed = s.quoteFeed;
                      if (!feed) return "—";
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
            ...(sources.data?.some((s) => s.historyPartitions?.length)
              ? [
                  {
                    title: t("历史成交同步"),
                    key: "history",
                    render: (_: unknown, s: SourceRecord) =>
                      s.historyPartitions?.length
                        ? s.historyPartitions.map((p) => (
                            <div key={p.partitionName}>
                              {p.partitionName} ·{" "}
                              {p.complete
                                ? t("已完成")
                                : p.lastDeal + " / " + p.throughDeal}
                            </div>
                          ))
                        : "—",
                  },
                ]
              : []),
            { title: t("状态"), render: (_, s) => <SourceStatus source={s} /> },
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
