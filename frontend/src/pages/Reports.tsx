import TradingPageTitle from "../components/TradingPageTitle";
import Routing from "./admin/Routing";
import { t } from "../i18n/locale";

import { positionFields } from "./analytics/reportNumbers";
import { eodColumns } from "./analytics/endOfDayCells";
import SectionView from "../components/ReportSection";
import { Empty, Spin, Tag } from "antd";
import { lazy, Suspense } from "react";
import { useResource } from "../api/client";
import type { Section } from "../api/types";
import { Failure } from "../components/Results";

const ClientLookup = lazy(() => import("./analytics/ClientLookup"));
const BoardsOverview = lazy(() => import("./analytics/BoardsOverview"));
const NopOverview = lazy(() => import("./analytics/NopOverview"));
const SymbolOverview = lazy(() =>
  import("./analytics/ExposureOverview").then((m) => ({
    default: m.SymbolOverview,
  })),
);
const CurrencyOverview = lazy(() =>
  import("./analytics/ExposureOverview").then((m) => ({
    default: m.CurrencyOverview,
  })),
);
const DailyOverview = lazy(() => import("./analytics/DailyOverview"));
const RiskSummary = lazy(() => import("./RiskSummary"));
const EndOfDay = lazy(() =>
  import("./analytics/LedgerReports").then((m) => ({ default: m.EndOfDay })),
);
const overviews: Record<string, () => React.ReactNode> = {
  "hub-risk": () => <RiskSummary />,
  "hub-daily": () => <DailyOverview />,
  "hub-nop": () => <NopOverview />,
  "hub-currency": () => <CurrencyOverview />,
  "hub-clients": () => <BoardsOverview recent={false} />,
  "hub-recent": () => <BoardsOverview recent />,
  "hub-symrisk": () => <SymbolOverview dataset="hub-symrisk" />,
  "hub-sympnl": () => <SymbolOverview dataset="hub-sympnl" />,
  "hub-country": () => <SymbolOverview dataset="hub-country" />,
};

const defaultSection: Record<string, string> = {
  "hub-account": "lookup",
  "hub-risk": "overview",
  "hub-daily": "overview",
  "hub-open": "positions",
  "hub-report": "positions",
  "hub-clients": "topProfit",
};
export default function Reports({
  dataset,
  search,
  editRouting,
}: {
  dataset: string;
  search: string;
  editRouting: boolean;
}) {
  const catalog = useResource<Section[]>("/reports");
  const list = (catalog.data || []).filter((s) => s.dataset === dataset);
  const section =
    dataset === "hub-abadmin"
      ? "routing"
      : Object.hasOwn(overviews, dataset)
        ? "overview"
        : defaultSection[dataset] || "rows";
  const params = new URLSearchParams(search);
  const initialFilters: Record<string, string> = {};
  if (
    dataset === "hub-account" &&
    /^\d{1,20}$/.test(params.get("login") ?? "")
  ) {
    initialFilters.login = params.get("login")!;
    if (params.get("server")) initialFilters.server = params.get("server")!;
  }
  const fields =
    dataset === "hub-eodpos"
      ? [...eodColumns.map(([key]) => key), "group", "snapshotDate", "platform"]
      : section === "positions"
        ? positionFields(dataset === "hub-report")
        : [];
  const active =
    list.find((s) => s.name === section) ??
    list[0] ??
    (catalog.loading ? { dataset, name: section, fields } : undefined);
  return (
    <>
      <div className="heading">
        <TradingPageTitle route={dataset} />
        <Tag>{t("Demo 快照")}</Tag>
      </div>
      <Failure error={catalog.error} retry={catalog.reload} />
      {active ? (
        <div className={dataset === "hub-eodpos" ? "eod-workspace" : "panel"}>
          {section === "lookup" ? (
            <Suspense fallback={<Spin />}>
              <ClientLookup search={search} />
            </Suspense>
          ) : section === "routing" ? (
            <Routing editable={editRouting} />
          ) : section === "overview" && overviews[dataset] ? (
            <Suspense fallback={<Spin />}>
              {dataset === "hub-currency" ? (
                <CurrencyOverview search={search} />
              ) : (
                overviews[dataset]()
              )}
            </Suspense>
          ) : dataset === "hub-eodpos" && active.name === "rows" ? (
            <Suspense fallback={<Spin />}>
              <EndOfDay section={active} />
            </Suspense>
          ) : (
            <SectionView
              key={active.name}
              section={active}
              initialFilters={initialFilters}
            />
          )}
        </div>
      ) : (
        <Empty description={t("当前数据库尚未导入此报表")} />
      )}
    </>
  );
}
