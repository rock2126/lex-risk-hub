import { Button, Input, Select } from "antd";
import { useState } from "react";
import { useResource } from "../../api/client";
import type { Row } from "../../api/types";
import ReportLayout, { type ReportPanel } from "../../components/ReportLayout";
import { Failure } from "../../components/Results";
import { t } from "../../i18n/locale";
import { BookFilter, type ProfileAccess } from "./dealerFilters";
import BalanceGroups from "./BalanceGroups";
import {
  DealerTable,
  downloadTable,
  orderRows,
  type DealerSort,
  type Columns,
} from "./dealerTable";
import {
  symbolCols,
  countryCols,
  clientCols,
  groupedFacts,
  countryBreakdown,
  countrySymbolCols,
  type CountryHistory,
} from "./dealerTotals";
import FinanceSeries from "./FinanceSeries";
import "./dealerRisk.css";
import { dataMode } from "../../api/mode";
import { periodFacts, unpricedTrades, type DealerFact } from "./liveDealer";
import { liveCountry, type CountrySnapshot } from "./liveCountry";

type Kind = "symbol" | "recent" | "country";
const titles = { symbol: "品种盈亏", recent: "近期盈亏", country: "国家分析" };
const subtitles = {
  symbol: "平仓盈亏(公司·按日期区间) + 区间当日盈亏 / DPM = 区间盈亏 $/MM",
  recent: "按所选时间段合计账户已实现盈亏（客户口径）",
  country: "各国客户已实现盈亏 / 手数（公司口径，正=公司赚）",
};
const periods = ["当日", "近三日", "本周", "本月", "近 7 天", "近 30 天"];
const dollars = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  notation: "compact",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
function offset(day: string, n: number) {
  const d = new Date(day + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}
function dates(name: string, today: string, recent: boolean) {
  if (!today) return { from: "", to: "" };
  const to = recent || name === "当日" ? today : offset(today, -1),
    wd = new Date(today + "T00:00:00Z").getUTCDay();
  const from =
    name === "本月"
      ? today.slice(0, 8) + "01"
      : name === "本周"
        ? offset(today, -(wd + 6) % 7)
        : name === "近三日"
          ? offset(today, -2)
          : offset(to, name === "近 7 天" ? -6 : name === "近 30 天" ? -29 : 0);
  return { from: from > to ? to : from, to };
}
function capture(name: string, from: string, to: string, active: boolean) {
  return active && from && to
    ? "/reports/dealer-capture?" + new URLSearchParams({ name, from, to })
    : null;
}
const sum = (rs: Row[], k: string) =>
  rs.reduce((v, r) => v + Number(r[k] ?? 0), 0);
export default function DealerPeriodReport(
  props: { kind: Kind } & ProfileAccess,
) {
  const opts = useResource<{
    from: string;
    to: string;
    symbols: string[];
    countries?: string[];
  }>(
    dataMode() === "live"
      ? "/mt5/country-analysis/options"
      : "/reports/hub-clients/periods",
  );
  return (
    <>
      <Failure error={opts.error} retry={opts.reload} />
      <PeriodView
        {...props}
        source={opts.data ?? { from: "", to: "", symbols: [] }}
      />
    </>
  );
}
function PeriodView({
  kind,
  source,
  ...access
}: {
  kind: Kind;
  source: { from: string; to: string; symbols: string[]; countries?: string[] };
} & ProfileAccess) {
  const live = dataMode() === "live";
  const [orders, setOrders] = useState<Record<string, DealerSort>>({});
  const order = (id: string) =>
    orders[id] ?? { key: "pnlUsd", ascending: id === "loss" };
  const recent = kind === "recent",
    country = kind === "country";
  const defaults = {
    ...dates(recent ? "近 30 天" : "近 7 天", source.to, recent),
    server: "",
    book: "",
    groups: [] as string[],
    countries: [] as string[],
    symbols: [] as string[],
    search: "",
  };
  if (live && defaults.from < source.from) defaults.from = source.from;
  const [edits, setDraft] = useState<Partial<typeof defaults>>({}),
    [applied, setQuery] = useState<typeof defaults>(),
    [toolbar, setToolbar] = useState<HTMLDivElement | null>(null);
  const draft = { ...defaults, ...edits },
    query = applied ?? defaults;
  const field = <K extends keyof typeof draft>(k: K, v: (typeof draft)[K]) =>
    setDraft((p) => ({ ...p, [k]: v }));
  const options = useResource<{ servers: string[]; groups: string[] }>(
    "/reports/hub-balance/options?" +
      new URLSearchParams({ server: draft.server }),
  );
  const countryOptions = useResource<Row[]>(
    capture("value-by-country", defaults.from, defaults.to, country && !live),
  );
  const params = new URLSearchParams({
    from: query.from,
    to: query.to,
    server: query.server,
    book: query.book,
  });
  for (const key of ["groups", "symbols", "countries"] as const)
    for (const v of query[key]) params.append(key, v);
  const facts = useResource<Row[]>(
    !query.from || !query.to
      ? null
      : live
        ? country
          ? null
          : "/mt5/dealer/fills?" + params
        : "/reports/hub-clients/periods/report-facts?" + params,
  );
  const global =
    !query.server &&
    !query.book &&
    !query.groups.length &&
    !query.symbols.length;
  const useDefaultCountries =
    country && !live && global && query.from === defaults.from && query.to === defaults.to;
  const customPeriod = useResource<Row[]>(
    capture(
      country ? "value-by-country" : "symbol-pnl",
      query.from,
      query.to,
      !live && global && !recent && !useDefaultCountries,
    ),
  );
  const exact = useDefaultCountries ? countryOptions : customPeriod;
  const daily = useResource<Row[]>(
    capture(
      "country-daily",
      query.from,
      query.to,
      !live && country && global && !query.countries.length,
    ),
  );
  const sub = useResource<Row[]>(
    capture(
      "country-symbol-pnl",
      query.from,
      query.to,
      !live && country && global && !query.countries.length,
    ),
  );
  const cash = useResource<Row[]>(
    country && !live ? "/reports/dealer-capture?name=country-cash" : null,
  );
  const history = useResource<CountryHistory>(
    country && !live
      ? "/reports/dealer-capture?name=country-daily-history"
      : null,
  );
  const periodRows = live ? periodFacts((facts.data ?? []) as DealerFact[], query) : [];
  const excluded = unpricedTrades(periodRows);
  const raw = live ? periodRows.filter((r) => r.pnlUsd != null) : (facts.data ?? []);
  const snapshot = useResource<CountrySnapshot>(
    live && country && query.from && query.to
      ? "/mt5/country-analysis/facts?" + params
      : null,
  );
  const native =
    live && snapshot.data
      ? liveCountry(snapshot.data, query.from, query.to, source.to)
      : null;
  const geo =
    native ??
    (country && !live
      ? countryBreakdown(
          raw,
          cash.data ?? [],
          history.data ?? {},
          query,
          source.to,
        )
      : { countries: [], days: [] });
  const symbols = [
    ...(native?.symbols ??
      (country ? sub.data : exact.data) ??
      groupedFacts(raw, "symbol").map((row) =>
        live ? { ...row, intervalPnlUsd: null, dpm: null } : row,
      )),
  ].sort((a, b) => Number(b.pnlUsd) - Number(a.pnlUsd));
  const countrySymbols = live
    ? symbols
    : symbols.map((r) => ({
        ...r,
        ...(!Number(r.positions)
          ? { positions: null, lots: null, pnlUsd: null, clientWinRate: null }
          : {}),
        tradeVolumeUsd: Number(r.tradeVolumeUsd) > 0 ? r.tradeVolumeUsd : null,
        netLots: Number(r.netLots) ? r.netLots : null,
        floatingUsd: r.netLots || r.floatingUsd ? r.floatingUsd : null,
      }));
  const countries = (exact.data ?? geo.countries).filter(
    (r) =>
      !query.countries.length || query.countries.includes(String(r.country)),
  );
  let cumulative = 0;
  const days = (daily.data ?? geo.days).map((r) => ({
    ...r,
    cumulative:
      r.dayTotalUsd == null ? null : (cumulative += Number(r.dayTotalUsd)),
  }));
  const accounts = recent
    ? groupedFacts(raw, "account")
        .filter((r) =>
          [r.login, r.name, r.country].some((v) =>
            String(v).toLowerCase().includes(query.search.trim().toLowerCase()),
          ),
        )
        .sort((a, b) => Number(b.pnlUsd) - Number(a.pnlUsd))
    : [];
  const winners = accounts.filter((r) => Number(r.pnlUsd) > 0),
    losers = accounts.filter((r) => Number(r.pnlUsd) < 0).reverse();
  const rows = (country ? countries : symbols)
    .slice()
    .sort((a, b) => Number(b.pnlUsd) - Number(a.pnlUsd));
  function chart(
    id: string,
    title: string,
    items: Row[],
    axis: string,
    keys: [string, string][],
    width = 12,
  ): ReportPanel {
    return {
      id,
      title: t(title),
      width,
      height: id === "chart" ? (recent ? 7 : 9) : 8,
      content: (
        <FinanceSeries
          horizontal={axis !== "date"}
          title={t(title)}
          labels={items.map((r) => String(r[axis]))}
          series={keys.map(([k, l], i) => ({
            name: t(l),
            values: items.map((r) => (r[k] == null ? null : Number(r[k]))),
            color: ["#508bff", "#ff8291", "#0fc5d4"][i],
            line: ["netDepositUsd", "cumulative"].includes(k),
            signed: ["pnlUsd", "intervalPnlUsd", "dayTotalUsd"].includes(k),
          }))}
        />
      ),
    };
  }
  function table(
    id: string,
    title: string,
    list: Row[],
    cols: Columns,
    width = 12,
    action?: React.ReactNode,
  ): ReportPanel {
    return {
      id,
      title: t(title),
      headerAction: action ?? <small>{list.length}</small>,
      width,
      height: recent ? 13 : 9,
      content: (
        <DealerTable
          rows={list}
          columns={cols}
          order={order(id)}
          onOrder={(v) => setOrders((p) => ({ ...p, [id]: v }))}
        />
      ),
    };
  }
  const panels: ReportPanel[] = [];
  const csv = (name: string, list: Row[], columns: Columns) =>
    downloadTable(
      name + "-" + query.from + "_" + query.to,
      columns,
      name === "recent-pnl-boards"
        ? list
        : orderRows(
            list,
            order(name === "country-symbols" ? "symtable" : "table"),
          ),
    );
  const metricsReady =
    live && country ? !!snapshot.data : !!(exact.data ?? facts.data);
  const pnlKey = live ? "pnlUsd" : "intervalPnlUsd";
  if (recent) {
    panels.push(
      {
        id: "kpi",
        title: "",
        width: 12,
        height: 2,
        fitSummary: true,
        content: (
          <div className="client-metrics panel-handle">
            {[
              ["账户数", accounts.length],
              ["盈利账户", winners.length],
              ["亏损账户", losers.length],
              [
                "区间已实现盈亏（客户）",
                dollars.format(sum(accounts, "pnlUsd")),
              ],
            ].map(([caption, value]) => (
              <div key={caption} className="balance-metric">
                <h2>{t(String(caption))}</h2>
                <strong>{metricsReady ? value : "—"}</strong>
              </div>
            ))}
          </div>
        ),
      },
      chart(
        "chart",
        "账户盈亏 Top15",
        [...accounts]
          .sort(
            (a, b) => Math.abs(Number(b.pnlUsd)) - Math.abs(Number(a.pnlUsd)),
          )
          .slice(0, 15)
          .sort((a, b) => Number(a.pnlUsd) - Number(b.pnlUsd)),
        "login",
        [["pnlUsd", "客户盈亏"]],
      ),
    );
    for (const [id, title, list] of [
      ["profit", "🟢 客户盈利榜（客户口径）", winners],
      ["loss", "🔴 客户亏损榜（客户口径）", losers],
    ] as const)
      panels.push(
        table(
          id,
          title,
          list.slice(0, 500),
          clientCols,
          6,
          <small>
            {Math.min(500, list.length)} / {list.length} {t("户")}
          </small>,
        ),
      );
  } else {
    const best = rows[0],
      worst = rows.at(-1);
    const money = (v: unknown) =>
      v == null || !Number.isFinite(Number(v)) ? "—" : dollars.format(Number(v));
    const metrics = country
      ? [
          [
            "国家数",
            live
              ? rows.filter(
                  (r) => r.country !== "未填写" && Number(r.positions) > 0,
                ).length
              : rows.length,
          ],
          [
            live ? "区间平仓盈亏合计" : "区间当日盈亏合计",
            money(sum(rows, pnlKey)),
          ],
          ["平仓笔数", sum(rows, "positions").toLocaleString()],
          [
            "总手数",
            sum(rows, "lots").toLocaleString("en-US", {
              minimumFractionDigits: 2,
              maximumFractionDigits: 2,
            }),
          ],
        ]
      : [
          ["品种数", rows.length],
          ["总盈亏 (公司口径)", money(sum(rows, pnlKey))],
          ["最赚品种", best ? best.symbol + " " + money(best.pnlUsd) : "—"],
          ["最亏品种", worst ? worst.symbol + " " + money(worst.pnlUsd) : "—"],
        ];
    panels.push(
      {
        id: "kpi",
        title: "",
        width: 12,
        height: 2,
        fitSummary: true,
        content: (
          <div className="client-metrics panel-handle">
            {metrics.map(([label, val], i) => (
              <div
                className="balance-metric"
                key={label}
                data-tone={
                  i === 1
                    ? sum(rows, pnlKey) < 0
                      ? "negative"
                      : "positive"
                    : !country && i > 1
                      ? i === 2
                        ? "positive"
                        : "negative"
                      : undefined
                }
              >
                <h2>{t(String(label))}</h2>
                <strong>{metricsReady ? val : "—"}</strong>
                <small>
                  {t(
                    (country
                      ? [
                          "有平仓记录的国家",
                          live
                            ? "公司口径 · 已折算 USD 的平仓净盈亏"
                            : "公司口径 · 正=公司赚 · 缺 EOD 锚的行按 0 计入合计",
                          "区间内平仓笔数",
                          "区间内平仓手数",
                        ]
                      : [
                          "所选期间内的品种",
                          live
                            ? "公司口径 · 已折算 USD 的平仓净盈亏"
                            : "公司口径 · 平仓盈亏加浮动变化",
                          "按平仓盈亏排序",
                          "按平仓盈亏排序",
                        ])[i],
                  )}
                </small>
              </div>
            ))}
          </div>
        ),
      },
      chart(
        "chart",
        country
          ? live
            ? "各国平仓盈亏（公司口径）"
            : "各国区间当日盈亏（公司口径）"
          : "各品种平仓盈亏（公司口径）",
        country
          ? rows
              .filter((r) => r[pnlKey] != null)
              .slice(0, 15)
              .sort((a, b) => Number(a[pnlKey]) - Number(b[pnlKey]))
          : rows.slice(0, 15).reverse(),
        country ? "country" : "symbol",
        [[country ? pnlKey : "pnlUsd", "公司盈亏"]],
        country ? 12 : 5,
      ),
    );
    if (country) {
      panels.push(
        chart(
          "volume",
          "每日成交额",
          days,
          "date",
          [["volumeUsd", "成交额(USD)"]],
          4,
        ),
        chart(
          "cash",
          "每日出入金",
          days,
          "date",
          [
            ["depositUsd", "入金"],
            ["withdrawalUsd", "出金"],
            ["netDepositUsd", "净入金"],
          ],
          4,
        ),
        chart(
          "daily",
          live ? "每日平仓盈亏（公司口径）" : "每日区间盈亏（公司口径）",
          days,
          "date",
          [
            ["dayTotalUsd", "区间盈亏"],
            ["cumulative", "累计盈亏"],
          ],
          4,
        ),
      );
      for (const [k, l] of [
        ["tradeVolumeUsd", "前十产品交易量"],
        [pnlKey, live ? "前十产品平仓盈亏" : "前十产品区间当日盈亏"],
        ["lots", "前十产品平仓手数"],
      ])
        panels.push(
          chart(
            "top" + k,
            l,
            [...symbols]
              .sort((a, b) => Math.abs(Number(b[k])) - Math.abs(Number(a[k])))
              .slice(0, 10),
            "symbol",
            [[k, l]],
            4,
          ),
        );
    }
    panels.push(
      table(
        "table",
        country ? "国家明细" : "品种盈亏明细",
        rows,
        country ? countryCols : symbolCols,
        country ? 12 : 7,
        country ? (
          <Button onClick={() => csv("countries", rows, countryCols)}>
            ⬇ {t("导出 CSV")}
          </Button>
        ) : undefined,
      ),
    );
    if (country)
      panels.push(
        table(
          "symtable",
          "品种盈亏（按选中国家 · 当前持仓 / 今日 · 公司口径）",
          countrySymbols,
          countrySymbolCols,
          12,
          <Button
            onClick={() =>
              csv("country-symbols", countrySymbols, countrySymbolCols)
            }
          >
            ⬇ {t("导出 CSV")}
          </Button>,
        ),
      );
  }
  function choose(v: typeof draft) {
    setDraft(v);
    if (v.from && v.to && v.from <= v.to) setQuery(v);
  }
  function run(v: typeof draft) {
    setQuery(v);
    snapshot.reload();
    facts.reload();
    exact.reload();
    daily.reload();
    sub.reload();
  }
  return (
    <div className="balance-report client-overview dealer-risk">
      <div className="balance-heading">
        <h1>{t(titles[kind])}</h1>
        <span>
          {t(
            live && kind === "symbol"
              ? "按所选期间的公司已实现平仓净盈亏统计"
              : subtitles[kind],
          )}
        </span>
      </div>
      <form
        className="panel balance-filters"
        onSubmit={(e) => {
          e.preventDefault();
          run(draft);
        }}
      >
        <div className="balance-filter-line">
          <label>
            {t("服务器")}
            <select
              value={draft.server}
              onChange={(e) =>
                choose({ ...draft, server: e.target.value, groups: [] })
              }
            >
              <option value="">{t("全部服务器")}</option>
              {(options.data?.servers ?? []).map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          </label>
          {(["from", "to"] as const).map((k) => (
            <label key={k}>
              {t(k === "from" ? "开始时间" : "结束时间")}
              <input
                type="date"
                required
                min={k === "from" ? source.from : draft.from}
                max={k === "to" ? source.to : draft.to}
                value={draft[k]}
                onChange={(e) => field(k, e.target.value)}
              />
            </label>
          ))}
          {recent && (
            <label>
              {t("账号 / 姓名 / 国家")}
              <Input
                value={draft.search}
                onChange={(e) => field("search", e.target.value)}
              />
            </label>
          )}
          {country &&
            (["countries", "symbols"] as const).map((k) => (
              <label key={k}>
                {t(k === "countries" ? "国家筛选" : "产品筛选")}
                <Select
                  mode="multiple"
                  allowClear
                  showSearch
                  popupMatchSelectWidth={false}
                  placeholder={t(k === "countries" ? "全部国家" : "全部产品")}
                  value={draft[k]}
                  onChange={(v) => choose({ ...draft, [k]: v })}
                  options={(k === "countries"
                    ? (source.countries ??
                      (countryOptions.data ?? [])
                        .map((r) => String(r.country))
                        .sort())
                    : source.symbols
                  ).map((value) => ({ value, label: value }))}
                />
              </label>
            ))}
          <BalanceGroups
            groups={options.data?.groups ?? []}
            selected={draft.groups}
            change={(v) => choose({ ...draft, groups: v })}
            retry={options.reload}
            {...access}
          />
          <BookFilter
            value={draft.book}
            change={(v) => choose({ ...draft, book: v })}
          />
          <Button autoInsertSpace={false} htmlType="submit" type="primary">
            {t("查询")}
          </Button>
          {periods.map((name) => (
            <Button
              key={name}
              autoInsertSpace={false}
              onClick={() => {
                const v = { ...draft, ...dates(name, source.to, recent) };
                if (live && v.from < source.from) v.from = source.from;
                setDraft(v);
                run(v);
              }}
            >
              {t(name)}
            </Button>
          ))}
          {!country && (
            <Button
              disabled={!facts.data}
              onClick={() =>
                recent
                  ? csv(
                      "recent-pnl-boards",
                      [
                        ...winners
                          .slice(0, 500)
                          .map((r) => ({ ...r, board: t("盈利榜") })),
                        ...losers
                          .slice(0, 500)
                          .map((r) => ({ ...r, board: t("亏损榜") })),
                      ],
                      [["board", "榜单"], ...clientCols],
                    )
                  : csv("symbol-pnl", rows, symbolCols)
              }
            >
              ⬇ {t(recent ? "导出榜单 CSV" : "导出 CSV")}
            </Button>
          )}
          <div ref={setToolbar} />
        </div>
      </form>
      <Failure
        error={
          snapshot.error ??
          facts.error ??
          exact.error ??
          daily.error ??
          sub.error ??
          cash.error ??
          history.error
        }
        retry={() => run(query)}
      />
      {live && !country && excluded > 0 && (
        <p role="status">{t("缺少美元换算的平仓笔数")} {excluded}</p>
      )}
      {live && native && (
        <p>
          {t(
            "国家缺失的交易归入「未填写」。区间盈亏采用已实现平仓净额，当前浮动盈亏单列。出入金按账户统计。",
          )}{" "}
          {t("缺少美元换算的平仓笔数")} {sum(native.countries, "unpriced")}
        </p>
      )}
      <ReportLayout
        name={"dealer-" + kind}
        panels={panels}
        toolbarTarget={toolbar}
      />
    </div>
  );
}
