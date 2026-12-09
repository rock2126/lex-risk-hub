import { t } from "../i18n/locale";
import { Button, Input, Pagination, Table } from "antd";
import { dataMode } from "../api/mode";
import { useEffect, useState } from "react";
import { useResource } from "../api/client";
import type { Page, Row, Source } from "../api/types";
import { Failure, ResultTable } from "../components/Results";

import SourceStatus from "../components/SourceStatus";
import SourceEditor from "./SourceEditor";

export default function Sources({ editable }: { editable: boolean }) {
  const [editor, setEditor] = useState<{ source?: Source }>();
  const sources = useResource<(Source & { configured: boolean })[]>("/sources");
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
          scroll={{ x: 680 }}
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
            { title: t("状态"), render: (_, s) => <SourceStatus source={s} /> },
            ...(editable
              ? [
                  {
                    title: t("操作"),
                    key: "actions",
                    render: (_: unknown, s: Source) => (
                      <Button
                        size="small"
                        onClick={() => setEditor({ source: s })}
                      >
                        {t("编辑")}
                      </Button>
                    ),
                  },
                ]
              : []),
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
      {editor && (
        <SourceEditor
          source={editor.source}
          close={() => setEditor(undefined)}
          saved={(source) => {
            setId(source);
            setPage(1);
            setEditor(undefined);
            sources.reload();
          }}
        />
      )}
    </>
  );
}
