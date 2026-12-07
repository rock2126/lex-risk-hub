import {
  positionCaptions,
  positionCell,
  positionFields,
} from "../pages/analytics/reportNumbers";
import {
  eodCaptions,
  eodCell,
  eodColumns,
} from "../pages/analytics/endOfDayCells";
import { t } from "../i18n/locale";
import { Button, Form, Input, Pagination, Select, Space, Spin } from "antd";
import { DownloadOutlined, ReloadOutlined } from "@ant-design/icons";
import { lazy, Suspense, useState } from "react";
import { apiUrl } from "../api/mode";
import { useResource } from "../api/client";
import type { Section, Page, Row } from "../api/types";

import ReportChart from "./ReportChart";
import { accountPage, Failure, ResultTable } from "./Results";
const PositionBoard = lazy(() =>
  import("../pages/analytics/PositionBoard").then((m) => ({
    default: m.PositionBoard,
  })),
);
const LedgerBoard = lazy(() =>
  import("../pages/analytics/PositionBoard").then((m) => ({
    default: m.LedgerBoard,
  })),
);
const keys: Record<string, string[]> = {
  server: ["server", "platform"],
  login: ["login"],
  symbol: ["symbol", "coreSymbol"],
  group: ["group", "groupName"],
  groups: ["group", "groupName"],
  direction: ["direction"],
  currency: ["currency", "ccy"],
  name: ["name"],
  comment: ["comment"],
  commentNot: ["comment"],
  kind: ["kind"],
  openFrom: ["openTimeUtc", "openTime"],
  openTo: ["openTimeUtc", "openTime"],
  holdOp: ["closeTimeUtc"],
  holdSecs: ["closeTimeUtc"],
  from: [
    "date",
    "day",
    "openTimeUtc",
    "dealTimeUtc",
    "closeTimeUtc",
    "snapshotDate",
    "triggerAtUtc",
  ],
  to: [
    "date",
    "day",
    "openTimeUtc",
    "dealTimeUtc",
    "closeTimeUtc",
    "snapshotDate",
    "triggerAtUtc",
  ],
};
const names: Record<string, string> = {
  server: t("服务器"),
  login: t("账号"),
  symbol: t("品种"),
  group: t("账户组掩码"),
  groups: t("指定账户组"),
  book: t("A/B 分仓"),
  direction: t("交易方向"),
  name: t("客户姓名包含"),
  currency: t("币种"),
  kind: t("流水类型"),
  comment: t("备注包含"),
  commentNot: t("备注排除"),
  openFrom: t("开仓起始日"),
  openTo: t("开仓截止日"),
  holdOp: t("持仓时长条件"),
  holdSecs: t("持仓秒数"),
  from: t("起始日期"),
  to: t("截止日期"),
  keyword: t("关键词"),
  fromAt: t("起始时间（UTC）"),
  toAt: t("截止时间（UTC）"),
};

const choices: Record<string, [string, string][]> = {
  direction: [
    ["Buy", t("买入")],
    ["Sell", t("卖出")],
  ],
  book: [
    ["a", t("A 仓")],
    ["b", t("B 仓")],
    ["hybrid", "Hybrid"],
    ["unruled", t("未分配")],
  ],
  holdOp: [
    ["gt", ">"],
    ["ge", "≥"],
    ["eq", "="],
    ["le", "≤"],
    ["lt", "<"],
  ],
  kind: [
    ["deposit", t("外部入金")],
    ["withdraw", t("外部出金")],
    ["refund_wd", t("出金退款")],
    ["transfer_in", t("转入")],
    ["transfer_out", t("转出")],
    ["refund_tf", t("转账退款")],
    ["transfer", t("历史转账")],
    ["other", t("其他")],
    ["credit", t("信用")],
  ],
};
const dates = new Set(["from", "to", "openFrom", "openTo"]);

export default function SectionView({
  section,
  category,
  fixed = {},
  enabled = true,
  initialFilters = {},
}: {
  section: Section;
  category?: string;
  fixed?: Record<string, string>;
  enabled?: boolean;
  initialFilters?: Record<string, string>;
}) {
  const [filters, setFilters] =
    useState<Record<string, string>>(initialFilters);
  const eod = section.dataset === "hub-eodpos" && section.name === "rows";
  const tradeBoard =
    section.name === "positions" &&
    ["hub-open", "hub-report"].includes(section.dataset);
  const dealerColumns = tradeBoard || eod;
  const closed = section.dataset === "hub-report";
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(dealerColumns ? 1000 : 50);
  const [sort, setSort] = useState<{ key: string; order: "asc" | "desc" }>({
    key: tradeBoard && closed ? "closeTimeUtc" : "",
    order: tradeBoard && closed ? "desc" : "asc",
  });
  const [form] = Form.useForm();
  const base = "/reports/" + section.dataset + "/" + section.name;
  const servers = useResource<string[]>(
    keys.server.some((k) => section.fields.includes(k)) && !("server" in fixed)
      ? base + "/server-options"
      : null,
  );
  const applied = {
    ...filters,
    ...fixed,
    ...(category ? { category } : {}),
    ...(sort.key ? { sort: sort.key, directionOrder: sort.order } : {}),
  };
  const query = new URLSearchParams(applied);
  const result = useResource<Page<Row>>(
    enabled
      ? base +
          "?" +
          new URLSearchParams({
            ...applied,
            page: String(page),
            size: String(size),
          })
      : null,
  );
  function search(values: Record<string, string>) {
    setPage(1);
    setFilters(
      Object.fromEntries(
        Object.entries(values)
          .filter(([, value]) => value?.trim())
          .map(([key, value]) => [key, value.trim()]),
      ),
    );
  }
  const balanceRows =
    section.dataset === "hub-balance" && section.name === "rows";
  const fields = [
    "keyword",
    ...Object.keys(keys).filter((key) =>
      keys[key].some((field) => section.fields.includes(field)),
    ),
  ];
  if (section.dataset === "hub-balance" && section.name === "rows") {
    fields.splice(fields.indexOf("from"), 2, "fromAt", "toAt");
  }
  if (
    section.fields.includes("group") &&
    ["hub-open", "hub-report", "hub-balance", "hub-eodpos"].includes(
      section.dataset,
    )
  )
    fields.push("book");
  const formView = (
    <Form
      form={form}
      initialValues={initialFilters}
      className="filters"
      layout="inline"
      onFinish={search}
    >
      {fields
        .filter((key) => !(key in fixed))
        .map((key) => (
          <Form.Item key={key} name={key} label={names[key]}>
            {key === "server" ? (
              <Select
                aria-label={names.server}
                allowClear
                showSearch
                placeholder={t("全部服务器")}
                style={{ minWidth: 150 }}
                popupMatchSelectWidth={false}
                options={[
                  { value: "", label: t("全部服务器") },
                  ...(servers.data ?? []).map((value) => ({
                    value,
                    label: value,
                  })),
                ]}
              />
            ) : choices[key] ? (
              <Select
                allowClear
                style={{ minWidth: 100 }}
                options={choices[key].map(([value, label]) => ({
                  value,
                  label,
                }))}
              />
            ) : (
              <Input
                allowClear
                type={
                  ["fromAt", "toAt"].includes(key)
                    ? "datetime-local"
                    : dates.has(key)
                      ? "date"
                      : key === "holdSecs"
                        ? "number"
                        : "text"
                }
                min={key === "holdSecs" ? 0 : undefined}
                placeholder={
                  key === "group"
                    ? t("* 或 ?")
                    : ["groups", "login", "currency", "symbol"].includes(key)
                      ? t("多项用逗号分隔")
                      : undefined
                }
              />
            )}
          </Form.Item>
        ))}
      <Button htmlType="submit" type="primary">
        {t("查询")}
      </Button>
      <Button
        onClick={() => {
          form.setFieldsValue(
            Object.fromEntries(fields.map((key) => [key, undefined])),
          );
          search({});
        }}
      >
        {t("重置")}
      </Button>
    </Form>
  );
  const exportButton = (
    <Button
      href={apiUrl(base + "/csv?layout=console&" + query)}
      icon={<DownloadOutlined />}
      type={dealerColumns ? "primary" : "default"}
    >
      {t("导出 CSV")}
    </Button>
  );
  const tools = (
    <div className="table-toolbar">
      <strong>
        {result.data
          ? result.data.total.toLocaleString() + t(" 条记录")
          : t("记录")}
      </strong>
      <Space>
        {section.dataset === "hub-open" && section.name === "positions" && (
          <Button href={apiUrl(base + "/by-account.csv?" + query)}>
            {t("按账户导出 CSV")}
          </Button>
        )}
        <Button icon={<ReloadOutlined />} onClick={result.reload}>
          {t("刷新")}
        </Button>
        {!dealerColumns && exportButton}
      </Space>
    </div>
  );
  const details = (
    <>
      {!dealerColumns && tools}
      <Failure error={result.error ?? servers.error} retry={result.reload} />
      <ResultTable
        sort={sort}
        onSort={(key, order) => {
          setPage(1);
          setSort({ key, order });
        }}
        preferenceKey={"demo:" + section.dataset + ":" + section.name}
        rows={result.data?.rows || []}
        cellLink={(key, row) =>
          key === "login" &&
          section.dataset.startsWith("hub-") &&
          section.dataset !== "hub-account"
            ? accountPage(row)
            : undefined
        }
        captions={
          eod ? eodCaptions : tradeBoard ? positionCaptions(closed) : undefined
        }
        columnActions={dealerColumns ? exportButton : undefined}
        toolbarLeading={dealerColumns ? tools : undefined}
        fields={
          eod
            ? eodColumns.map(([key]) => key)
            : tradeBoard
              ? positionFields(closed)
              : balanceRows
                ? [
                    "dealTimeUtc",
                    "server",
                    "login",
                    "dealId",
                    "group",
                    "kind",
                    "ccy",
                    "amount",
                    "amountUsd",
                    "comment",
                  ]
                : section.fields
        }
        formatCell={
          eod
            ? eodCell
            : tradeBoard
              ? positionCell
              : balanceRows
                ? (key, value) => {
                    if (key === "kind")
                      return choices.kind.find(([id]) => id === value)?.[1];
                    if (
                      (key === "amount" || key === "amountUsd") &&
                      typeof value === "number"
                    ) {
                      return value.toLocaleString("en-US", {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                        ...(key === "amountUsd"
                          ? { style: "currency", currency: "USD" }
                          : {}),
                      });
                    }
                  }
                : undefined
        }
        loading={result.loading}
      />
      <Pagination
        className="pager"
        current={page}
        pageSize={size}
        total={result.data?.total || 0}
        showSizeChanger
        pageSizeOptions={
          dealerColumns
            ? [200, 500, 1000, 2000]
            : [20, 50, 100, 200, 500, 1000, 2000]
        }
        onChange={(next, newSize) => {
          setSize(newSize);
          setPage(size === newSize ? next : 1);
        }}
      />
    </>
  );
  function selectSymbol(symbol: string) {
    const next = { ...filters, symbol };
    form.setFieldsValue(next);
    search(next);
  }
  const boardProps = {
    dataset: section.dataset,
    query: eod ? new URLSearchParams(fixed).toString() : query.toString(),
    details: eod ? (
      <>
        {formView}
        {details}
      </>
    ) : (
      details
    ),
    onSymbol: selectSymbol,
  };

  const ledgerBoard =
    section.name === "rows" &&
    ["hub-eodpos", "hub-balance"].includes(section.dataset);
  return (
    <>
      {!eod && formView}
      {tradeBoard ? (
        <Suspense fallback={<Spin />}>
          <PositionBoard {...boardProps} />
        </Suspense>
      ) : ledgerBoard ? (
        <Suspense fallback={<Spin />}>
          <LedgerBoard {...boardProps} enabled={enabled} />
        </Suspense>
      ) : (
        <>
          <ReportChart
            path={section.dataset + "/" + section.name}
            query={query.toString()}
            onSelect={
              section.fields.includes("symbol") ||
              section.fields.includes("coreSymbol")
                ? selectSymbol
                : undefined
            }
          />
          {details}
        </>
      )}
    </>
  );
}
