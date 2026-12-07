import { grouped } from "./analytics/liveDealer";
import TradingPageTitle from "../components/TradingPageTitle";
import { Button, Form, Input, Pagination, Select, Tabs } from "antd";
import { dataTable } from "./analytics/liveLedgerPanels";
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
  const initial: Query | undefined =
    (!platform || platform === "mt5") && /^\d{1,20}$/.test(login)
      ? { login }
      : undefined;
  const [query, setQuery] = useState<Query | undefined>(initial);
  const [tab, setTab] = useState(initial ? "账户明细" : "客户查询");
  const [term, setTerm] = useState(""),
    [searched, setSearched] = useState("");
  const directory = useResource<Row[]>(
    tab === "客户查询" && searched
      ? "/mt5/dealer/search?term=" + encodeURIComponent(searched)
      : null,
  );
  const [kind, setKind] = useState("accounts");
  const [quotes, setQuotes] = useState("tick");
  const [page, setPage] = useState(1);
  const [form] = Form.useForm<Query>();
  const from = Form.useWatch("from", form);
  const to = Form.useWatch("to", form);
  const filters = new URLSearchParams();
  if (query) {
    filters.set("login", query.login);
    if (kind === "markout") filters.set("quotes", quotes);
    if (kind === "deals" || kind === "clients" || kind === "markout") {
      if (query.from) filters.set("from", query.from);
      if (query.to) filters.set("to", query.to);
    }
  }
  const endpoint =
    !query || tab === "客户查询" || tab === "按成交重算"
      ? null
      : kind === "markout"
        ? "/analysis/markout/103"
        : "/mt5/" + kind;
  const result = useResource<Page<Row>>(
    endpoint && endpoint + "?" + filters + "&page=" + page + "&size=50",
  );
  const rows = result.data?.rows || [];
  const bounds = useResource<{ from: string; to: string }>(
    tab === "按成交重算" ? "/mt5/country-analysis/options" : null,
  );
  const fills = useResource<Row[]>(
    query && bounds.data && tab === "按成交重算"
      ? "/mt5/dealer/fills?" +
          new URLSearchParams({
            from: query.from ?? bounds.data.from,
            to: query.to ?? bounds.data.to,
            login: query.login,
          })
      : null,
  );
  const facts = (fills.data ?? []).map((row) => ({
    ...row,
    clientPnlUsd: row.pnlUsd == null ? null : -Number(row.pnlUsd),
  }));

  return (
    <>
      <div className="heading">
        <TradingPageTitle route="hub-account" />
      </div>
      <div className="panel">
        {(query || searched || tab !== "客户查询") && (
          <Tabs
            activeKey={tab}
            onChange={(v) => {
              setTab(v);
              setKind("accounts");
              setPage(1);
            }}
            items={["客户查询", "账户明细", "按成交重算"].map((key) => ({
              key,
              label: t(key),
            }))}
          />
        )}
        {tab === "客户查询" ? (
          <>
            <label className="lookup-label">
              {t("证件号 / 邮箱 / 姓名 / 交易账号")}
              <Input.Search
                aria-label={t("客户查询")}
                placeholder={t("交易账号、客户 ID、证件号、姓名或邮箱")}
                value={term}
                onChange={(e) => setTerm(e.target.value)}
                onSearch={(v) => setSearched(v.trim())}
                enterButton={t("查询")}
              />
            </label>
            {!searched && (
              <p>{t("输入证件号、邮箱、姓名或交易账号查询客户")}</p>
            )}
            <Failure error={directory.error} />
            {searched &&
              dataTable("client-search", directory.data ?? [], [
                "login",
                "clientId",
                "name",
                "country",
                "groupName",
                "currency",
                "balance",
                "equity",
              ])}
          </>
        ) : (
          <>
            <Form
              form={form}
              layout="inline"
              className="filters"
              initialValues={query}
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
            {query && tab === "按成交重算" && (
              <>
                <Failure error={bounds.error ?? fills.error} />
                {dataTable(
                  "account-fills",
                  grouped(
                    facts,
                    ["period", "symbol"],
                    ["trades", "closedLots", "clientPnlUsd"],
                  ),
                  ["period", "symbol", "trades", "closedLots", "clientPnlUsd"],
                )}
              </>
            )}
            {query && tab !== "按成交重算" && (
              <>
                {tab === "账户明细" && (
                  <Tabs
                    activeKey={kind}
                    onChange={(value) => {
                      setKind(value);
                      setPage(1);
                    }}
                    items={sections}
                  />
                )}
                <div className="table-toolbar">
                  <strong>MT5 · {query.login}</strong>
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
          </>
        )}
      </div>
    </>
  );
}
