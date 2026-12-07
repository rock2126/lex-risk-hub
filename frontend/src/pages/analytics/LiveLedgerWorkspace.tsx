import { useEffect, useRef, useState } from "react";
import { Button, Input, Select, Spin, Checkbox } from "antd";
import { useResource } from "../../api/client";
import TradingPageTitle from "../../components/TradingPageTitle";
import ReportLayout from "../../components/ReportLayout";
import { Failure } from "../../components/Results";
import { t } from "../../i18n/locale";
import BalanceGroups from "./BalanceGroups";
import { BookFilter, type ProfileAccess } from "./dealerFilters";
import { shiftDay } from "./liveDealer";
import { useLiveLedger } from "./useLiveLedger";
import { riskSection, type LedgerSection } from "./liveRiskSection";
import {
  positionsSection,
  eodSection,
  currencySection,
  dailySection,
} from "./liveTradeSections";
import { ledgerPresentation } from "./liveLedgerPanels";

type Options = {
  serverZone: string;
  serverDay: string;
  from: string;
  to: string;
  symbols: string[];
};
type Props = {
  route: string;
  search: string;
  alerts: boolean;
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
  ...access
}: Props & { options: Options }) {
  const risk = route === "hub-risk",
    daily = route === "hub-daily",
    open = route === "hub-open",
    closed = route === "hub-report",
    eod = route === "hub-eodpos";
  const initial = new URLSearchParams(search);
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
  const [toolbar, setToolbar] = useState<HTMLDivElement | null>(null);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [trendDays, setTrendDays] = useState(7);
  const historical = risk || daily || closed;
  const today = new Intl.DateTimeFormat("en-CA", {
    timeZone: options.serverZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
  const data = useLiveLedger({
    route,
    from: risk ? shiftDay(today, 1 - trendDays) : from,
    to: risk ? today : to,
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
  const refreshRef = useRef(refresh);
  refreshRef.current = refresh;
  useEffect(() => {
    if (!risk || !autoRefresh) return;
    const timer = window.setInterval(() => refreshRef.current(), 60_000);
    return () => window.clearInterval(timer);
  }, [risk, autoRefresh]);
  const view = ledgerPresentation(route, setSymbol);
  const props = { data, view };
  function selectedSection(): LedgerSection {
    switch (route) {
      case "hub-risk":
        return riskSection({ ...props, alerts, today });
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
  const panels = selectedSection();
  return (
    <div className="balance-report dealer-risk">
      <TradingPageTitle
        route={route}
        status={
          risk &&
          data.snapshot && (
            <div className="risk-servers">
              <strong>{t("服务器状态")}</strong>
              <span>
                {data.snapshot.name} · {t("快照时间")}{" "}
                {data.snapshot.sourceAsOf
                  ? new Date(data.snapshot.sourceAsOf).toLocaleString()
                  : "—"}
              </span>
            </div>
          )
        }
      />
      <section className="panel balance-filters">
        <div className="balance-filter-line">
          {historical && !risk && (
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
          {((historical && !risk) || eod) && (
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
          {!risk && !daily && (
            <label>
              {t("账户")}
              <Input
                value={login}
                allowClear
                onChange={(e) => setLogin(e.target.value.replace(/\D/g, ""))}
              />
            </label>
          )}
          {!risk && (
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
          )}
          {(risk || daily || open || route === "hub-currency") && (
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
          {risk && (
            <>
              <label>
                {t("盈亏趋势")}
                <select
                  value={trendDays}
                  onChange={(e) => setTrendDays(Number(e.target.value))}
                >
                  {[7, 14, 30].map((d) => (
                    <option key={d} value={d}>
                      {d}D
                    </option>
                  ))}
                </select>
              </label>
              <Checkbox
                checked={autoRefresh}
                onChange={(e) => setAutoRefresh(e.target.checked)}
              >
                {t("自动刷新（每 1 分钟）")}
              </Checkbox>
            </>
          )}
          <Button onClick={refresh}>
            {t(risk ? "立即刷新" : historical || open || eod ? "查询" : "刷新")}
          </Button>
          <div ref={setToolbar} />
        </div>
        {daily && <p>{t("出入金按账户归集。品种筛选作用于成交。")}</p>}
        {risk && (
          <p>
            {t(
              "权益和敞口取当前快照。今日成交按券商交易日统计，A/B 成交额按当前路由试算。缺少日终估值或 LP 实绩的指标显示 —。",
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
      ) : error ? null : (
        <ReportLayout
          cellHeight={risk ? 23 : 46}
          name={"live-" + route}
          toolbarTarget={toolbar}
          panels={panels}
        />
      )}
    </div>
  );
}
