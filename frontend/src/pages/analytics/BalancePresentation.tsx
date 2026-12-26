import { language, t } from "../../i18n/locale";
import type { Row } from "../../api/types";
import { accountPage } from "../../components/Results";
import "./balancePresentation.css";

export interface CashFlow {
  kind: string;
  entries: number;
  amountUsd: number | null;
  unconverted: number;
}

export const balanceKinds: Record<string, string> = {
  deposit: "外部入金",
  withdraw: "外部出金",
  refund_wd: "提现审核退款",
  transfer_in: "内部转入",
  transfer_out: "内部转出",
  refund_tf: "转账审核退款",
  transfer: "转账",
  credit: "信用",
  other: "其他",
};

const cards = [
  { id: "deposit", kinds: ["deposit"], label: "外部入金" },
  { id: "withdraw", kinds: ["withdraw"], label: "外部出金" },
  { id: "refund-wd", kinds: ["refund_wd"], label: "提现审核退款" },
  {
    id: "net",
    kinds: ["deposit", "withdraw", "refund_wd"],
    label: "净入金",
    formula: "外部入金 + 外部出金 + 提现审核退款",
  },
  { id: "transfer-in", kinds: ["transfer_in"], label: "内部转入" },
  { id: "transfer-out", kinds: ["transfer_out"], label: "内部转出" },
  { id: "refund-tf", kinds: ["refund_tf"], label: "转账审核退款" },
  {
    id: "internal-net",
    kinds: ["transfer_in", "transfer_out", "refund_tf"],
    label: "净内部入金",
    formula: "内部转入 + 内部转出 + 转账审核退款",
  },
  { id: "count", kinds: [], label: "总笔数" },
];
const decimal = new Intl.NumberFormat("en-US", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const usd = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});
const compactUsd = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  notation: "compact",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const countFormat = new Intl.NumberFormat("en-US");

function entryCount(n: number) {
  return language === "zh"
    ? countFormat.format(n) + " 笔"
    : countFormat.format(n) + (n === 1 ? " entry" : " entries");
}

export function BalanceCards({ totals }: { totals?: CashFlow[] }) {
  return (
    <div
      className="balance-kpis panel-handle"
      role="group"
      aria-label={t("汇总")}
    >
      {cards.map((metric) => (
        <BalanceMetric key={metric.id} metric={metric} totals={totals} />
      ))}
    </div>
  );
}

function BalanceMetric({
  metric,
  totals,
}: {
  metric: (typeof cards)[number];
  totals?: CashFlow[];
}) {
  const count = metric.id === "count";
  const rows = (totals ?? []).filter(
    (r) => count || metric.kinds.includes(r.kind),
  );
  const entries = rows.reduce((sum, r) => sum + r.entries, 0);
  const unconverted = rows.reduce((sum, r) => sum + r.unconverted, 0);
  const sum = rows.reduce((value, r) => value + (r.amountUsd ?? 0), 0);
  // No converted value can be inferred when an FX rate is missing.
  const available = Boolean(totals) && (count || unconverted === 0);
  const tone = count
    ? "neutral"
    : sum < 0 || (sum === 0 && ["withdraw", "transfer-out"].includes(metric.id))
      ? "negative"
      : "positive";
  let detail = metric.formula ? t(metric.formula) : entryCount(entries);
  if (count) detail = t("全部");
  else if (unconverted)
    detail = t("缺少汇率的流水") + " · " + entryCount(unconverted);
  else if (metric.id === "withdraw") detail += " · " + t("不含提现审核退款");
  return (
    <div
      className="balance-metric"
      data-balance-card={metric.id}
      data-tone={tone}
    >
      <h2>
        {t(metric.label)}
        {!count && " (USD)"}
      </h2>
      <strong title={available && !count ? usd.format(sum) : undefined}>
        {available
          ? count
            ? countFormat.format(entries)
            : compactUsd.format(sum)
          : "—"}
      </strong>
      <small title={totals ? detail : undefined}>{totals ? detail : "—"}</small>
    </div>
  );
}

const columns = [
  ["dealTimeUtc", "时间"],
  ["server", "服务器"],
  ["login", "账号"],
  ["name", "姓名"],
  ["dealId", "订单号"],
  ["group", "组"],
  ["kind", "类型"],
  ["ccy", "CCY"],
  ["amount", "金额(原币)"],
  ["amountUsd", "金额(USD)"],
  ["comment", "备注"],
] as const;
type Key = (typeof columns)[number][0];
type Direction = "asc" | "desc";
const numericKeys = new Set<Key>(["login", "dealId", "amount", "amountUsd"]);

export function balanceRange(total: number, page: number, pageSize: number) {
  const first = total ? (page - 1) * pageSize + 1 : 0;
  const last = Math.min(page * pageSize, total);
  return language === "zh"
    ? "共 " +
        countFormat.format(total) +
        " 笔 · 第 " +
        countFormat.format(first) +
        "–" +
        countFormat.format(last) +
        " 行"
    : "Rows " +
        countFormat.format(first) +
        "–" +
        countFormat.format(last) +
        " of " +
        countFormat.format(total);
}

function balanceCell(row: Row, key: Key) {
  const value = row[key];
  if (value == null || value === "") return "—";
  if (key === "amount" || key === "amountUsd") {
    const number = Number(value);
    if (
      !Number.isFinite(number) ||
      (key === "amountUsd" && row.usdOk === false)
    )
      return "—";
    return (
      <span
        className="balance-amount"
        data-tone={
          number > 0 ? "positive" : number < 0 ? "negative" : "neutral"
        }
      >
        {(key === "amountUsd" ? usd : decimal).format(number)}
      </span>
    );
  }
  if (key === "kind") {
    const kind = String(value);
    return (
      <span className="balance-kind" data-kind={kind}>
        {t(balanceKinds[kind] ?? kind)}
      </span>
    );
  }
  if (key === "dealTimeUtc") {
    return String(row.dealTimeServer ?? value)
      .slice(0, 19)
      .replace("T", " ");
  }
  if (key === "login") {
    const link = accountPage(
      row,
      typeof row.platform === "string" ? row.platform.toLowerCase() : undefined,
    );
    if (link) return <a href={link}>{String(value)}</a>;
  }
  return String(value);
}

interface DetailProps {
  rows: Row[];
  total: number;
  page: number;
  pageSize: number;
  loading?: boolean;
  sort: string;
  direction: Direction;
  onSort: (key: string, direction: Direction) => void;
  onPage: (page: number, pageSize: number) => void;
}

export function BalanceDetails({
  rows,
  total,
  page,
  pageSize,
  sort,
  direction,
  onSort,
  onPage,
  loading,
}: DetailProps) {
  const pageCount = Math.max(1, Math.ceil(total / pageSize));
  return (
    <div className="balance-detail" aria-busy={loading}>
      <div
        className="balance-table-scroll"
        tabIndex={0}
        aria-label={t("余额变化明细")}
      >
        <table aria-label={t("余额变化明细")}>
          <thead>
            <tr>
              {columns.map(([key, label]) => {
                const active = sort === key;
                const next = active
                  ? direction === "asc"
                    ? "desc"
                    : "asc"
                  : ["amount", "amountUsd", "login", "dealTimeUtc"].includes(
                        key,
                      )
                    ? "desc"
                    : "asc";
                return (
                  <th
                    key={key}
                    scope="col"
                    className={
                      numericKeys.has(key) ? "balance-number" : undefined
                    }
                    aria-sort={
                      active
                        ? direction === "asc"
                          ? "ascending"
                          : "descending"
                        : undefined
                    }
                  >
                    <button type="button" onClick={() => onSort(key, next)}>
                      {t(label)}
                      {active && (
                        <span className="balance-sort" aria-hidden="true">
                          {direction === "asc" ? "▲" : "▼"}
                        </span>
                      )}
                    </button>
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr
                key={JSON.stringify([
                  row.server,
                  row.login,
                  row.dealId,
                  row.dealTimeUtc,
                ])}
              >
                {columns.map(([key]) => (
                  <td
                    key={key}
                    className={
                      numericKeys.has(key) ? "balance-number" : undefined
                    }
                  >
                    {balanceCell(row, key)}
                  </td>
                ))}
              </tr>
            ))}
            {!rows.length && (
              <tr>
                <td colSpan={columns.length} className="balance-empty">
                  {loading ? null : t("暂无数据")}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <div className="balance-pager">
        <button
          type="button"
          disabled={page <= 1 || loading}
          onClick={() => onPage(1, pageSize)}
        >
          « {t("首页")}
        </button>
        <button
          type="button"
          disabled={page <= 1 || loading}
          onClick={() => onPage(page - 1, pageSize)}
        >
          ‹ {t("上一页")}
        </button>
        <span>
          {language === "zh"
            ? "第 " + page + " / " + pageCount + " 页"
            : "Page " + page + " / " + pageCount}
        </span>
        <button
          type="button"
          disabled={page >= pageCount || loading}
          onClick={() => onPage(page + 1, pageSize)}
        >
          {t("下一页")} ›
        </button>
        <button
          type="button"
          disabled={page >= pageCount || loading}
          onClick={() => onPage(pageCount, pageSize)}
        >
          {t("末页")} »
        </button>
        <label>
          {t("每页行数")}{" "}
          <select
            value={pageSize}
            onChange={(e) => onPage(1, Number(e.currentTarget.value))}
          >
            {[50, 100, 200, 500, 1000, 2000].map((size) => (
              <option key={size} value={size}>
                {size}
              </option>
            ))}
          </select>
        </label>
        <span>{balanceRange(total, page, pageSize)}</span>
      </div>
    </div>
  );
}
