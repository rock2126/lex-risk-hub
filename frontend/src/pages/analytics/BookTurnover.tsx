import { BarChartOutlined } from "@ant-design/icons";
import { useResource } from "../../api/client";
import type { Row } from "../../api/types";
import type { ReportPanel } from "../../components/ReportLayout";
import { t } from "../../i18n/locale";
import {
  numeric,
  compactMoney,
  metricChange,
  changeLabel,
  comparisonTitle,
} from "./RiskMetricCard";

type Point = { date: string; amount?: number };

function BookCard({
  book,
  series,
  total,
}: {
  book: string;
  series: Point[];
  total?: number;
}) {
  const amount = series.at(-1)?.amount;
  const prior = series.at(-2)?.amount;
  const change = metricChange(amount, prior);
  const share =
    amount !== undefined && total !== undefined && total > 0
      ? (amount / total) * 100
      : undefined;
  const peak = Math.max(0, ...series.map((p) => p.amount ?? 0));
  const title = t(book === "a" ? "A Book 成交额" : "B Book 成交额");
  return (
    <article className="book-turnover-card">
      <h3>{title}</h3>
      <strong>{amount === undefined ? "—" : compactMoney(amount)}</strong>
      <span
        className="turnover-change"
        data-sign={Math.sign(change ?? 0)}
        title={comparisonTitle(series.at(-2)?.date, prior, change)}
      >
        {changeLabel(change)}
      </span>
      <small>
        {t("占今日成交额")} {share === undefined ? "—" : share.toFixed(1) + "%"}
      </small>
      <div className="book-turnover-bars" role="list" aria-label={title}>
        {series.map(({ date, amount: value }) => (
          <div
            key={date}
            role="listitem"
            data-date={date}
            data-amount={value}
            title={
              date + " · " + (value === undefined ? "—" : compactMoney(value))
            }
          >
            {value !== undefined && (
              <i style={{ height: (peak ? (100 * value) / peak : 0) + "%" }} />
            )}
          </div>
        ))}
      </div>
    </article>
  );
}

export function bookTurnoverPanel(
  cards: React.ReactNode,
  id = "book-volume",
): ReportPanel {
  return {
    id,
    title: t("A / B Book 成交额"),
    icon: <BarChartOutlined />,
    width: 6,
    height: 12,
    fitSummary: true,
    content: <div className="book-turnover">{cards}</div>,
  };
}

type BookDay = { date: string; a?: number; b?: number };

function TurnoverCards({ days }: { days: BookDay[] }) {
  const last = days.at(-1);
  const total =
    last?.a !== undefined && last.b !== undefined ? last.a + last.b : undefined;
  return (["a", "b"] as const).map((book) => (
    <BookCard
      key={book}
      book={book}
      total={total}
      series={days.map((r) => ({ date: r.date, amount: r[book] }))}
    />
  ));
}

export function LiveBookTurnover({
  dates,
  trades,
}: {
  dates: string[];
  trades: Row[];
}) {
  const days = dates.map((date) => {
    const rows = trades.filter((r) => r.period === date);
    if (
      rows.some(
        (r) =>
          numeric(r.tradeVolumeUsd) === undefined ||
          numeric(r.turnoverFractionA) === undefined,
      )
    )
      return { date };
    const total = rows.reduce((n, r) => n + Number(r.tradeVolumeUsd), 0);
    const a = rows.reduce(
      (n, r) => n + Number(r.tradeVolumeUsd) * Number(r.turnoverFractionA),
      0,
    );
    return { date, a, b: total - a };
  });
  return <TurnoverCards days={days} />;
}

export function DemoBookTurnover({ scope }: { scope: string }) {
  const read = useResource<BookDay[]>(
    "/reports/hub-risk/book-turnover?" + new URLSearchParams({ scope }),
  );
  return <TurnoverCards days={read.data ?? []} />;
}
