import TradingPageTitle from "../components/TradingPageTitle";
import { Button, Form, Input, Pagination, Select, Tabs } from "antd";
import { useState } from "react";
import { useResource } from "../api/client";
import { apiUrl } from "../api/mode";
import type { Page, Row } from "../api/types";
import { Failure, ResultTable } from "../components/Results";
import { t } from "../i18n/locale";

interface Query {
  login: string;
  from?: string;
  to?: string;
}

const sections = [
  { key: "accounts", label: t("账户") },
  { key: "positions", label: t("持仓") },
  { key: "deals", label: t("成交明细") },
  { key: "markout", label: "Markout" },
  { key: "clients", label: t("已实现盈亏") },
];

export default function LiveAccount({ search }: { search: string }) {
  const params = new URLSearchParams(search);
  const login = params.get("login") ?? "";
  const platform = params.get("platform");
  const initial: Query | undefined = (!platform || platform === "mt5") && /^\d{1,20}$/.test(login)
    ? { login }
    : undefined;
  const [query, setQuery] = useState<Query | undefined>(initial);
  const [kind, setKind] = useState("accounts");
  const [quotes, setQuotes] = useState("tick");
  const [page, setPage] = useState(1);
  const [form] = Form.useForm<Query>();
  const from = Form.useWatch("from", form);
  const to = Form.useWatch("to", form);
  const filters = new URLSearchParams();
  if (query) {
    filters.set("login", query.login);
    if (kind === "markout")
      filters.set("quotes", quotes);
    if (kind === "deals" || kind === "clients" || kind === "markout") {
      if (query.from) filters.set("from", query.from);
      if (query.to) filters.set("to", query.to);
    }
  }
  const endpoint = !query
    ? null
    : kind === "markout"
      ? "/analysis/markout/103"
      : "/mt5/" + kind;
  const result = useResource<Page<Row>>(
    endpoint && endpoint + "?" + filters + "&page=" + page + "&size=50",
  );
  const rows = result.data?.rows || [];
  return (
    <>
      <div className="heading">
        <TradingPageTitle route="hub-account" />
      </div>
      <div className="panel">
        <Form
          form={form}
          layout="inline"
          className="filters"
          initialValues={initial}
          onFinish={(input: Query) => {
            setQuery(input);
            setPage(1);
            result.reload();
          }}
        >
          <Form.Item
            name="login"
            label={t("交易账号")}
            rules={[
              {
                required: true,
                pattern: /^[0-9]{1,20}$/,
                message: t("请输入交易账号"),
              },
            ]}
          >
            <Input />
          </Form.Item>
          <Form.Item name="from" label={t("开始日期")}>
            <Input type="date" max={to} />
          </Form.Item>
          <Form.Item name="to" label={t("结束日期")}>
            <Input type="date" min={from} />
          </Form.Item>
          <Button htmlType="submit" type="primary">
            {t("查询")}
          </Button>
        </Form>
        {query && (
          <>
            <Tabs
              activeKey={kind}
              onChange={(value) => {
                setKind(value);
                setPage(1);
              }}
              items={sections}
            />
            <div className="table-toolbar">
              <strong>
                MT5 · {query.login}
              </strong>
              <Button href={apiUrl(endpoint + "/csv?" + filters)}>
                {t("导出 CSV")}
              </Button>
            </div>
            {kind === "markout" && (
              <Select
                aria-label={t("报价来源")}
                value={quotes}
                onChange={(q) => {
                  setQuotes(q);
                  setPage(1);
                }}
                options={[
                  { value: "tick", label: t("逐笔行情") },
                  { value: "execution", label: t("成交时行情样本") },
                ]}
              />
            )}
            {kind === "markout" && (
              <p>
                {t(
                  "按成交方向计算 5、30 和 120 秒后的中间价与成交价之差，单位为品种报价。目标时点前一秒内无所选来源报价时留空，日期按 UTC。",
                )}
              </p>
            )}
            <Failure error={result.error} retry={result.reload} />
            <ResultTable
              key={kind}
              rows={rows}
              fields={Object.keys(rows[0] || {})}
              loading={result.loading}
            />
            <Pagination
              className="pager"
              current={page}
              pageSize={50}
              total={result.data?.total || 0}
              showSizeChanger={false}
              onChange={setPage}
            />
          </>
        )}
      </div>
    </>
  );
}
