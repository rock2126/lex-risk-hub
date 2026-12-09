import { Empty, Spin } from "antd";
import type { Row } from "../../api/types";
import { t } from "../../i18n/locale";
import FinanceSeries from "./FinanceSeries";
import "./riskMetrics.css";
import { money } from "./Kpis";

export function TurnoverRanking({
  rows,
  loading,
}: {
  rows: Row[];
  loading: boolean;
}) {
  if (loading) return <Spin />;
  const ranked = rows
    .flatMap(({ symbol, tradeVolumeUsd }) =>
      typeof symbol === "string" &&
      typeof tradeVolumeUsd === "number" &&
      tradeVolumeUsd >= 0
        ? [{ symbol, turnover: tradeVolumeUsd }]
        : [],
    )
    .sort((a, b) => b.turnover - a.turnover || a.symbol.localeCompare(b.symbol))
    .slice(0, 20);
  if (!ranked.length) return <Empty description={t("没有匹配的记录")} />;
  return (
    <>
      <FinanceSeries
        title={t("成交额前 20 品种")}
        labels={ranked.map((r) => r.symbol)}
        horizontal
        descending
        dollars
        series={[
          {
            name: t("成交额(USD)"),
            color: "#4f8cff",
            values: ranked.map((r) => r.turnover),
          },
        ]}
      />
      <ol className="chart-data-list">
        {ranked.map(({ symbol, turnover }) => (
          <li key={symbol}>
            <span>{symbol}</span>{" "}
            <data value={turnover}>{money(turnover)}</data>
          </li>
        ))}
      </ol>
    </>
  );
}

export function ServerCards({ rows }: { rows: Row[] }) {
  if (!rows.length) return <Empty description={t("没有匹配的记录")} />;
  return (
    <div className="risk-server-cards">
      {rows.map((row) => {
        const count = (v: unknown) =>
          typeof v === "number" ? v.toLocaleString("en-US") : "—";
        return (
          <article key={String(row.server)}>
            <h3>
              <span translate="no">{String(row.serverName ?? row.server)}</span>
              {row.connected != null && (
                <i
                  role="img"
                  aria-label={t(row.connected ? "在线" : "离线")}
                  data-online={Boolean(row.connected)}
                />
              )}
            </h3>
            <dl>
              {Object.entries({
                equity: "权益",
                floatingProfit: "浮动盈亏",
                balance: "余额",
                margin: "占用保证金",
              }).map(([key, label]) => (
                <div key={key}>
                  <dt>{t(label)}</dt>
                  <dd
                    data-sign={
                      key === "floatingProfit"
                        ? Math.sign(Number(row[key]))
                        : undefined
                    }
                  >
                    {typeof row[key] === "number" ? money(row[key]) : "—"}
                  </dd>
                </div>
              ))}
              <div>
                <dt>{t("保证金水平")}</dt>
                <dd>
                  {typeof row.marginLevel === "number"
                    ? row.marginLevel.toLocaleString("en-US", {
                        maximumFractionDigits: 1,
                      }) + "%"
                    : "—"}
                </dd>
              </div>
              <div>
                <dt>{t("账户 / 持仓")}</dt>
                <dd>
                  {count(row.accountCount)} / {count(row.openPositionCount)}
                </dd>
              </div>
            </dl>
          </article>
        );
      })}
    </div>
  );
}
