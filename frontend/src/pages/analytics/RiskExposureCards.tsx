import "./riskMetrics.css";
import { Fragment, useState } from "react";
import { Empty, Radio } from "antd";
import type { Row } from "../../api/types";
import { ResultTable } from "../../components/Results";
import { t } from "../../i18n/locale";
import type { LiquidityAccount } from "../Liquidity";
import { money } from "./Kpis";

export function CurrencyExposureCard({
  rows,
  scope,
  equity,
}: {
  rows: Row[];
  scope: string;
  equity?: number;
}) {
  const [view, setView] = useState<"net" | "absolute" | "percent">("net");
  const percent = (value: number) =>
    equity && equity > 0 ? (value / equity) * 100 : undefined;
  const ranked = rows
    .filter((row) => typeof row.netUsd === "number")
    .map((row) => ({
      currency: String(row.currency),
      net: Number(row.netUsd),
    }))
    .sort(
      (a, b) =>
        Math.abs(b.net) - Math.abs(a.net) ||
        a.currency.localeCompare(b.currency),
    )
    .slice(0, 8);
  if (view !== "absolute")
    ranked.sort(
      (a, b) =>
        Number(b.net >= 0) - Number(a.net >= 0) ||
        Math.abs(b.net) - Math.abs(a.net),
    );
  const values = ranked.map(({ net }) =>
    view === "absolute"
      ? Math.abs(net)
      : view === "percent"
        ? percent(net)
        : net,
  );
  const measured = values.filter((v): v is number => v !== undefined);
  const low = Math.min(0, ...measured),
    high = Math.max(0, ...measured);
  const roughStep = (high - low || 1) / 4;
  const power = 10 ** Math.floor(Math.log10(roughStep));
  const step =
    ([1, 2, 5, 10].find((n) => n * power >= roughStep) ?? 10) * power;
  const min = Math.floor(low / step) * step,
    max = Math.ceil(high / step) * step;
  const position = (n: number) => (100 * (n - min)) / (max - min || 1);
  const ticks = Array.from(
    { length: Math.round((max - min) / step) + 1 },
    (_, i) => min + i * step,
  );
  const headers =
    view === "net"
      ? ["净敞口", "占净权益比例"]
      : view === "percent"
        ? ["占净权益比例", "净敞口"]
        : ["绝对敞口"];
  const link = (currency?: string) => {
    const params = new URLSearchParams();
    if (scope) params.set("scope", scope);
    if (currency) params.set("currency", currency);
    return "#/hub-currency" + (params.size ? "?" + params : "");
  };
  return (
    <>
      <Radio.Group
        value={view}
        onChange={(e) => setView(e.target.value)}
        size="small"
        options={[
          { value: "net", label: t("净敞口") },
          { value: "absolute", label: t("绝对敞口") },
          { value: "percent", label: t("占净权益比例") },
        ]}
        optionType="button"
      />
      {!measured.length ? (
        <Empty description={t("暂无数据")} />
      ) : (
        <div className="exposure-ranks" data-view={view}>
          <span />
          <span />
          {headers.map((h) => (
            <small key={h}>{t(h)}</small>
          ))}
          {ranked.map(({ currency, net }, i) => {
            const pct = percent(net);
            const ratio = pct === undefined ? "—" : pct.toFixed(1) + "%";
            const value = values[i] ?? 0;
            const cells =
              view === "absolute"
                ? [money(Math.abs(net))]
                : view === "percent"
                  ? [ratio, money(net)]
                  : [money(net), ratio];
            return (
              <Fragment key={currency}>
                <a href={link(currency)}>{currency}</a>
                <span className="exposure-track">
                  <em style={{ left: position(0) + "%" }} />
                  <i
                    data-sign={view === "absolute" ? 0 : Math.sign(net)}
                    style={{
                      left: position(Math.min(0, value)) + "%",
                      width: Math.abs(position(value) - position(0)) + "%",
                    }}
                  />
                </span>
                {cells.map((v, j) => (
                  <span
                    className="exposure-value"
                    data-sign={view === "absolute" ? 0 : Math.sign(net)}
                    key={j}
                  >
                    {v}
                  </span>
                ))}
              </Fragment>
            );
          })}
          <span />
          <div className="exposure-axis">
            {ticks.map((n) => (
              <small key={n} style={{ left: position(n) + "%" }}>
                {Number((view === "percent" ? n : n / 1e6).toPrecision(3))}
                {view === "percent" ? "%" : ""}
              </small>
            ))}
          </div>
          <span className="exposure-unit">
            {view === "percent" ? "%" : "USD (M)"}
          </span>
        </div>
      )}
      <a href={link()}>{t("查看全部货币敞口")} →</a>
    </>
  );
}

export function LiquidityBreakdown({
  accounts,
}: {
  accounts: LiquidityAccount[];
}) {
  const rows = accounts.map((a) => ({
    ...a,
    current: a.snapshotEquity ?? a.manualCurrent,
  }));
  const total = rows.reduce((sum, r) => sum + (r.current ?? 0), 0);
  const totals: Row = { label: t("合计") };
  for (const key of ["beginning", "current", "netDeposit", "pnl"] as const) {
    totals[key] =
      rows.length && rows.every((r) => r[key] != null)
        ? rows.reduce((sum, r) => sum + Number(r[key]), 0)
        : null;
  }
  return (
    <>
      <div className="lp-shares">
        {rows.map((r) => (
          <span key={r.id}>
            {r.label}{" "}
            <b>
              {r.current !== null && total > 0
                ? ((100 * r.current) / total).toFixed(1) + "%"
                : "—"}
            </b>
          </span>
        ))}
      </div>
      <ResultTable
        rows={rows.length ? [...rows, totals] : []}
        loading={false}
        captions={{
          label: "LP",
          beginning: "Beginning",
          current: "Current",
          marginUtilPct: t("保证金使用率"),
          netDeposit: "Net Deposit",
          pnl: "A-Book P/L",
          action: "Action",
        }}
        fields={[
          "label",
          "beginning",
          "current",
          "marginUtilPct",
          "netDeposit",
          "pnl",
          "action",
        ]}
        formatCell={(key, value, row) =>
          key === "action" && row.id ? (
            <a href="#/liquidity">{t("查看")}</a>
          ) : typeof value === "number" ? (
            key === "marginUtilPct" ? (
              value.toFixed(2) + "%"
            ) : (
              value.toLocaleString("en-US", {
                style: "currency",
                currency: "USD",
              })
            )
          ) : undefined
        }
      />
      <a href="#/liquidity">{t("流动性提供商")} →</a>
    </>
  );
}
