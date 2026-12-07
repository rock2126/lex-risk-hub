import { useResource } from "../../api/client";
import { Failure } from "../../components/Results";
import { t } from "../../i18n/locale";
import { eodDecimal, eodTone } from "./endOfDayCells";
import { Kpis, money } from "./Kpis";
export function EndOfDayMetrics({
  query,
  enabled,
}: {
  query: string;
  enabled: boolean;
}) {
  const result = useResource<{
    positions: number;
    accounts: number;
    lots: number | null;
    profit: number | null;
    currency: string | null;
  }>(enabled ? "/reports/hub-eodpos/totals?" + query : null);
  const data = result.data;
  const profit = data?.profit;
  const metrics = [
    {
      label: "持仓数",
      value: data?.positions.toLocaleString("en-US"),
      detail: "该日在仓",
    },
    {
      label: "账户数",
      value: data?.accounts.toLocaleString("en-US"),
      detail: "distinct login · 全部持仓",
    },
    {
      label: "总盈亏 (原币·美分未÷100)",
      value: profit == null ? undefined : eodDecimal.format(profit),
      detail: "全部持仓",
      tone: profit == null ? undefined : eodTone(profit),
    },
    {
      label: "总手数",
      value: data?.lots == null ? undefined : eodDecimal.format(data.lots),
      detail: "全部持仓",
    },
  ];
  return (
    <>
      <Failure error={result.error} retry={result.reload} />
      <div className="dealer-kpis eod-kpis">
        {metrics.map(({ label, value, detail, tone }) => (
          <div key={label} data-tone={tone}>
            <small>{t(label)}</small>
            <b className="eod-value" data-tone={tone}>
              {value ?? "—"}
            </b>
            <span>{t(detail)}</span>
          </div>
        ))}
      </div>
    </>
  );
}

interface CashFlow {
  kind: string;
  entries: number;
  amountUsd: number | null;
  unconverted: number;
}
export function BalanceMetrics({ query }: { query: string }) {
  const result = useResource<CashFlow[]>(
    "/reports/hub-balance/totals?" + query,
  );
  const rows = result.data ?? [];
  const amount = (...kinds: string[]) =>
    result.data
      ? money(
          rows
            .filter((r) => kinds.includes(r.kind))
            .reduce((a, r) => a + (r.amountUsd ?? 0), 0),
        )
      : "—";
  return (
    <>
      <Failure error={result.error} />
      <Kpis
        items={[
          ["外部入金", amount("deposit")],
          ["外部出金", amount("withdraw")],
          ["出金退款", amount("refund_wd")],
          ["净入金", amount("deposit", "withdraw", "refund_wd")],
          ["转入", amount("transfer_in")],
          ["转出", amount("transfer_out")],
          ["转账退款", amount("refund_tf")],
          [
            "内部净划转",
            amount("transfer_in", "transfer_out", "refund_tf", "transfer"),
          ],
          ["记录", result.data ? rows.reduce((a, r) => a + r.entries, 0) : "—"],
        ]}
      />
      {rows.some((r) => r.unconverted > 0) && (
        <span>
          {t("缺少汇率的流水")} · {rows.reduce((a, r) => a + r.unconverted, 0)}
        </span>
      )}
    </>
  );
}
