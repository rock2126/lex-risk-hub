import { t } from "../i18n/locale";
import {
  Button,
  Form,
  Input,
  Pagination,
  Select,
  Space,
  Statistic,
} from "antd";
import { useState } from "react";
import type { Row } from "../api/types";
import { useResource } from "../api/client";
import { ResultTable, Failure } from "../components/Results";

const dimensions = {
  day: t("成交日期"),
  symbol: t("品种"),
  country: t("国家"),
  server: t("服务器"),
  account: t("账户"),
  group: t("账户组"),
};
export default function TradeAnalysis({
  open = false,
  initial = "symbol",
}: {
  open?: boolean;
  initial?: string;
}) {
  const [form] = Form.useForm();
  const server = Form.useWatch("server", form) || "";
  const options = useResource<Record<string, string[]>>(
    "/analysis/trades/options?" +
      new URLSearchParams({ book: open ? "open" : "closed", server }),
  );
  const [dimension, setDimension] = useState(initial);
  const [page, setPage] = useState(1);
  const [filters, setFilters] = useState<Record<string, string>>({});
  const uri =
    "/analysis/trades?" +
    new URLSearchParams({
      ...filters,
      dimension,
      page: String(page),
      book: open ? "open" : "closed",
    });
  const data = useResource<{
    rows: Row[];
    totals: Record<string, number | null>;
    total: number;
  }>(uri);
  return (
    <div className="panel trade-analysis">
      <h2>
        {open ? t("持仓交易统计") : t("已平仓交易统计")}
        {t("· 客户口径")}
      </h2>
      <Form
        form={form}
        onValuesChange={(changed) => {
          if ("server" in changed)
            form.setFieldsValue({ group: undefined, symbol: undefined });
        }}
        layout="inline"
        className="filters"
        onFinish={(v) => {
          setFilters(
            Object.fromEntries(
              Object.entries(v).filter(([, x]) => x),
            ) as Record<string, string>,
          );
          setPage(1);
        }}
      >
        {[
          ["server", t("服务器")],
          ["group", t("账户组")],
          ["login", t("账号")],
          ["symbol", t("品种")],
          ["from", t("起始日期")],
          ["to", t("截止日期")],
        ].map(([key, label]) => (
          <Form.Item key={key} name={key} label={label}>
            {["server", "group", "symbol"].includes(key) ? (
              <Select
                allowClear
                showSearch
                aria-label={label}
                placeholder={t("全部")}
                optionFilterProp="label"
                popupMatchSelectWidth={false}
                classNames={{ popup: { root: "full-label-popup" } }}
                style={{ minWidth: 150 }}
                loading={options.loading}
                options={(options.data?.[key] ?? []).map((value) => ({
                  value,
                  label: value,
                }))}
              />
            ) : (
              <Input
                aria-label={label}
                type={key === "login" ? "text" : "date"}
                allowClear
              />
            )}
          </Form.Item>
        ))}
        <Button htmlType="submit" type="primary">
          {t("计算")}
        </Button>
      </Form>
      <Failure error={options.error} retry={options.reload} />
      <Failure error={data.error} retry={data.reload} />
      <div className="metrics">
        {[
          ["trades", t("成交笔数")],
          ["lots", t("手数")],
          ["grossUsd", t("毛盈亏 USD")],
          ["netUsd", t("含费用盈亏 USD")],
        ].map(([key, title]) => (
          <div className="metric" key={key}>
            <Statistic
              loading={data.loading}
              title={title}
              value={data.data?.totals[key] ?? "—"}
            />
          </div>
        ))}
      </div>
      <Space className="table-toolbar">
        {t("分组")}
        <Select
          aria-label={t("分组")}
          value={dimension}
          options={Object.entries(dimensions).map(([value, label]) => ({
            value,
            label,
          }))}
          onChange={(v) => {
            setDimension(v);
            setPage(1);
          }}
        />
      </Space>
      <ResultTable
        rows={data.data?.rows || []}
        fields={[
          "bucket",
          "trades",
          "lots",
          "buyLots",
          "sellLots",
          "grossUsd",
          "commissionUsd",
          "feeUsd",
          "swapUsd",
          "netUsd",
        ]}
        loading={data.loading}
      />
      <Pagination
        className="pager"
        current={page}
        total={data.data?.total || 0}
        pageSize={100}
        showSizeChanger={false}
        onChange={setPage}
      />
    </div>
  );
}
