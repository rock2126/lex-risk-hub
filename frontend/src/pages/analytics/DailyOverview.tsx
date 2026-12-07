import { dailyColumns, translatedColumns } from "./tradingColumns";
import { reportNumber } from "./reportNumbers";
import { useState } from "react";
import { Button, Input, Space, Spin } from "antd";
import { apiUrl } from "../../api/mode";
import { useResource } from "../../api/client";
import type { Row, Page } from "../../api/types";
import { Failure, ResultTable } from "../../components/Results";
import ReportLayout from "../../components/ReportLayout";
import { t } from "../../i18n/locale";
import FinanceSeries, { type Series } from "./FinanceSeries";
import ScopeSelect, { allScope } from "./ScopeSelect";
import { periodEnding, presets, type Preset } from "./period";

const base = "/reports/hub-daily/series";
const names: Record<Preset, string> = {
  today: "今天",
  three: "近三日",
  week: "本周",
  month: "本月",
  seven: "近七日",
  thirty: "近三十日",
};
type Period = { from: string; to: string };
export default function DailyOverview() {
  const anchor = useResource<Page<Row>>(
    "/reports/hub-daily/rows?sort=date&directionOrder=desc&size=1",
  );
  const end = String(anchor.data?.rows[0]?.date ?? "");
  return anchor.error ? (
    <Failure error={anchor.error} retry={anchor.reload} />
  ) : end ? (
    <DailySeries end={end} />
  ) : (
    <Spin />
  );
}
function DailySeries({ end }: { end: string }) {
  const initial = periodEnding(end, "seven");
  const [period, setPeriod] = useState<Period>(initial),
    [draft, setDraft] = useState<Period>(initial);
  const [scope, setScope] = useState(allScope);
  const query = new URLSearchParams({
    ...period,
    scope,
    sort: "date",
    directionOrder: "desc",
  });
  const data = useResource<Row[]>(base + "?" + query);
  const [server, group, selectedBook] = JSON.parse(scope);
  function bookPeriod(book: string) {
    const params = new URLSearchParams(query);
    params.set("scope", JSON.stringify([server, group, book]));
    return selectedBook ? null : base + "?" + params;
  }
  const bookA = useResource<Row[]>(bookPeriod("a"));
  const bookB = useResource<Row[]>(bookPeriod("b"));
  function bookVolume(day: Row, book: string, breakdown?: Row[]) {
    if (selectedBook === book) return day.volumeUsd;
    if (selectedBook && selectedBook !== "hybrid") return 0;
    return breakdown?.find((row) => row.date === day.date)?.volumeUsd ?? null;
  }
  const rows: Row[] = (data.data ?? []).map((day) => ({
    ...day,
    volumeAUsd: bookVolume(day, "a", bookA.data),
    volumeBUsd: bookVolume(day, "b", bookB.data),
  }));
  const chronological = [...rows].reverse();
  const labels = chronological.map((r) => String(r.date).slice(5));
  const line = (
    key: string,
    name: string,
    color: string,
    extra: Partial<Series> = {},
  ): Series => ({
    name: t(name),
    color,
    values: chronological.map((r) =>
      typeof r[key] === "number" ? Number(r[key]) : null,
    ),
    ...extra,
  });
  let cumulative = 0;
  const charts = [
    {
      id: "vol",
      title: t("日成交额"),
      series: [line("volumeUsd", "成交额（USD）", "#508bff")],
    },
    {
      id: "dw",
      title: t("每日出入金"),
      series: [
        line("depositUsd", "入金", "#18c988"),
        line("withdrawalUsd", "出金", "#f55773"),
        line("netDepositUsd", "净入金", "#06b6d4", { line: true }),
      ],
    },
    {
      id: "pnl",
      title: t("每日区间盈亏（公司）"),
      series: [
        line("dayTotalUsd", "区间盈亏", "#508bff", { signed: true }),
        line("dayTotalUsd", "累计盈亏", "#06b6d4", {
          line: true,
          values: chronological.map(
            (r) => (cumulative += Number(r.dayTotalUsd ?? 0)),
          ),
        }),
      ],
    },
  ];
  const amount = (key: string) =>
    rows.reduce((value, r) => value + Number(r[key] ?? 0), 0);
  const kpis = [
    [t("区间成交额（USD）"), amount("volumeUsd")],
    [
      t("A Book 成交额"),
      rows.some((r) => r.volumeAUsd != null) ? amount("volumeAUsd") : null,
    ],
    [
      t("B Book 成交额"),
      rows.some((r) => r.volumeBUsd != null) ? amount("volumeBUsd") : null,
    ],
    [t("区间盈亏"), amount("dayTotalUsd")],
    [t("区间净入金（USD）"), amount("netDepositUsd")],
    [t("覆盖天数"), rows.length],
  ] as const;
  function choose(p: Period) {
    setDraft(p);
    setPeriod(p);
  }
  return (
    <>
      <form
        className="dealer-query"
        onSubmit={(e) => {
          e.preventDefault();
          setPeriod(draft);
        }}
      >
        <ScopeSelect value={scope} onChange={setScope} />
        <label>
          {t("起始日期")}
          <Input
            type="date"
            required
            max={draft.to}
            value={draft.from}
            onChange={(e) => setDraft({ ...draft, from: e.target.value })}
          />
        </label>
        <label>
          {t("截止日期")}
          <Input
            type="date"
            required
            min={draft.from}
            value={draft.to}
            onChange={(e) => setDraft({ ...draft, to: e.target.value })}
          />
        </label>
        <Button type="primary" htmlType="submit">
          {t("查询")}
        </Button>
        <Space wrap>
          {presets.map((k) => (
            <Button
              key={k}
              aria-label={t(names[k])}
              size="small"
              onClick={() => choose(periodEnding(end, k))}
            >
              {t(names[k])}
            </Button>
          ))}
        </Space>
        <Button href={apiUrl(base + "/csv?layout=console&" + query)}>
          {t("导出 CSV")}
        </Button>
      </form>
      <Failure error={data.error} retry={data.reload} />
      <ReportLayout
        name="demo-daily"
        panels={[
          {
            id: "kpi",
            fitSummary: true,
            title: "",
            width: 12,
            height: 4,
            content: (
              <div className="dealer-kpis">
                {kpis.map(([name, n], i) => (
                  <div key={name}>
                    <small>{name}</small>
                    <b title={String(n)}>
                      {data.loading || n == null
                        ? "—"
                        : i === 5
                          ? n
                          : new Intl.NumberFormat("en-US", {
                              style: "currency",
                              currency: "USD",
                              notation: "compact",
                              maximumFractionDigits: 2,
                            }).format(n)}
                    </b>
                  </div>
                ))}
              </div>
            ),
          },
          ...charts.map((c) => ({
            id: c.id,
            title: c.title,
            width: 4,
            height: 8,
            content: (
              <FinanceSeries
                labels={labels}
                series={c.series}
                title={c.title}
              />
            ),
          })),
          {
            id: "table",
            title: t("日度汇总"),
            width: 12,
            height: 9,
            content: (
              <ResultTable
                formatCell={reportNumber}
                rows={rows.map((r) => ({ ...r, executions: r.trades }))}
                fields={Object.keys(dailyColumns)}
                captions={translatedColumns(dailyColumns)}
                loading={data.loading}
                preferenceKey="daily-overview"
              />
            ),
          },
        ]}
      />
    </>
  );
}
