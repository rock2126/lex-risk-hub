import { useState } from "react";
import { Button, Spin } from "antd";
import { useResource } from "../../api/client";
import type { Row } from "../../api/types";
import TradingPageTitle from "../../components/TradingPageTitle";
import { Failure } from "../../components/Results";
import ReportLayout from "../../components/ReportLayout";
import { t } from "../../i18n/locale";
import {
  emptyBalanceOptions,
  period,
  type BalanceOptions,
  type Preset,
} from "./balanceFilters";
import BalanceGroups from "./BalanceGroups";
import { BookFilter, type ProfileAccess } from "./dealerFilters";
import {
  initialFilters,
  type ClosedFilters,
  filterClosed,
  closedSymbols,
  netProfit,
} from "./closedReportData";
import {
  panel,
  dataTable,
  metrics,
  series,
  captions,
} from "./liveLedgerPanels";
import { positionFields, positionCaptions } from "./reportNumbers";
import { buckets, totals } from "./liveDealer";

type Range = Preset | "近 1 小时";
function rangeFor(range: Range, options: BalanceOptions) {
  if (!options.asOf) return { fromAt: "", toAt: "" };
  if (range !== "近 1 小时") return period(range, options);
  const { toAt } = period("当日", options);
  const fromAt = new Date(Date.parse(toAt + "Z") - 3600000)
    .toISOString()
    .slice(0, 16);
  return { fromAt, toAt };
}
function reportPath(f: ClosedFilters) {
  return (
    "/mt5/dealer/closed-report?" +
    new URLSearchParams({
      fromAt: f.fromAt,
      toAt: f.toAt,
      lookbackDays: f.lookbackDays,
    })
  );
}
function ClosedForm({
  options,
  search,
  ...access
}: ProfileAccess & { options: BalanceOptions; search: string }) {
  const params = new URLSearchParams(search);
  const [edits, setDraft] = useState<Partial<ClosedFilters>>({});
  const draft: ClosedFilters = {
    ...initialFilters,
    ...rangeFor("近 1 小时", options),
    login: params.get("login") ?? "",
    symbol: params.get("symbol") ?? "",
    ...edits,
  };
  const [applied, setApplied] = useState<ClosedFilters>();
  const [toolbar, setToolbar] = useState<HTMLDivElement | null>(null);
  const resource = useResource<Row[]>(applied ? reportPath(applied) : null);
  const rows = applied ? filterClosed(resource.data ?? [], applied) : [];
  const symbols = closedSymbols(rows);
  const days = Array.from(
    buckets(
      rows.map((r) => ({ ...r, day: String(r.closeTimeUtc).slice(0, 10) })),
      "day",
    ),
    ([day, trades]) => ({ day, profitUsd: netProfit(trades) }),
  ).sort((a, b) => a.day.localeCompare(b.day));
  const wins = rows.filter((r) => Number(r.clientPnlUsd) > 0).length,
    losses = rows.filter((r) => Number(r.clientPnlUsd) < 0).length;
  function feeTotal(key: string) {
    if (rows.some((r) => r.currency !== "USD" && r.currency !== "USC"))
      return null;
    return rows.reduce(
      (sum, r) => sum + Number(r[key] ?? 0) * (r.currency === "USC" ? 0.01 : 1),
      0,
    );
  }
  function update<K extends keyof ClosedFilters>(
    key: K,
    value: ClosedFilters[K],
  ) {
    setDraft((f) => ({ ...f, [key]: value }));
  }
  function run(next: ClosedFilters) {
    if (!next.fromAt || !next.toAt) return;
    if (applied && reportPath(next) === reportPath(applied)) resource.reload();
    setApplied(next);
  }
  function field(
    key: Exclude<keyof ClosedFilters, "groups">,
    label: string,
    type = "text",
    extra: React.InputHTMLAttributes<HTMLInputElement> = {},
  ) {
    return (
      <label>
        {t(label)}
        <input
          type={type}
          className="ant-input"
          value={draft[key]}
          onChange={(e) => update(key, e.target.value)}
          {...extra}
        />
      </label>
    );
  }
  function select(
    key: "server" | "holdOp" | "direction" | "currency",
    label: string,
    values: string[],
    names = values,
  ) {
    return (
      <label>
        {t(label)}
        <select
          value={draft[key]}
          onChange={(e) => update(key, e.target.value)}
        >
          {values.map((v, i) => (
            <option key={v} value={v}>
              {t(names[i] || "全部")}
            </option>
          ))}
        </select>
      </label>
    );
  }
  const headers = { ...captions, ...positionCaptions(true) };
  const aggregate = {
    symbol: "品种",
    positions: "持仓数",
    buyVolume: "买量",
    buyAvgPrice: "买均价",
    sellVolume: "卖量",
    sellAvgPrice: "卖均价",
    netVolume: "净量",
    profitUsd: "盈亏(USD)",
  };
  const ready = applied && resource.data;
  return (
    <div className="balance-report dealer-risk">
      <TradingPageTitle route="hub-report" />
      <form
        className="panel balance-filters"
        onSubmit={(e) => {
          e.preventDefault();
          run(draft);
        }}
      >
        <div className="balance-filter-line">
          {select("server", "服务器", ["", ...options.servers])}
          {field("fromAt", "开始时间", "datetime-local", {
            required: true,
            max: draft.toAt,
          })}
          {field("toAt", "结束时间", "datetime-local", {
            required: true,
            min: draft.fromAt,
          })}
          {field("groupMask", "账户组掩码", "text", { placeholder: "*" })}
          <BalanceGroups
            selected={draft.groups}
            change={(v) => update("groups", v)}
            groups={options.groups}
            label="指定账户组"
            {...access}
          />
          <BookFilter value={draft.book} change={(v) => update("book", v)} />
          {field("symbol", "品种")}
          {field("login", "账号")}
          {field("comment", "备注包含")}
          {field("commentNot", "备注不包含")}
          {field("lookbackDays", "开仓回看天数", "number", {
            min: 0,
            required: true,
          })}
          {select("holdOp", "持仓时长条件", [">", "≥", "=", "≤", "<"])}
          {field("holdSecs", "持仓秒数", "number", { min: 0, step: "any" })}
          {field("openFrom", "开仓时间从", "datetime-local", {
            max: draft.openTo || undefined,
          })}
          {field("openTo", "开仓时间到", "datetime-local", {
            min: draft.openFrom || undefined,
          })}
          {select(
            "direction",
            "类型",
            ["", "buy", "sell"],
            ["全部", "买", "卖"],
          )}
          {field("name", "姓名")}
          {select("currency", "币种", ["", ...options.currencies])}
          <Button htmlType="submit" type="primary">
            {t("查询")}
          </Button>
          {(
            [
              "近 1 小时",
              "当日",
              "近三日",
              "本周",
              "本月",
              "近 7 天",
            ] as Range[]
          ).map((range) => (
            <Button
              key={range}
              disabled={!options.asOf}
              onClick={() => {
                const next = { ...draft, ...rangeFor(range, options) };
                setDraft(next);
                run(next);
              }}
            >
              {t(range)}
            </Button>
          ))}
          <div ref={setToolbar} />
        </div>
      </form>
      <Failure error={resource.error} />
      {resource.loading && <Spin />}
      <ReportLayout
        name="live-hub-report"
        toolbarTarget={toolbar}
        panels={[
          {
            ...panel(
              "kpi",
              "",
              metrics([
                ["净盈亏 USD", ready ? netProfit(rows) : null],
                ["平仓笔数", ready ? rows.length : null],
                ["总手数", ready ? totals(rows, "volume") : null],
                [
                  "胜率",
                  ready && wins + losses
                    ? ((wins * 100) / (wins + losses)).toFixed(1) + "%"
                    : null,
                ],
                ["佣金 USD", ready ? feeTotal("commission") : null],
                ["隔夜费 USD", ready ? feeTotal("swap") : null],
              ]),
              12,
              2,
            ),
            fitSummary: true,
          },
          panel(
            "chart-bysymbol",
            "按品种已实现净盈亏",
            series(
              "按品种已实现净盈亏",
              symbols.slice(0, 15),
              "symbol",
              ["profitUsd"],
              false,
              (v) => {
                const next = { ...draft, symbol: v };
                setDraft(next);
                run(next);
              },
            ),
            6,
            8,
          ),
          panel(
            "chart-byday",
            "每日已实现净盈亏",
            series("每日已实现净盈亏", days, "day", ["profitUsd"], true),
            6,
            8,
          ),
          panel(
            "detail",
            "平仓明细 · Positions History",
            dataTable(
              "closed-deals",
              rows,
              positionFields(true),
              undefined,
              headers,
            ),
            12,
            11,
          ),
          panel(
            "aggregate",
            "按品种汇总",
            dataTable(
              "closed-symbols",
              symbols,
              Object.keys(aggregate),
              undefined,
              aggregate,
            ),
            12,
            9,
          ),
        ]}
      />
    </div>
  );
}
export function LiveClosedReport(props: ProfileAccess & { search: string }) {
  const options = useResource<BalanceOptions>("/reports/hub-balance/options");
  return (
    <>
      <Failure error={options.error} />
      <ClosedForm {...props} options={options.data ?? emptyBalanceOptions} />
    </>
  );
}
