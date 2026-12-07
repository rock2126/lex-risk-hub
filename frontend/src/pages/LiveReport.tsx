import { eodCaptions, eodCell } from "./analytics/endOfDayCells";
import TradingPageTitle from "../components/TradingPageTitle";
import { language, t } from "../i18n/locale";
import {
  Button,
  Input,
  Form,
  Pagination,
  Space,
  Tag,
} from "antd";
import { apiUrl } from "../api/mode";
import { useState } from "react";
import { useResource } from "../api/client";
import type { Page, Row } from "../api/types";
import { accountPage, Failure, ResultTable } from "../components/Results";

export const liveReports: Record<
  string,
  { kind: string; login?: boolean; symbol?: boolean }
> = {
  "hub-eodpos": { kind: "eod", login: true, symbol: true },
  "hub-currency": { kind: "currencies" },
  "hub-risk": { kind: "groups" },
  "hub-symrisk": { kind: "exposure", symbol: true },
  "hub-sympnl": { kind: "company-pnl", symbol: true },
  "hub-recent": { kind: "clients", login: true },
  "hub-nop": { kind: "exposure", symbol: true },
  "hub-daily": { kind: "daily" },
  "hub-country": { kind: "country" },
  "hub-clients": { kind: "clients", login: true },
  accounts: { kind: "accounts", login: true },
  "hub-open": { kind: "positions", login: true, symbol: true },
  "hub-report": { kind: "closed", login: true, symbol: true },
  "hub-balance": { kind: "cash", login: true },
  products: { kind: "symbols", symbol: true },
  "mt5-orders": { kind: "orders", login: true, symbol: true },
  "mt5-deals": { kind: "deals", login: true, symbol: true },
};

export default function LiveReport({ dataset }: { dataset: string }) {
  const report = liveReports[dataset];
  const endpoint = "/mt5/" + report.kind;
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(50);
  const supportsDates = [
    "deals",
    "closed",
    "cash",
    "daily",
    "company-pnl",
    "clients",
    "country",
  ].includes(report.kind);
  const [filter, setFilter] = useState<Record<string, string>>({});
  const [form] = Form.useForm();
  const from = Form.useWatch("from", form);
  const to = Form.useWatch("to", form);
  const params = new URLSearchParams({
    ...filter,
    page: String(page),
    size: String(size),
  });
  const resource = useResource<
    Page<Row> & {
      readAt: string;
      serverZone: string;
    }
  >(endpoint + "?" + params);
  const data = resource.data,
    rows = data?.rows || [];
  const exportButton = <Button href={apiUrl(endpoint + "/csv?" + new URLSearchParams(filter))}>{t("导出 CSV")}</Button>;
  return (
    <>
      <div className="heading">
        <TradingPageTitle route={dataset} />
        <Tag color="blue">{t("MT5 快照")}</Tag>
      </div>
      <div className="panel">
        <Form
          form={form}
          layout="inline"
          className="filters"
          onFinish={(v) => {
            setFilter(
              Object.fromEntries(
                Object.entries(v)
                  .filter(([, value]) => Boolean(value))
                  .map(([key, value]) => [key, String(value).trim()]),
              ),
            );
            setPage(1);
          }}
        >
          {report.login && (
            <Form.Item
              label={t("账户")}
              name="login"
              rules={[
                { pattern: /^[0-9]{0,20}$/, message: t("请输入交易账号") },
              ]}
            >
              <Input allowClear />
            </Form.Item>
          )}
          {report.symbol && (
            <Form.Item label={t("品种")} name="symbol">
              <Input allowClear />
            </Form.Item>
          )}
          {report.kind === "eod" && (
            <Form.Item name="to" label={t("日切日期")}>
              <Input type="date" />
            </Form.Item>
          )}
          {supportsDates && (
            <>
              <Form.Item name="from" label={t("开始日期")}>
                <Input type="date" max={to} />
              </Form.Item>
              <Form.Item name="to" label={t("结束日期")}>
                <Input type="date" min={from} />
              </Form.Item>
            </>
          )}
          {(report.login || report.symbol || supportsDates) && (
            <Button htmlType="submit">{t("查询")}</Button>
          )}
        </Form>
        <div className="table-toolbar">
          <strong>
            {data ? data.total.toLocaleString() + t(" 条记录") : t("记录")}
          </strong>
          <Space>
            <Button onClick={resource.reload}>{t("刷新")}</Button>
            {(report.kind !== "eod" || !rows.length) && exportButton}
          </Space>
        </div>
        {report.kind === "eod" && (
          <p>
            {t(
              "持仓按日切时的剩余手数统计。手续费为该持仓截至日切已记账的成交佣金。缺少日终估值时，市价、库存费和盈亏显示为 —。",
            )}
          </p>
        )}
        <Failure error={resource.error} retry={resource.reload} />
        <ResultTable
          key={dataset}
          cellLink={(key, row) =>
            key === "login" ? accountPage(row, "mt5") : undefined
          }
          columnActions={report.kind === "eod" && rows.length ? exportButton : undefined}
          captions={report.kind === "eod" ? eodCaptions : undefined}
          formatCell={report.kind === "eod" ? eodCell : undefined}
          preferenceKey={"live:mt5:" + dataset}
          rows={rows}
          fields={Object.keys(rows[0] || {})}
          loading={resource.loading}
        />
        <Pagination
          className="pager"
          current={page}
          pageSize={size}
          total={data?.total || 0}
          showSizeChanger
          pageSizeOptions={[20, 50, 100, 200]}
          onChange={(next, n) => {
            setPage(n === size ? next : 1);
            setSize(n);
          }}
        />
        {data && (
          <p>
            {t("交易时间采用")}
            {data.serverZone}
            {t("。本次读取于")}{" "}
            {new Date(data.readAt).toLocaleString(
              language === "en" ? "en-GB" : "zh-CN",
            )}
          </p>
        )}
      </div>
    </>
  );
}
