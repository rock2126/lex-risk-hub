import { useState } from "react";
import type { Row } from "../../api/types";
import { t } from "../../i18n/locale";
import { reportNumber } from "./reportNumbers";
export type Columns = [string, string][];
export function downloadTable(name: string, columns: Columns, rows: Row[]) {
  const quote = (v: unknown) =>
    '"' + String(v ?? "").replaceAll('"', '""') + '"';
  const data = [
    columns.map(([, l]) => quote(t(l))).join(","),
    ...rows.map((r) => columns.map(([k]) => quote(r[k])).join(",")),
  ];
  const url = URL.createObjectURL(
    new Blob(["\ufeff" + data.join("\r\n")], {
      type: "text/csv;charset=utf-8",
    }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = name + ".csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export type DealerSort = { key: string; ascending: boolean };
export function orderRows(rows: Row[], sort: DealerSort | undefined) {
  if (!sort) return rows;
  const { key, ascending } = sort;
  return [...rows].sort((a, b) => {
    const left = a[key],
      right = b[key];
    const cmp =
      typeof left === "string" || typeof right === "string"
        ? String(left ?? "").localeCompare(String(right ?? ""))
        : Number(left ?? 0) - Number(right ?? 0);
    return ascending ? cmp : -cmp;
  });
}
export function DealerTable({
  rows,
  columns,
  initial,
  ascending = false,
  order,
  onOrder,
}: {
  rows: Row[];
  columns: Columns;
  initial?: string;
  ascending?: boolean;
  order?: DealerSort;
  onOrder?: (v: DealerSort) => void;
}) {
  const [local, setLocal] = useState<DealerSort | undefined>(
    initial ? { key: initial, ascending } : undefined,
  );
  const sorting = order ?? local;
  const textFields = new Set([
    "symbol",
    "category",
    "server",
    "country",
    "name",
    "group",
    "login",
    "date",
    "alertKey",
    "note",
  ]);
  const ordered = orderRows(rows, sorting);
  return (
    <div className="symbol-table">
      <table>
        <thead>
          <tr>
            {columns.map(([k, l]) => (
              <th key={k} data-numeric={!textFields.has(k)}>
                <button
                  onClick={() => {
                    const next = {
                      key: k,
                      ascending:
                        sorting?.key === k ? !sorting.ascending : false,
                    };
                    if (onOrder) onOrder(next);
                    else setLocal(next);
                  }}
                >
                  {t(l)}{" "}
                  {sorting?.key === k ? (sorting.ascending ? "▲" : "▼") : ""}
                </button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {ordered.map((r, i) => (
            <tr key={i}>
              {columns.map(([k]) => (
                <td key={k} data-numeric={!textFields.has(k)}>
                  {reportNumber(k, r[k]) ?? (r[k] == null ? "—" : String(r[k]))}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {!rows.length && <p>{t("没有匹配的记录")}</p>}
    </div>
  );
}
