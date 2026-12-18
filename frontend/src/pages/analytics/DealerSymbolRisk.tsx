import { dataMode } from "../../api/mode";
import { downloadCsv } from "../../api/csv";
import { completeTotal, symbolRows, shiftDay, type DealerFact } from "./liveDealer";
import { Button, Modal } from "antd";
import { useState } from "react";
import { t } from "../../i18n/locale";
import { useResource } from "../../api/client";
import type { Row } from "../../api/types";
import { Failure } from "../../components/Results";
import ReportLayout from "../../components/ReportLayout";
import FinanceSeries from "./FinanceSeries";
import BalanceGroups from "./BalanceGroups";
import ExposureLimits from "./ExposureLimits";
import { BookFilter, groupBook, type ProfileAccess } from "./dealerFilters";
import { reportNumber } from "./reportNumbers";
import { useDealerHistory } from "./DealerHistory";
import "./dealerRisk.css";

const columns: [string, string][] = [
  ["symbol", "品种"],
  ["category", "类别"],
  ["longLots", "多头"],
  ["shortLots", "空头"],
  ["netLots", "净手数"],
  ["positionCount", "持仓数"],
  ["netNotionalUsd", "净名义额 (USD)"],
  ["longVolumeUsd", "多头名义额"],
  ["shortVolumeUsd", "空头名义额"],
  ["dayPnlUsd", "今日盈亏"],
  ["realisedUsd", "已实现"],
  ["floatingChangeUsd", "浮动变化"],
  ["unrealisedUsd", "未实现(浮动)"],
  ["tradeVolumeUsd", "成交额(USD)"],
  ["volumeAUsd", "A Book 成交额(USD)"],
  ["volumeBUsd", "B Book 成交额(USD)"],
  ["profitPerMm", "当前 DPM"],
  ["servers", "服务器"],
];
const dollars = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  notation: "compact",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const amount = (n: number | null) => n == null ? "—" : dollars.format(n);
const combine = (a: number | null, b: number | null) => a == null || b == null ? null : a + b;
type Scopes = Record<string, Row[]>;
const total = (rows: Row[], key: string) =>
  rows.reduce((s, r) => s + Number(r[key] ?? 0), 0);
function scopedRows(
  scopes: Scopes,
  server: string,
  groups: string[],
  book: string,
) {
  if (!groups.length) return scopes[[server, "", book].join("|")] ?? [];
  const selected = groups.filter((g) => !book || groupBook(g) === book);
  if (selected.length === 1)
    return scopes[[server, selected[0], ""].join("|")] ?? [];
  const rowsBySymbol = new Map<string, Row[]>(),
    serversBySymbol = new Map<string, Set<string>>();
  for (const [key, records] of Object.entries(scopes)) {
    const [srv, g, b] = key.split("|");
    if (!srv || b || !selected.includes(g) || (server && server !== srv))
      continue;
    for (const r of records) {
      const sym = String(r.symbol);
      if (!rowsBySymbol.has(sym)) {
        rowsBySymbol.set(sym, []);
        serversBySymbol.set(sym, new Set());
      }
      rowsBySymbol.get(sym)!.push(r);
      serversBySymbol.get(sym)!.add(srv);
    }
  }
  return [...rowsBySymbol].map(([sym, parts]) => {
    const r: Row = { ...parts[0] };
    for (const [key] of columns.slice(2))
      r[key] = parts.every((p) => p[key] == null) ? null : total(parts, key);
    r.servers = serversBySymbol.get(sym)!.size;
    r.profitPerMm = Number(r.tradeVolumeUsd)
      ? (Number(r.dayPnlUsd) * 1e6) / Number(r.tradeVolumeUsd)
      : null;
    return r;
  });
}
function exportRows(rows: Row[]) {
  downloadCsv("symbol-risk", columns.map(([, label]) => t(label)),
    rows.map((r) => columns.map(([key]) => key === "category" ? t(String(r[key] ?? "")) : r[key])),
  );
}
export default function DealerSymbolRisk({ editLimits, ...access }: ProfileAccess & { editLimits: boolean }) {
  const live = dataMode() === "live";
  const [limitsOpen, setLimitsOpen] = useState(false);
  const data = useResource<Scopes>(
    live ? null : "/reports/hub-symrisk/dealer-scopes",
  );
  const options = useResource<{
    servers: string[];
    groups: string[];
    offsetMinutes: number;
    asOf: string;
  }>(live ? "/reports/hub-balance/options" : null);
  const end = options.data
    ? new Date(
        Date.parse(options.data.asOf) + options.data.offsetMinutes * 60000,
      )
        .toISOString()
        .slice(0, 13)
    : "";
  const today = end.slice(0, 10);
  const native = useResource<DealerFact[]>(
    live ? "/mt5/dealer/positions" : null,
  );
  const fills = useResource<DealerFact[]>(
    today
      ? "/mt5/dealer/fills?hourly=true&from=" +
          shiftDay(today, -1) +
          "&to=" +
          today
      : null,
  );
  const ready = live ? native.data && fills.data : data.data;
  const refresh = () => {
    data.reload();
    native.reload();
    fills.reload();
    options.reload();
  };

  const scopes = data.data ?? {};
  const [server, setServer] = useState(""),
    [category, setCategory] = useState(""),
    [symbol, setSymbol] = useState(""),
    [groups, setGroups] = useState<string[]>([]),
    [book, setBook] = useState("");
  const [sort, setSort] = useState("netNotionalUsd"),
    [desc, setDesc] = useState(true),
    [toolbar, setToolbar] = useState<HTMLDivElement | null>(null);
  const scope = (r: DealerFact) =>
    (!server || r.server === server) &&
    (!groups.length || groups.includes(r.group)) &&
    (!book || r.book === book);
  const all = live
    ? symbolRows(
        (native.data ?? []).filter(scope),
        (fills.data ?? []).filter(
          (r) => scope(r) && String(r.period).startsWith(today),
        ),
      )
    : scopedRows(scopes, server, groups, book);
  const rows = all
    .filter(
      (r) =>
        (!symbol || r.symbol === symbol) &&
        (!category || r.category === category),
    )
    .sort((a, b) => {
      const aVal = a[sort],
        bVal = b[sort];
      return (
        (desc ? -1 : 1) *
        (typeof aVal === "string"
          ? aVal.localeCompare(String(bVal))
          : Number(aVal) - Number(bVal))
      );
    });
  const top = [...rows]
    .sort(
      (a, b) =>
        Math.abs(Number(b.netNotionalUsd)) - Math.abs(Number(a.netNotionalUsd)),
    )
    .slice(0, 15);
  const keys = Object.keys(scopes).map((k) => k.split("|"));
  const groupOptions = live
    ? (options.data?.groups ?? [])
    : keys
        .filter(([s, g]) => s === server && g)
        .map((k) => k[1])
        .sort();
  const demoHistory = useDealerHistory(
    server,
    category || symbol ? rows.map((r) => String(r.symbol)) : undefined,
    !live,
  );
  const hours = Array.from({ length: end ? 24 : 0 }, (_, i) =>
    new Date(Date.parse(end + ":00:00Z") - (23 - i) * 3600000)
      .toISOString()
      .slice(0, 13),
  );
  const hourly = new Map(hours.map((at) => [at, [0, 0]]));
  const missingHours = new Set<string>();
  for (const r of fills.data ?? []) {
    const hour = String(r.period).slice(0, 13);
    const value = hourly.get(hour);
    if (
      !value ||
      !scope(r) ||
      (category && category !== r.category) ||
      (symbol && symbol !== r.symbol)
    )
      continue;
    if (r.pnlUsd == null) {
      missingHours.add(hour);
      continue;
    }
    value[0] += Number(r.pnlUsd) * r.fractionA;
    value[1] += Number(r.pnlUsd) * (1 - r.fractionA);
  }
  const history = live
    ? [
        "过去24小时已实现盈亏（按当前 A/B 比例试算）",
        "服务器过去24小时已实现盈亏",
      ].map((title, i) => ({
        id: i ? "srvpnl" : "abpnl",
        title: t(title),
        width: 12,
        height: 8,
        content: (
          <FinanceSeries
            title={t(title)}
            labels={hours.map((h) => h.slice(11) + ":00")}
            series={(i
              ? [options.data?.servers[0] ?? "MT5"]
              : ["A Book", "B Book"]
            ).map((name, j) => ({
              name,
              values: [...hourly].map(([hour, [a, b]]) =>
                missingHours.has(hour) ? null : i ? a + b : j ? b : a,
              ),
              line: true,
              color: j ? "#35d99b" : "#508bff",
            }))}
          />
        ),
      }))
    : demoHistory;
  const sum = (key: string) => live ? completeTotal(all, key) : total(all, key),
    day = sum(live ? "realisedUsd" : "dayPnlUsd"),
    net = sum("netNotionalUsd"),
    realised = sum("realisedUsd"),
    floating = sum("unrealisedUsd"),
    combined = combine(realised, floating),
    gross = combine(sum("longVolumeUsd"), sum("shortVolumeUsd"));
  const unpriced = live && (missingHours.size > 0 ||
    [day, net, combined, gross, sum("tradeVolumeUsd")].some((v) => v == null));
  const cards = [
    ["品种数", all.length, live ? "有持仓或当日成交" : "当前有持仓的品种", ""],
    [
      live ? "今日已实现盈亏" : "今日盈亏合计",
      amount(day),
      "公司口径 · 正=公司赚",
      day,
    ],
    ["净敞口合计 (USD)", amount(net), "Σ净名义额（多−空）", net],
    [
      "总名义额 gross (USD)",
      amount(gross),
      "Σ(多头+空头)名义额",
      "",
    ],
    [
      "已实现+未实现",
      amount(combined),
      t("已实现") +
        " " +
        amount(realised) +
        " · " +
        t("浮动") +
        " " +
        amount(floating),
      combined,
    ],
    [
      "今日成交额",
      amount(sum("tradeVolumeUsd")),
      "A " + amount(sum("volumeAUsd")) + " · B " + amount(sum("volumeBUsd")),
      "",
    ],
  ];
  const select = (
    title: string,
    placeholder: string,
    value: string,
    items: string[],
    change: (v: string) => void,
  ) => (
    <label>
      {t(title)}
      <select
        aria-label={t(title)}
        value={value}
        onChange={(e) => change(e.target.value)}
      >
        <option value="">{t(placeholder)}</option>
        {items.map((v) => (
          <option key={v} value={v}>
            {t(v)}
          </option>
        ))}
      </select>
    </label>
  );
  return (
    <div className="balance-report dealer-risk">
      <div className="balance-heading">
        <h1>{t("品种风险")}</h1>
        <span>{t("按品种的净敞口 / 名义额 / 今日盈亏（跨服务器）")}</span>
      </div>
      <section className="panel balance-filters">
        <p>{t("按品种的净敞口 / 名义额 / 今日盈亏（跨服务器叠加）")}</p>
        <p>
          {t(
            live
              ? "盈亏为公司口径，A/B 成交额按当前规则试算。缺少日终估值时，浮动变化与 DPM 留空。"
              : "盈亏类为公司口径（正 = 公司赚）。名义额为净敞口 USD，当前 DPM 为今日区间盈亏（公司）除以百万美元成交额。",
          )}
        </p>
        <div className="balance-filter-line">
          {select(
            "服务器筛选",
            "全部服务器",
            server,
            live
              ? (options.data?.servers ?? [])
              : [...new Set(keys.map((k) => k[0]).filter(Boolean))].sort(),
            (v) => {
              setServer(v);
              setGroups([]);
              setSymbol("");
            },
          )}
          {select(
            "按品种类别筛选",
            "全部类别",
            category,
            live
              ? [...new Set(all.map((r) => String(r.category)))].sort()
              : ["外汇", "金属", "能源", "指数", "加密", "股票", "其他"],
            (v) => {
              setCategory(v);
              setSymbol("");
            },
          )}
          {select(
            "按产品(品种)筛选",
            "全部产品",
            symbol,
            all
              .filter((r) => !category || r.category === category)
              .map((r) => String(r.symbol))
              .sort(),
            setSymbol,
          )}
          <BalanceGroups
            groups={groupOptions}
            selected={groups}
            change={(v) => {
              setGroups(v);
              setSymbol("");
            }}
            retry={refresh}
            {...access}
          />
          <BookFilter
            value={book}
            change={(v) => {
              setBook(v);
              setSymbol("");
            }}
          />
          <Button onClick={refresh}>{t("刷新")}</Button>
          <Button onClick={() => setLimitsOpen(true)}>{t("敞口限额")}</Button>
          <Button onClick={() => exportRows(rows)} disabled={!ready}>
            ⬇ {t("导出 CSV")}
          </Button>
          <div ref={setToolbar} />
        </div>
      </section>
      <Modal open={limitsOpen} footer={null} width={1040} destroyOnHidden
        title={t("敞口限额")} onCancel={() => setLimitsOpen(false)}>
        <ExposureLimits editable={editLimits} />
      </Modal>
      <Failure
        error={options.error ?? native.error ?? fills.error ?? data.error}
        retry={refresh}
      />
      {unpriced && <p role="status">{t("部分记录缺少美元估值，相关合计显示为 —。")}</p>}
      <ReportLayout
        name={live ? "live-symbol-risk" : "demo-hub-symrisk-overview"}
        toolbarTarget={toolbar}
        panels={[
          {
            id: "kpi",
            title: "",
            width: 12,
            height: 2,
            fitSummary: true,
            content: (
              <div className="symbol-cards panel-handle">
                {cards.map(([label, value, note, tone]) => (
                  <article
                    key={label}
                    className="balance-metric"
                    data-tone={
                      tone
                        ? Number(tone) > 0
                          ? "positive"
                          : "negative"
                        : undefined
                    }
                    title={t("全部品种，不随类别或产品筛选")}
                  >
                    <h2>{t(String(label))}</h2>
                    <strong>{ready ? value : "—"}</strong>
                    <small>{t(String(note))}</small>
                  </article>
                ))}
              </div>
            ),
          },
          {
            id: "chart",
            title: t("净 USD 敞口（前 15 品种）"),
            width: 5,
            height: 9,
            content: (
              <FinanceSeries
                horizontal
                title={t("净 USD 敞口（前 15 品种）")}
                labels={[...top].reverse().map((r) => String(r.symbol))}
                series={[
                  {
                    name: "USD",
                    values: [...top]
                      .reverse()
                      .map((r) => r.netNotionalUsd == null ? null : Number(r.netNotionalUsd)),
                    color: "#508bff",
                    signed: true,
                  },
                ]}
              />
            ),
          },
          {
            id: "table",
            title: t("品种风险明细"),
            headerAction: (
              <small>
                {rows.length} {t("个品种")}
              </small>
            ),
            width: 7,
            height: 9,
            content: (
              <div className="symbol-table">
                <table>
                  <thead>
                    <tr>
                      {columns.map(([k, l]) => (
                        <th
                          key={k}
                          data-numeric={k !== "symbol" && k !== "category"}
                          aria-sort={
                            sort === k
                              ? desc
                                ? "descending"
                                : "ascending"
                              : undefined
                          }
                        >
                          <button
                            onClick={() => {
                              setSort(k);
                              setDesc(sort === k ? !desc : true);
                            }}
                          >
                            {t(l)}
                            {sort === k ? (desc ? "▼" : "▲") : ""}
                          </button>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r) => (
                      <tr key={String(r.symbol)}>
                        {columns.map(([k]) => (
                          <td
                            key={k}
                            data-numeric={k !== "symbol" && k !== "category"}
                          >
                            {reportNumber(
                              k === "volumeAUsd" || k === "volumeBUsd"
                                ? "tradeVolumeUsd"
                                : k,
                              r[k],
                            ) ??
                              (r[k] == null
                                ? "—"
                                : k === "category"
                                  ? t(String(r[k]))
                                  : String(r[k]))}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ),
          },
          ...history,
        ]}
      />
    </div>
  );
}
