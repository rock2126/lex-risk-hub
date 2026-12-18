import { Fragment, useEffect, useRef, useState } from "react";
import { Button, Switch } from "antd";
import { useResource } from "../../api/client";
import { buckets, completeTotal, type DealerFact } from "./liveDealer";
import { downloadTable } from "./dealerTable";
import { apiUrl, dataMode } from "../../api/mode";
import type { Page, Row } from "../../api/types";
import { Failure, ResultTable } from "../../components/Results";
import ReportLayout from "../../components/ReportLayout";
import FinanceSeries from "./FinanceSeries";
import BalanceGroups from "./BalanceGroups";
import { groupBook, BookFilter, type ProfileAccess } from "./dealerFilters";
import { reportNumber, signedValue } from "./reportNumbers";
import { t } from "../../i18n/locale";
import "./dealerRisk.css";
type Core = { history: Row[]; positions: Row[] };
type Choice = { id: number };
const root = "/reports/hub-nop";
const compact = new Intl.NumberFormat("en-US", {
  notation: "compact",
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const decimal = new Intl.NumberFormat("en-US", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
function useLpSection(section: string, live: boolean) {
  const choices = useResource<Choice[]>(
    live ? null : root + "/details?section=" + section,
  );
  const id = choices.data?.[0]?.id;
  const rows = useResource<Row[]>(id ? root + "/details/" + id : null);
  return { ...rows, error: choices.error ?? rows.error, choices };
}
function LpCards({ rows }: { rows: Row[] }) {
  return (
    <div className="nop-cards panel-handle">
      {rows.map((r) => {
        const pct = (v: unknown, n = 2) =>
          v == null ? "—" : Number(v).toFixed(n) + "%";
        const amount = (v: unknown, format: Intl.NumberFormat) =>
          v == null ? "—" : format.format(Number(v));
        const metrics = [
          ["保证金", amount(r.margin, compact)],
          ["保证金占用率", pct(r.marginUsedPct)],
          ["NOP", amount(r.nop, decimal)],
          ["上限", amount(r.nopLimit, decimal)],
          [
            "NOP 占用率",
            pct(
              r.nop != null && Number(r.nopLimit) > 0
                ? (Number(r.nop) * 100) / Number(r.nopLimit)
                : null,
            ),
          ],
          ["追保线", pct(r.marginCallPct, 1)],
          ["强平线", pct(r.autoLiqPct, 1)],
        ];
        return (
          <article className="balance-metric" key={String(r.lpKey)}>
            <header>
              <b>{String(r.displayName)}</b>
              <small>
                <i data-stale={!!r.stale} />
                {r.freshnessSec != null ? String(r.freshnessSec) + "s" : ""}
              </small>
            </header>
            <strong>{amount(r.equity, compact)}</strong>
            <div>
              {metrics.map(([k, v]) => (
                <span key={k}>
                  {t(k)} <b>{v}</b>
                </span>
              ))}
            </div>
          </article>
        );
      })}
    </div>
  );
}
export default function NopOverview({
  readProfiles = false,
  writeProfiles = false,
}: Partial<ProfileAccess>) {
  const live = dataMode() === "live";
  const native = useResource<DealerFact[]>(
    live ? "/mt5/dealer/positions" : null,
  );
  const accounts = useResource<Row[]>(live ? "/liquidity" : null);
  const main = useResource<Page<Row>>(live ? null : root + "/rows?size=200");
  const cores = useResource<Record<string, Core>>(
    live ? null : root + "/core-views",
  );
  const lps = useLpSection("lp-accounts", live),
    mapping = useLpSection("lp-map-status", live);
  const [groups, setGroups] = useState<string[]>([]),
    [book, setBook] = useState(""),
    [auto, setAuto] = useState(true),
    [core, setCore] = useState("");
  const [toolbar, setToolbar] = useState<HTMLDivElement | null>(null);
  const groupOptions = useResource<{ groups: string[] }>(
    "/reports/hub-balance/options",
  );
  const sources = [native, accounts, main, cores, lps, lps.choices, mapping, mapping.choices, groupOptions];
  const current = useRef(sources);
  current.current = sources;
  const refresh = () => sources.forEach((s) => s.reload());
  useEffect(() => {
    if (!auto) return;
    const id = window.setInterval(() => current.current.forEach((s) => s.refreshIfIdle()), 60000);
    return () => clearInterval(id);
  }, [auto]);
  const byCore = buckets(native.data ?? [], "coreSymbol");
  const nativeRows: Row[] = Array.from(byCore, ([coreSymbol, items]) => {
    const expectedAUnits = items.some((p) => p.netUnits == null || p.fractionA == null)
      ? null
      : items.reduce((v, p) => v + Number(p.netUnits) * Number(p.fractionA), 0);
    const serverNetUnits = completeTotal(items, "netUnits");
    return {
      coreSymbol,
      expectedAUnits,
      serverNetUnits,
      byServer: [
        {
          platform: "mt5",
          server: items[0].server,
          expectedAUnits,
          clientNetUnits: serverNetUnits,
        },
      ],
    };
  });
  const lpRows = live
    ? (accounts.data ?? []).map((r): Row => ({
        lpKey: r.id,
        displayName: r.label,
        equity: r.snapshotEquity ?? r.manualCurrent,
        marginUsedPct: r.marginUtilPct,
      }))
    : (lps.data ?? []);
  const names = lpRows.map((r) => String(r.displayName));
  const rows = (live ? nativeRows : (main.data?.rows ?? []))
    .map(
      (r) =>
        ({
          ...r,
          ...Object.fromEntries(
            ((r.byLp as Row[]) ?? []).map((lp) => [
              String(lp.displayName),
              lp.units,
            ]),
          ),
        }) as Row,
    )
    .sort(
      (a, b) => Math.abs(Number(b.diffUnits)) - Math.abs(Number(a.diffUnits)),
    );
  const selected = cores.data?.[core]?.history ?? [];
  const notices = (mapping.data ?? []).reduce<Record<string, number>>(
    (n, r) => {
      const k = String(r.status);
      n[k] = (n[k] ?? 0) + 1;
      return n;
    },
    {},
  );
  function detail(row: Row) {
    const positions = live
      ? (byCore.get(String(row.coreSymbol)) ?? []).map((r): Row => ({
          ...r,
          longLots: r.side === "buy" ? r.lots : 0,
          shortLots: r.side === "sell" ? r.lots : 0,
          netLots: (r.side === "buy" ? 1 : -1) * Number(r.lots),
        }))
      : (cores.data?.[String(row.coreSymbol)]?.positions ?? []);
    const subset = positions.filter(
      (r) =>
        (!groups.length || groups.includes(String(r.group))) &&
        (!book || (live ? r.book : groupBook(String(r.group))) === book),
    );
    return (
      <div className="report-row-details">
        <h3>{t("A-Book应对冲 按平台 / 服务器拆分")}</h3>
        <ResultTable
          rows={(row.byServer as Row[]) ?? []}
          fields={["platform", "server", "expectedAUnits", "clientNetUnits"]}
          captions={{
            expectedAUnits: t("A-Book应对冲"),
            clientNetUnits: t("客户净单位（全部 Book）"),
          }}
          formatCell={(k, v) =>
            k === "platform" ? String(v).toUpperCase() : reportNumber(k, v)
          }
          loading={false}
        />
        <p>
          {t(
            "各服务器应对冲量相加等于主行合计。LP 净持仓、Diff 和容差按整个 broker 计算。",
          )}
        </p>
        <h3 aria-label={t("账户明细") + " · " + row.coreSymbol}>
          {t("A-book 对冲持仓（按账号）")}
        </h3>
        <ResultTable
          rows={subset}
          fields={[
            "server",
            "login",
            "name",
            "group",
            "currency",
            "longLots",
            "shortLots",
            "netLots",
            "floatingUsd",
            "fractionA",
          ]}
          captions={{ fractionA: t("A 比例%") }}
          formatCell={(k, v) =>
            k === "fractionA"
              ? (Number(v) * 100).toFixed(2) + "%"
              : reportNumber(k, v)
          }
          loading={cores.loading}
        />
      </div>
    );
  }
  return (
    <div className="balance-report dealer-risk nop-report">
      <div className="balance-heading">
        <h1>{t("NOP 监控")}</h1>
        <span>{t("A-book 应对冲量 对比 LP 端净持仓（按 core 品种）")}</span>
      </div>
      <div className="panel balance-filters">
        <p>
          {t(
            "A-book 应对冲量（有符号原始单位，按 core 品种汇总）对比在 LP 端的净持仓。Diff = A-Book应对冲 − ΣLP（0 = 完全对冲）。超容差的行高亮，⚠ 标记尚未映射到 core 品种的 LP 品种。",
          )}
        </p>
        <p>
          {t(
            "主表、LP 卡和映射提示按整个 broker 汇总。组别和 A/B Book 筛选仅应用于展开行里的「A-book 对冲持仓」明细。",
          )}
        </p>
        {live && (
          <p>
            {t("应对冲量按当前路由计算。LP 净持仓缺少源记录时，差额留空。")}
          </p>
        )}
        <div className="balance-filter-line">
          <BalanceGroups
            label="对冲持仓明细筛选"
            groups={groupOptions.data?.groups ?? []}
            selected={groups}
            change={setGroups}
            retry={groupOptions.reload}
            readProfiles={readProfiles}
            writeProfiles={writeProfiles}
          />
          <BookFilter value={book} change={setBook} />
          <label className="report-layout-switch">
            <Switch
              checked={auto}
              size="small"
              onChange={setAuto}
              aria-label={t("自动刷新")}
            />
            {t("自动刷新（每 1 分钟）")}
          </label>
          <Button onClick={refresh}>{t("立即刷新")}</Button>
          <Button
            href={live ? undefined : apiUrl(root + "/overview.csv")}
            onClick={
              live
                ? () =>
                    downloadTable(
                      "mt5-nop",
                      [
                        ["coreSymbol", "Core 品种"],
                        ["expectedAUnits", "按当前规则应对冲"],
                        ["serverNetUnits", "全服净单位"],
                        ["diffUnits", "LP 差额"],
                      ],
                      rows,
                    )
                : undefined
            }
          >
            ⬇ {t("导出 CSV")}
          </Button>
          <div ref={setToolbar} />
        </div>
      </div>
      <Failure
        error={
          native.error ??
          accounts.error ??
          main.error ??
          cores.error ??
          lps.error ??
          mapping.error ??
          groupOptions.error
        }
        retry={refresh}
      />
      {Object.keys(notices).length > 0 && (
        <div className="nop-notices">
          {Object.entries(notices)
            .sort(([a], [b]) => b.localeCompare(a))
            .map(([k, count], i) => (
              <Fragment key={k}>
                {i > 0 && " · "}
                {count}{" "}
                {t(
                  k === "unmapped_dormant"
                    ? "个休眠未映射 LP 品种（30 天无活动）—— 仅提示。"
                    : k === "mapped_other_lpkey"
                      ? "个品种映射在另一 lp_key 下（lp_key 分裂）—— 仅提示。"
                      : k,
                )}
              </Fragment>
            ))}
        </div>
      )}
      <ReportLayout
        name={live ? "live-nop" : "demo-nop"}
        toolbarTarget={toolbar}
        panels={[
          {
            id: "kpi",
            title: "",
            width: 12,
            height: 3,
            fitSummary: true,
            content: lpRows.length ? (
              <LpCards rows={lpRows} />
            ) : (
              <p>{t("暂无已配置的 LP 账户")}</p>
            ),
          },
          {
            id: "table",
            title: t("按 core 品种的 NOP"),
            headerAction: (
              <small>
                {rows.length} {t("个 core 品种")}
              </small>
            ),
            width: 8,
            height: 12,
            content: (
              <ResultTable
                rows={rows}
                fields={[
                  "coreSymbol",
                  "expectedAUnits",
                  ...names,
                  "diffUnits",
                  "sweepUnits",
                  "serverNetUnits",
                ]}
                captions={{
                  coreSymbol: t("Core 品种"),
                  expectedAUnits: t("A-Book应对冲"),
                  diffUnits: t("Diff = A-Book应对冲 − ΣLP"),
                  sweepUnits: "Sweep",
                  serverNetUnits: t("全服净（所有服务器）"),
                }}
                loading={live ? native.loading : main.loading}
                rowClassName={(r) => (r.highlighted ? "nop-exceeds" : "")}
                expansion={{
                  field: "coreSymbol",
                  render: detail,
                  onOpen: (r) => setCore(String(r.coreSymbol)),
                }}
                formatCell={(k, v, r) => {
                  if (k === "diffUnits" && r.sweepUnits)
                    return (
                      <>
                        {reportNumber(k, v)} <small>↺sweep</small>
                      </>
                    );
                  if (k === "coreSymbol")
                    return (r.standalone ? "⚠ " : "") + String(v);
                  if (names.includes(k) || k === "sweepUnits")
                    return typeof v === "number" && v !== 0
                      ? signedValue(v)
                      : "—";
                  return reportNumber(k, v);
                }}
              />
            ),
          },
          {
            id: "spark",
            title: t("Diff 历史"),
            headerAction: <small>{core || t("点击某个 core 行")}</small>,
            width: 4,
            height: 12,
            content: selected.length ? (
              <FinanceSeries
                title={t("Diff 历史")}
                labels={selected.map((r) =>
                  String(r.ts).slice(5, 16).replace("T", " "),
                )}
                series={[
                  {
                    name: "Diff",
                    values: selected.map((r) => Number(r.diffUnits)),
                    color: "#f3ad49",
                    line: true,
                  },
                ]}
              />
            ) : (
              <p>
                {t(
                  live
                    ? "MT5 快照缺少逐品种 LP 持仓历史，无法计算 Diff。"
                    : "点击某个 core 行",
                )}
              </p>
            ),
          },
        ]}
      />
    </div>
  );
}
