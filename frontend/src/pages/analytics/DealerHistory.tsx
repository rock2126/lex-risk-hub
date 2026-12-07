import { useResource } from "../../api/client";
import { Failure } from "../../components/Results";
import type { ReportPanel } from "../../components/ReportLayout";
import FinanceSeries from "./FinanceSeries";
import { t } from "../../i18n/locale";

export function useDealerHistory(
  server: string,
  symbols: string[] | undefined,
  enabled = true,
) {
  const data = useResource<{
    books: { times: string[]; books: Record<string, [number, number][]> };
    servers: { server: string; ts: string; pnlUsd: number }[];
  }>(
    enabled
      ? "/reports/hub-symrisk/dealer-history?" + new URLSearchParams({ server })
      : null,
  );
  const books = data.data?.books;
  const times = books?.times ?? [];
  const lines = Object.entries(books?.books ?? {})
    .filter(
      ([s]) =>
        !symbols ||
        symbols.some((sym) => sym.replace(/\.(r|m|n|j|b)$/i, "") === s),
    )
    .map((entry) => entry[1]);
  const a = times.map((_, i) =>
      lines.reduce((sum, l) => sum + (l[i]?.[0] ?? 0), 0),
    ),
    b = times.map((_, i) =>
      lines.reduce((sum, l) => sum + (l[i]?.[1] ?? 0), 0),
    );
  const pts = (data.data?.servers ?? []).filter(
    (r) => !server || r.server === server,
  );
  const labels = (dates: string[]) =>
    dates.map((at) =>
      new Date(new Date(at).getTime() + 3 * 3600000)
        .toISOString()
        .slice(11, 16)
        .replace("T", " "),
    );
  const stimes = [...new Set(pts.map((p) => p.ts))].sort();
  return [
    {
      id: "abpnl",
      title: t("过去24小时盈亏 (A/B)"),
      width: 12,
      height: 8,
      content: (
        <>
          <Failure error={data.error} />
          <FinanceSeries
            title={t("过去24小时盈亏 (A/B)")}
            labels={labels(times)}
            series={[
              { name: "A Book", values: a, color: "#508bff", line: true },
              { name: "B Book", values: b, color: "#35d99b", line: true },
              {
                name: t("合计"),
                values: b.map((n, i) => n - a[i]),
                color: "#f5b344",
                line: true,
              },
            ]}
          />
        </>
      ),
    },
    {
      id: "srvpnl",
      title: t("服务器过去24小时盈亏"),
      width: 12,
      height: 8,
      content: (
        <FinanceSeries
          title={t("服务器过去24小时盈亏")}
          labels={labels(stimes)}
          series={[...new Set(pts.map((r) => r.server))].map((s, i) => {
            const vals = new Map(
              pts.filter((p) => p.server === s).map((p) => [p.ts, p.pnlUsd]),
            );
            return {
              name: s,
              values: stimes.map((at) => vals.get(at) ?? null),
              color: i ? "#35d99b" : "#508bff",
              line: true,
            };
          })}
        />
      ),
    },
  ] satisfies ReportPanel[];
}
