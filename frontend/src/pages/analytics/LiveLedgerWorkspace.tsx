import { useState } from "react";
import { Button, Input, Select, Spin, Tabs } from "antd";
import { useResource } from "../../api/client";
import TradingPageTitle from "../../components/TradingPageTitle";
import ReportLayout from "../../components/ReportLayout";
import { Failure } from "../../components/Results";
import { t } from "../../i18n/locale";
import BalanceGroups from "./BalanceGroups";
import { BookFilter, type ProfileAccess } from "./dealerFilters";
import { shiftDay } from "./liveDealer";
import { useLiveLedger, executionFields } from "./useLiveLedger";
import { riskSection, type LedgerSection } from "./liveRiskSection";
import {
  positionsSection,
  eodSection,
  currencySection,
  dailySection,
} from "./liveTradeSections";
import { ledgerPresentation, label } from "./liveLedgerPanels";

const sections: Record<string, string[]> = {
  "hub-risk": [
    "概览",
    "品种敞口",
    "分组品种敞口",
    "历史趋势",
    "分组历史",
    "流动性提供商",
    "风险异常",
    "处理状态",
    "服务器",
    "汇总",
    "按服务器与组汇总",
  ],
  "hub-currency": ["概览", "分组货币敞口", "明细"],
  "hub-daily": ["概览", "分组日度趋势", "明细", "查询快照与下钻", "按成交重算"],
  "hub-open": ["按账户", "按品种", "持仓明细", "按成交重算"],
  "hub-report": ["按品种", "持仓明细", "汇总", "按成交重算"],
  "hub-eodpos": [],
};
type Options = { from: string; to: string; symbols: string[] };
type Props = {
  route: string;
  search: string;
  alerts: boolean;
  editLp: boolean;
} & ProfileAccess;
export default function LiveLedgerWorkspace(props: Props) {
  const dates = useResource<Options>("/mt5/country-analysis/options");
  return dates.data ? (
    <Workspace {...props} options={dates.data} />
  ) : (
    <>
      <TradingPageTitle route={props.route} />
      <Failure error={dates.error} retry={dates.reload} />
      {dates.loading && <Spin />}
    </>
  );
}
function Workspace({
  route,
  search,
  options,
  alerts,
  editLp,
  ...access
}: Props & { options: Options }) {
  const risk = route === "hub-risk",
    daily = route === "hub-daily",
    open = route === "hub-open",
    closed = route === "hub-report",
    eod = route === "hub-eodpos";
  const tabs = sections[route],
    initial = new URLSearchParams(search);
  const [tab, setTab] = useState(open || closed ? "持仓明细" : (tabs[0] ?? ""));
  const [from, setFrom] = useState(
      [options.from, shiftDay(options.to, -6)].sort()[1],
    ),
    [to, setTo] = useState(eod ? shiftDay(options.to, -1) : options.to);
  const [groups, setGroups] = useState<string[]>([]),
    [symbol, setSymbol] = useState(initial.get("symbol") ?? ""),
    [login, setLogin] = useState(initial.get("login") ?? "");
  const [book, setBook] = useState(""),
    [server, setServer] = useState("");
  const [assets, setAssets] = useState<string[]>(initial.getAll("currency"));
  const [axis, setAxis] = useState("symbol"),
    [toolbar, setToolbar] = useState<HTMLDivElement | null>(null);
  const historical = risk || daily || closed || tab === "按成交重算";
  const data = useLiveLedger({
    route,
    from,
    to,
    login,
    symbol,
    groups,
    alerts,
    historical,
    book,
    assets,
    server,
  });
  const { scope, loading, error, refresh } = data;
  const view = ledgerPresentation(route, tab, setSymbol);
  const props = { tab, data, view };
  function selectedSection(): LedgerSection {
    if (tab === "按成交重算")
      return {
        content: (
          <>
            {" "}
            <Select
              value={axis}
              onChange={setAxis}
              options={["symbol", "login", "group", "period"].map((value) => ({
                value,
                label: label(value),
              }))}
            />
            {view.aggregate(data.trades, [axis], executionFields)}
          </>
        ),
      };
    switch (route) {
      case "hub-risk":
        return riskSection({ ...props, alerts, editLp });
      case "hub-currency":
        return currencySection(props);
      case "hub-daily":
        return dailySection(props);
      case "hub-eodpos":
        return eodSection(props);
      default:
        return positionsSection({ ...props, open });
    }
  }
  const { panels = [], content } = selectedSection();
  return (
    <div className="balance-report dealer-risk">
      <TradingPageTitle route={route} />
      {tabs.length > 0 && (
        <Tabs
          activeKey={tab}
          onChange={setTab}
          items={tabs.map((key) => ({ key, label: t(key) }))}
        />
      )}
      <section className="panel balance-filters">
        <div className="balance-filter-line">
          {historical && (
            <label>
              {t("开始日期")}
              <input
                type="date"
                value={from}
                max={to}
                onChange={(e) => setFrom(e.target.value)}
              />
            </label>
          )}
          {(historical || eod) && (
            <label>
              {t(eod ? "日切日期" : "结束日期")}
              <input
                type="date"
                value={to}
                min={eod ? options.from : from}
                max={eod ? shiftDay(options.to, -1) : options.to}
                onChange={(e) => setTo(e.target.value)}
              />
            </label>
          )}
          <label>
            {t("账户")}
            <Input
              value={login}
              allowClear
              onChange={(e) => setLogin(e.target.value.replace(/\D/g, ""))}
            />
          </label>
          <label>
            {t("品种")}
            <Select
              style={{ minWidth: 145 }}
              allowClear
              showSearch
              value={symbol || undefined}
              onChange={(v) => setSymbol(v ?? "")}
              options={options.symbols.map((value) => ({
                value,
                label: value,
              }))}
            />
          </label>
          {(risk || route === "hub-currency") && (
            <>
              <label>
                {t("服务器")}
                <Select
                  allowClear
                  value={server || undefined}
                  placeholder={t("全部服务器")}
                  onChange={(v) => setServer(v ?? "")}
                  options={(scope.data?.servers ?? []).map((value) => ({
                    value,
                    label: value,
                  }))}
                />
              </label>
              <BookFilter value={book} change={setBook} />
            </>
          )}
          {route === "hub-currency" && (
            <label>
              {t("币种")}
              <Select
                mode="multiple"
                allowClear
                placeholder={t("全部币种")}
                value={assets}
                onChange={setAssets}
                style={{ minWidth: 140 }}
                options={data.assetOptions.map((value) => ({
                  value,
                  label: value,
                }))}
              />
            </label>
          )}
          {!eod && (
            <BalanceGroups
              selected={groups}
              change={setGroups}
              groups={scope.data?.groups ?? []}
              retry={scope.reload}
              {...access}
            />
          )}
          <Button onClick={refresh}>{t("刷新")}</Button>
          <div ref={setToolbar} />
        </div>
        {daily && <p>{t("出入金按账户归集。品种筛选作用于成交。")}</p>}
        {risk && (
          <p>
            {t(
              "日期范围用于成交趋势。权益和敞口取当前快照，LP 资金和告警按服务器展示。",
            )}
          </p>
        )}
        {eod && (
          <p>
            {t("按当前持仓逆推日切后的成交，日终估值缺失时仅展示方向和手数。")}
          </p>
        )}
      </section>
      <Failure error={error} retry={refresh} />
      {loading ? (
        <Spin />
      ) : error ? null : panels.length ? (
        <ReportLayout
          name={"live-" + route}
          toolbarTarget={toolbar}
          panels={panels}
        />
      ) : (
        <section className="panel">{content}</section>
      )}
    </div>
  );
}
