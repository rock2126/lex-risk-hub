import { useEffect, useRef } from "react";
import { init, use } from "echarts/core";
import { BarChart, LineChart } from "echarts/charts";
import {
  GridComponent,
  TooltipComponent,
  LegendComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";

use([
  BarChart,
  LineChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  CanvasRenderer,
]);
const compact = Intl.NumberFormat("en", { notation: "compact" });
const compactUsd = Intl.NumberFormat("en", {
  style: "currency",
  currency: "USD",
  notation: "compact",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
export interface Series {
  name: string;
  values: (number | null)[];
  color: string;
  line?: boolean;
  signed?: boolean;
}
export default function FinanceSeries({
  labels,
  series,
  title,
  onSelect,
  horizontal = false,
  descending = false,
  dollars = false,
}: {
  labels: string[];
  series: Series[];
  title: string;
  horizontal?: boolean;
  descending?: boolean;
  dollars?: boolean;
  onSelect?: (index: number) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!ref.current) return;
    const el = ref.current;
    const chart = init(el);
    function draw() {
      const style = getComputedStyle(el);
      const muted = style.getPropertyValue("--muted").trim(),
        line = style.getPropertyValue("--line").trim();
      const categoryAxis = {
        type: "category",
        data: labels,
        axisLabel: { color: muted, hideOverlap: true },
        axisLine: { lineStyle: { color: line }, onZero: !horizontal },
      };
      const valueAxis = {
        type: "value",
        axisLabel: {
          color: muted,
          hideOverlap: true,
          formatter: (v: number) =>
            (dollars ? compactUsd : compact).format(v),
        },
        splitLine: {
          lineStyle: { color: line, type: dollars ? "dashed" : "solid" },
        },
      };
      chart.setOption(
        {
          animation: false,
          grid: {
            left: 8,
            right: 12,
            bottom: 8,
            top: series.length > 1 ? 46 : 16,
            containLabel: true,
          },
          tooltip: {
            trigger: "axis",
            confine: true,
            renderMode: "richText",
            valueFormatter: dollars
              ? (v: number | null) =>
                  v == null || !Number.isFinite(v) ? "—" : v.toLocaleString("en-US", {
                    style: "currency",
                    currency: "USD",
                  })
              : undefined,
          },
          legend: {
            show: series.length > 1,
            type: "scroll",
            textStyle: { color: muted },
            pageTextStyle: { color: muted },
          },
          xAxis: horizontal ? valueAxis : categoryAxis,
          yAxis: horizontal
            ? {
                ...categoryAxis,
                inverse: descending,
                axisLabel: { color: muted, interval: 0 },
              }
            : valueAxis,
          series: series.map((s) => ({
            type: s.line ? "line" : "bar",
            name: s.name,
            smooth: !!s.line,
            symbolSize: 4,
            barMaxWidth: 34,
            itemStyle: {
              color: s.color,
              borderRadius: horizontal ? [0, 3, 3, 0] : [3, 3, 0, 0],
            },
            data: s.signed
              ? s.values.map((v) => ({
                  value: v,
                  itemStyle: {
                    color: v == null ? s.color : v < 0 ? "#f55773" : "#18c988",
                  },
                }))
              : s.values,
          })),
        },
        true,
      );
    }
    draw();
    chart.on("click", (e) => {
      if (e.componentType === "series") onSelect?.(e.dataIndex);
    });
    const resize = new ResizeObserver(() => {
      if (chart.getWidth() !== el.clientWidth || chart.getHeight() !== el.clientHeight)
        chart.resize();
    });
    resize.observe(el);
    const theme = new MutationObserver(draw);
    theme.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });
    return () => {
      resize.disconnect();
      theme.disconnect();
      chart.dispose();
    };
  }, [labels, series, onSelect, horizontal, descending, dollars]);
  return (
    <div ref={ref} className="finance-series" role="img" aria-label={title} />
  );
}
