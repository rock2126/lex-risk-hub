import { Radio } from "antd";
import { useState } from "react";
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
    .sort((a, b) => Math.abs(b.net) - Math.abs(a.net))
    .slice(0, 8);
  const max = Math.abs(ranked[0]?.net ?? 0);
  if (view !== "absolute") ranked.sort((a, b) => b.net - a.net);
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
      <div className="exposure-ranks">
        {ranked.map(({ currency, net }) => {
          const ratio = percent(net);
          return (
            <a key={currency} href={link(currency)}>
              <b>{currency}</b>
              <span className="exposure-track">
                <i
                  style={{
                    width: (max ? (100 * Math.abs(net)) / max : 0) + "%",
                  }}
                  data-negative={view !== "absolute" && net < 0}
                />
              </span>
              <span>
                {view === "percent"
                  ? ratio === undefined
                    ? "—"
                    : ratio.toFixed(1) + "%"
                  : money(view === "absolute" ? Math.abs(net) : net)}
              </span>
              {view === "net" && (
                <small>
                  {ratio === undefined ? "—" : ratio.toFixed(1) + "%"}
                </small>
              )}
            </a>
          );
        })}
      </div>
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
