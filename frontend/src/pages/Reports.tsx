import TradingPageTitle from "../components/TradingPageTitle";
import Routing from "./admin/Routing";
import { t } from "../i18n/locale";

import { positionFields } from "./analytics/reportNumbers";
import { eodColumns } from "./analytics/endOfDayCells";
import SectionView from "../components/ReportSection";
import { Button, Empty, Modal, Space, Tag } from "antd";
import { useState } from "react";
import TradeAnalysis from "./TradeAnalysis";
import { useResource } from "../api/client";
import type { Section } from "../api/types";
import { Failure } from "../components/Results";

import ClientLookup from "./analytics/ClientLookup";
import BoardsOverview from "./analytics/BoardsOverview";
import NopOverview from "./analytics/NopOverview";
import { CurrencyOverview, SymbolOverview } from "./analytics/ExposureOverview";
import DailyOverview from "./analytics/DailyOverview";
import RiskSummary from "./RiskSummary";
import { EndOfDay } from "./analytics/LedgerReports";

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
  const [showAnalysis, setShowAnalysis] = useState(false);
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
        <Space wrap>
          <Tag>{t("Demo 快照")}</Tag>
          {section === "positions" && (
            <Button onClick={() => setShowAnalysis(true)}>{t("交易统计")}</Button>
          )}
        </Space>
      </div>
      {showAnalysis && (
        <Modal
          open
          width={1120}
          title={t("交易统计")}
          footer={null}
          onCancel={() => setShowAnalysis(false)}
        >
          <TradeAnalysis open={dataset === "hub-open"} />
        </Modal>
      )}
      <Failure error={catalog.error} retry={catalog.reload} />
      {active ? (
        <div className={dataset === "hub-eodpos" ? "eod-workspace" : "panel"}>
          {section === "lookup" ? (
            <ClientLookup search={search} />
          ) : section === "routing" ? (
            <Routing editable={editRouting} />
          ) : section === "overview" && overviews[dataset] ? (
            dataset === "hub-currency" ? (
              <CurrencyOverview search={search} />
            ) : (
              overviews[dataset]()
            )
          ) : dataset === "hub-eodpos" && active.name === "rows" ? (
            <EndOfDay section={active} />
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
