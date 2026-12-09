import { t } from "../i18n/locale";
import { Button, Input, Pagination, Table } from "antd";
import { dataMode } from "../api/mode";
import { useEffect, useState } from "react";
import { useResource } from "../api/client";
import type { Page, Row, Source } from "../api/types";
import { Failure, ResultTable } from "../components/Results";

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
  const [id, setId] = useState<number>();
  const sourceId = id ?? (demo ? sources.data?.[0]?.id : 103);
  const [page, setPage] = useState(1);
  const selected = sources.data?.find((s) => s.id === sourceId);
  const snapshot = useResource<Page<{ kind: string; data: Row }>>(
    demo || !sourceId || sourceId === 103 || selected?.intake === "api"
      ? null
      : "/sources/" + sourceId + "/snapshot?page=" + page,
  );
  const rows =
    snapshot.data?.rows.map((r) => ({ kind: r.kind, ...r.data })) || [];
  useEffect(() => {
    if (demo || selected?.intake !== "mt5-manager") return;
    const timer = window.setInterval(() => { sources.reload(); snapshot.reload(); }, 5000);
    return () => window.clearInterval(timer);
  }, [demo, selected?.intake, sources.reload, snapshot.reload]);
  return (
    <>
      <div className="heading">
        <h1>{t("实时数据源")}</h1>
        <div>
          <Button
            onClick={() => {
              sources.reload();
              snapshot.reload();
            }}
          >
            {t("刷新")}
          </Button>
        </div>
      </div>
      <Failure error={sources.error || snapshot.error} />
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
        <Table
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
              render: (_, s) => (
                <Button
                  type="link"
                  onClick={() => {
                    setId(s.id);
                    setPage(1);
                  }}
                >
                  {s.name}
                </Button>
              ),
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
        <div className="table-toolbar">
          <strong>{selected?.name}</strong>
        </div>
        <p>
          {t("最近成功采集（UTC）")}
          {selected?.lastSuccessAt || "—"}
        </p>
        {selected?.intake === "mt5-manager" && <p>
          Manager API · {selected.serverName} · {selected.managerEndpoint} · {selected.streamState}
        </p>}
        {selected?.intake === "api" ? (
          <p>
            {t("事件接收地址")}{" "}
            <code>
              POST /api/sources/{selected.id}/events?mode={dataMode()}
            </code>
          </p>
        ) : demo ? (
          <>
            <p>
              {selected?.name} · {selected?.platform}
            </p>
            <Button href="#/products">{t("产品目录")}</Button>{" "}
            <Button href="#/accounts">{t("交易账户")}</Button>
          </>
        ) : sourceId === 103 ? (
          <>
            <p>
              {t("最近成交或持仓更新时间（UTC）")}
              {selected?.sourceAsOf || "—"}
            </p>
            <Button href="#/accounts">{t("查看交易账户")}</Button>{" "}
            <Button href="#/hub-open">{t("查看持仓")}</Button>{" "}
            <Button href="#/mt5-deals">{t("查看成交")}</Button>
          </>
        ) : (
          <>
            <ResultTable
              rows={rows}
              fields={[...new Set(rows.flatMap(Object.keys))]}
              showDetail={false}
              loading={snapshot.loading}
            />
            <Pagination
              className="pager"
              current={page}
              pageSize={50}
              showSizeChanger={false}
              total={snapshot.data?.total || 0}
              onChange={setPage}
            />
          </>
        )}
      </div>
    </>
  );
}
