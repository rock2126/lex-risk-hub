import { Select } from "antd";
import { useState } from "react";
import type { Row } from "../../api/types";
import { t } from "../../i18n/locale";
import FinanceSeries from "./FinanceSeries";
export default function SymbolExposureChart({ rows }: { rows: Row[] }) {
  const [limit, setLimit] = useState(15);
  const ranked = [...rows]
    .sort(
      (a, b) =>
        Math.abs(Number(b.netNotional)) - Math.abs(Number(a.netNotional)),
    )
    .slice(0, limit)
    .reverse();
  return (
    <div className="symbol-exposure-chart">
      <div>
        <small>{t("多头 / 空头手数 · 按 ≈名义价值 排序")}</small>
        <Select
          size="small"
          aria-label={t("品种数量")}
          value={limit}
          onChange={setLimit}
          options={[10, 15, 20, 30].map((value) => ({
            value,
            label: t("前") + value,
          }))}
        />
      </div>
      <FinanceSeries
        title={t("按品种净敞口（多服务器叠加）")}
        horizontal
        labels={ranked.map((r) => String(r.symbol))}
        series={[
          {
            name: t("多头手数"),
            color: "#32c790",
            values: ranked.map((r) =>
              r.longVolume == null ? null : Number(r.longVolume),
            ),
          },
          {
            name: t("空头手数"),
            color: "#ff798d",
            values: ranked.map((r) =>
              r.shortVolume == null ? null : -Math.abs(Number(r.shortVolume)),
            ),
          },
        ]}
      />
    </div>
  );
}
