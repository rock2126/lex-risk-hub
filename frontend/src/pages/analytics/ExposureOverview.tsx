import {
  currencyColumns,
  symbolExposureColumns,
  translatedColumns,
} from "./tradingColumns";
import { reportNumber } from "./reportNumbers";
import { useSymbolHistory } from "./SymbolHistory";
import { useCountryPanels } from "./CountryPanels";
import { useState } from "react";
import { Button, Select } from "antd";
import { useResource } from "../../api/client";
import { apiUrl } from "../../api/mode";
import { type Page, type Row } from "../../api/types";
import { Failure, ResultTable } from "../../components/Results";
import ReportLayout from "../../components/ReportLayout";
import { t } from "../../i18n/locale";
import FinanceSeries from "./FinanceSeries";
import ScopeSelect, { allScope } from "./ScopeSelect";
import { selectionLabel, useReportSelection } from "./useReportSelection";

import { Kpis, money } from "./Kpis";
const sum = (rows: Row[], key: string, abs = false) =>
  rows.reduce(
    (s, r) => s + (abs ? Math.abs(Number(r[key]) || 0) : Number(r[key]) || 0),
    0,
  );
const configs = {
  "hub-symrisk": {
    section: "symbol-risk",
    dimension: "symbol",
    value: "netNotionalUsd",
    chart: "品种净敞口（USD）",
    columns: [
      "symbol",
      "category",
      "longLots",
      "shortLots",
      "netLots",
      "positionCount",
      "netNotionalUsd",
      "longVolumeUsd",
      "shortVolumeUsd",
      "dayPnlUsd",
      "realisedUsd",
      "floatingChangeUsd",
      "unrealisedUsd",
      "tradeVolumeUsd",
      "profitPerMm",
      "servers",
    ],
  },
  "hub-sympnl": {
    section: "symbol-pnl",
    dimension: "symbol",
    value: "pnlUsd",
    chart: "品种平仓盈亏（公司）",
    columns: [
      "symbol",
      "positions",
      "tradeVolumeUsd",
      "lots",
      "pnlUsd",
      "intervalPnlUsd",
      "dpm",
      "clientWinRate",
    ],
  },
  "hub-country": {
    section: "value-by-country",
    dimension: "country",
    value: "intervalPnlUsd",
    chart: "国家区间盈亏（公司）",
    columns: [
      "country",
      "lots",
      "tradeVolumeUsd",
      "pnlUsd",
      "intervalPnlUsd",
      "netLots",
      "floatingUsd",
      "realisedUsd",
      "dayPnlUsd",
      "depositUsd",
      "withdrawUsd",
      "netDepositUsd",
      "dpm",
    ],
  },
} as const;
export type AnalyticsDataset = keyof typeof configs;
export function availableOverview(
  dataset: string,
): dataset is AnalyticsDataset {
  return Object.hasOwn(configs, dataset);
}
export function SymbolOverview({ dataset }: { dataset: AnalyticsDataset }) {
  const cfg = configs[dataset];
  const data = useReportSelection(dataset, cfg.section);
  const [selected, setSelected] = useState<string[]>([]);
  const rows = data.rows.filter(
    (r) => !selected.length || selected.includes(String(r[cfg.dimension])),
  );
  const symbolHistory = useSymbolHistory(
    dataset === "hub-symrisk",
    data.choice?.query ?? {},
    selected,
  );
  const countryPanels = useCountryPanels(
    dataset === "hub-country",
    data.choice?.query ?? {},
    selected,
  );
  const ranked = [...rows].sort(
    (a, b) => Number(b[cfg.value]) - Number(a[cfg.value]),
  );
  const top = [...ranked]
    .sort(
      (a, b) => Math.abs(Number(b[cfg.value])) - Math.abs(Number(a[cfg.value])),
    )
    .slice(0, 15);
  const headline: [string, string | number][] =
    dataset === "hub-symrisk"
      ? [
          ["品种数", rows.length],
          ["当日盈亏（公司）", money(sum(rows, "dayPnlUsd"))],
          ["净敞口（USD）", money(sum(rows, cfg.value))],
          ["总名义敞口", money(sum(rows, cfg.value, true))],
        ]
      : dataset === "hub-country"
        ? [
            ["国家数", rows.length],
            ["区间盈亏", money(sum(rows, cfg.value))],
            ["已平手数", sum(rows, "lots").toLocaleString()],
            ["成交额（USD）", money(sum(rows, "tradeVolumeUsd"))],
          ]
        : [
            ["品种数", rows.length],
            ["区间盈亏", money(sum(rows, "intervalPnlUsd"))],
            ["最高盈亏品种", String(ranked[0]?.symbol ?? "—")],
            ["最低盈亏品种", String(ranked.at(-1)?.symbol ?? "—")],
          ];
  const reportUrl = "/reports/" + dataset + "/selection.csv";
  const filterParams = new URLSearchParams();
  if (data.id) filterParams.set("captureId", String(data.id));
  selected.forEach((v) => filterParams.append("selected", v));
  return (
    <>
      <div className="dealer-query">
        <Select
          aria-label={t("快照范围")}
          style={{ minWidth: 170, maxWidth: "100%" }}
          value={data.id ?? 0}
          onChange={(v) => {
            setSelected([]);
            data.setId(v || undefined);
          }}
          options={[
            { value: 0, label: t("默认快照") },
            ...data.choices.map((c) => ({
              value: c.id,
              label: selectionLabel(c.query),
            })),
          ]}
        />
        <Select
          aria-label={t(dataset === "hub-country" ? "国家" : "品种")}
          placeholder={t(dataset === "hub-country" ? "国家" : "品种")}
          allowClear
          mode="multiple"
          maxTagCount="responsive"
          style={{ width: 210 }}
          value={selected}
          onChange={setSelected}
          options={data.rows.map((r) => ({
            label: String(r[cfg.dimension]),
            value: String(r[cfg.dimension]),
          }))}
        />
        <Button onClick={data.reload}>{t("刷新")}</Button>
        <Button
          href={apiUrl(
            reportUrl + (reportUrl.includes("?") ? "&" : "?") + filterParams,
          )}
        >
          {t("导出 CSV")}
        </Button>
      </div>
      <Failure error={data.error} retry={data.reload} />
      <ReportLayout
        name={dataset + "-overview"}
        panels={[
          {
            id: "kpi",
            fitSummary: true,
            title: "",
            width: 12,
            height: 2,
            content: <Kpis items={headline} />,
          },
          {
            id: "chart",
            title: t(cfg.chart),
            width: dataset === "hub-country" ? 12 : 5,
            height: 9,
            content: (
              <FinanceSeries
                title={t(cfg.chart)}
                labels={top.map((r) => String(r[cfg.dimension]))}
                series={[
                  {
                    name: t(cfg.chart),
                    values: top.map((r) => Number(r[cfg.value])),
                    color: "#508bff",
                    signed: true,
                  },
                ]}
                onSelect={(i) => setSelected([String(top[i][cfg.dimension])])}
              />
            ),
          },
          ...countryPanels.filter((p) => p.id !== "symtable"),
          {
            id: "table",
            title: t("明细"),
            width: dataset === "hub-country" ? 12 : 7,
            height: 10,
            content: (
              <ResultTable
                formatCell={reportNumber}
                rows={rows}
                fields={cfg.columns.filter(
                  (key) =>
                    key !== "category" || rows.some((r) => r.category != null),
                )}
                loading={data.loading}
                preferenceKey={dataset + "-overview"}
              />
            ),
          },
          ...countryPanels.filter((p) => p.id === "symtable"),
          ...symbolHistory,
        ]}
      />
    </>
  );
}

export function CurrencyOverview({ search = "" }: { search?: string }) {
  const params = new URLSearchParams(search);
  let initialScope = allScope;
  try {
    const parsed = JSON.parse(params.get("scope") ?? "null");
    if (
      Array.isArray(parsed) &&
      parsed.length === 3 &&
      parsed.every((v) => typeof v === "string")
    )
      initialScope = JSON.stringify(parsed);
  } catch {
    /* Malformed bookmarks use the default scope. */
  }
  const [scope, setScope] = useState(initialScope),
    [currencies, setCurrencies] = useState<string[]>(params.getAll("currency"));
  const query = new URLSearchParams({ scope, size: "200" });
  const data = useResource<Page<Row>>(
    "/reports/hub-currency/currency-scoped?" + query,
  );
  const all = data.data?.rows ?? [];
  const rows = all.filter(
    (r) => !currencies.length || currencies.includes(String(r.currency)),
  );
  const cash = "netUsd";
  const ranked = [...rows].sort(
    (a, b) => Math.abs(Number(b[cash])) - Math.abs(Number(a[cash])),
  );
  const filter = new URLSearchParams({ scope });
  currencies.forEach((c) => filter.append("currency", c));
  return (
    <>
      <div className="dealer-query">
        <ScopeSelect
          value={scope}
          onChange={(v) => {
            setScope(v);
            setCurrencies([]);
          }}
        />
        <Select
          mode="multiple"
          maxTagCount="responsive"
          allowClear
          style={{ width: 200 }}
          placeholder={t("全部币种")}
          aria-label={t("币种")}
          value={currencies}
          onChange={setCurrencies}
          options={all.map((r) => ({
            label: String(r.currency),
            value: String(r.currency),
          }))}
        />
        <Button onClick={data.reload}>{t("刷新")}</Button>
        <Button href={apiUrl("/reports/hub-currency/exposure.csv?" + filter)}>
          {t("导出 CSV")}
        </Button>
      </div>
      <Failure error={data.error} retry={data.reload} />
      <ReportLayout
        name="demo-currency"
        panels={[
          {
            id: "kpi",
            fitSummary: true,
            title: "",
            width: 12,
            height: 2,
            content: (
              <Kpis
                items={[
                  ["币种数", rows.length],
                  ["净敞口（USD）", money(sum(rows, cash))],
                  ["总敞口（USD）", money(sum(rows, cash, true))],
                  ["最大敞口币种", String(ranked[0]?.currency ?? "—")],
                ]}
              />
            ),
          },
          {
            id: "chart",
            title: t("净 USD 敞口"),
            width: 5,
            height: 9,
            content: (
              <FinanceSeries
                title={t("货币净敞口（USD）")}
                labels={ranked.slice(0, 15).map((r) => String(r.currency))}
                series={[
                  {
                    name: t("净敞口（USD）"),
                    values: ranked.slice(0, 15).map((r) => Number(r.netUsd)),
                    color: "#508bff",
                    signed: true,
                  },
                ]}
                onSelect={(i) => setCurrencies([String(ranked[i].currency)])}
              />
            ),
          },
          {
            id: "table",
            title: t("货币敞口明细"),
            width: 7,
            height: 9,
            content: (
              <ResultTable
                formatCell={reportNumber}
                rows={rows}
                fields={Object.keys(currencyColumns)}
                loading={data.loading}
                captions={translatedColumns(currencyColumns)}
                preferenceKey="currency-positions"
              />
            ),
          },
          {
            id: "symtable",
            title: t("品种敞口"),
            width: 12,
            height: 10,
            content: <CurrencySymbols query={filter.toString()} />,
          },
        ]}
      />
    </>
  );
}
function CurrencySymbols({ query }: { query: string }) {
  const data = useResource<Row[]>("/reports/hub-currency/symbols?" + query);
  return (
    <>
      <Failure error={data.error} />
      <ResultTable
        formatCell={reportNumber}
        rows={(data.data ?? []).map((row) => ({
          ...row,
          absUsd:
            row.netNotionalUsd == null
              ? null
              : Math.abs(Number(row.netNotionalUsd)),
        }))}
        fields={Object.keys(symbolExposureColumns)}
        captions={translatedColumns(symbolExposureColumns)}
        loading={data.loading}
        preferenceKey="currency-symbols"
      />
    </>
  );
}
