import { Button } from "antd";
import { dataMode } from "../../api/mode";
import { t } from "../../i18n/locale";
import { reportNumber } from "./reportNumbers";
import type { ReportPanel } from "../../components/ReportLayout";

export interface ClientRow {
  server: string;
  login: string;
  name: string;
  country: string;
  group: string;
  pnlUsd: number;
  todayPnlUsd: number | null;
  pnlA: number;
  pnlB: number;
  trades: number;
  closedLots: number;
}

const columns: [keyof ClientRow, string][] = [
  ["server", "服务器"],
  ["login", "账号"],
  ["name", "姓名"],
  ["country", "国家"],
  ["group", "组别"],
  ["pnlUsd", "平仓盈亏(公司)"],
  ["todayPnlUsd", "区间盈亏(公司)"],
  ["pnlA", "A book 盈亏(公司)"],
  ["pnlB", "B book 盈亏(公司)"],
  ["trades", "笔数"],
  ["closedLots", "已平仓手数"],
];

function columnLabel(key: keyof ClientRow, label: string) {
  if (dataMode() === "live") {
    if (key === "pnlA") return t("A 已实现（当前规则试算）");
    if (key === "pnlB") return t("B 已实现（当前规则试算）");
  }
  return t(label);
}

export function exportClients(rows: ClientRow[], filename: string) {
  const quote = (v: string | number | null) =>
    '"' + String(v ?? "").replaceAll('"', '""') + '"';
  const lines = [
    ["#", ...columns.map(([key, label]) => columnLabel(key, label))]
      .map(quote)
      .join(","),
  ];
  rows.forEach((row, index) =>
    lines.push(
      [index + 1, ...columns.map(([key]) => row[key])].map(quote).join(","),
    ),
  );
  const url = URL.createObjectURL(
    new Blob(["\ufeff" + lines.join("\r\n")], {
      type: "text/csv;charset=utf-8",
    }),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = filename + ".csv";
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function clientBoard(
  side: "profit" | "loss",
  rows: ClientRow[],
  to: string,
  ready: boolean,
): ReportPanel {
  const title =
    side === "profit"
      ? "盈利榜 Top 200（公司赚 / 客户亏）"
      : "亏损榜 Top 200（公司亏 / 客户赢·风险户）";
  return {
    id: side,
    title: t(title),
    icon: <span aria-hidden="true">{side === "profit" ? "🟢" : "🔴"}</span>,
    width: 6,
    height: 14,
    headerAction: (
      <>
        <small>
          {ready ? rows.length : "—"} {t("户")}
        </small>
        <Button
          disabled={!ready}
          onClick={() =>
            exportClients(rows, `client-${side}-${rows.length}-${to}`)
          }
        >
          ⬇️ {t("导出本榜")}
        </Button>
      </>
    ),
    content: (
      <div className="client-board-scroll" tabIndex={0} aria-label={t(title)}>
        <table>
          <thead>
            <tr>
              <th>#</th>
              {columns.map(([key, label]) => (
                <th key={key}>{columnLabel(key, label)}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={row.server + "/" + row.login}>
                <td>{index + 1}</td>
                {columns.map(([key]) => (
                  <td
                    key={key}
                    className={
                      typeof row[key] === "number" ? "numeric" : undefined
                    }
                  >
                    {reportNumber(key, row[key]) ?? row[key] ?? "—"}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        {ready && !rows.length && <p>{t("暂无数据")}</p>}
      </div>
    ),
  };
}
