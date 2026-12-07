import { useEffect, useRef, useState } from "react";
import { Button, Input, Select, Spin } from "antd";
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
import "./balanceReport.css";
import "./dealerRisk.css";
import { LiveRiskToolbar } from "./LiveRiskToolbar";
import { LiveClosedReport } from "./LiveClosedReport";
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
  if (props.route === "hub-report") return <LiveClosedReport {...props} />;
  return <LedgerPage {...props} />;
}
function LedgerPage(props: Props) {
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
function readCurrencyScope(raw: string | null): string[] {
  if (raw) {
    try {
      const scope = JSON.parse(raw);
      if (
        Array.isArray(scope) &&
        scope.length === 3 &&
        scope.every((v) => typeof v === "string")
      )
        return scope;
    } catch {
      // A malformed shared link opens the default scope.
    }
  }
  return ["", "", ""];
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
    eod = route === "hub-eodpos";
  const initial = new URLSearchParams(search);
  const [from, setFrom] = useState(
      [options.from, shiftDay(options.to, -6)].sort()[1],
    ),
    [to, setTo] = useState(eod ? shiftDay(options.to, -1) : options.to);
  const initialScope = readCurrencyScope(
    route === "hub-currency" ? initial.get("scope") : null,
  );
  const [groups, setGroups] = useState<string[]>(
      initialScope[1] ? [initialScope[1]] : [],
    ),
    [symbol, setSymbol] = useState(initial.get("symbol") ?? ""),
    [login, setLogin] = useState(initial.get("login") ?? "");
  const [book, setBook] = useState(initialScope[2]),
    [server, setServer] = useState(initialScope[0]);
  const [assets, setAssets] = useState<string[]>(initial.getAll("currency"));
  const [toolbar, setToolbar] = useState<HTMLDivElement | null>(null);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [trendDays, setTrendDays] = useState(7);
  const historical = risk || daily;
  const today = new Intl.DateTimeFormat("en-CA", {
    timeZone: options.serverZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
  const data = useLiveLedger({
    route,
    from: risk ? shiftDay(today, 1 - Math.max(21, trendDays)) : from,
    to: risk ? today : to,
    login,
    symbol,
    groups,
    alerts,
    historical,
    book,
    assets,
    server,
    today,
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
        return riskSection({
          ...props,
          alerts,
          today,
          trendDays,
          currencyScope:
            server || groups.length || book
              ? JSON.stringify([server, groups[0] ?? "", book])
              : "",
          setTrendDays,
        });
      case "hub-currency":
        return currencySection({ ...props, onCurrency: (v) => setAssets([v]) });
      case "hub-daily":
        return dailySection(props);
      case "hub-eodpos":
        return eodSection(props);
      default:
        return positionsSection(props);
    }
  }
  const panels = selectedSection();
  if (risk)
    return (
      <>
        <div className="heading">
          <TradingPageTitle route={route} />
        </div>
        <div className="panel">
          <LiveRiskToolbar
            data={data}
            server={server}
            groups={groups}
            book={book}
            auto={autoRefresh}
            onServer={setServer}
            onGroups={setGroups}
            onBook={setBook}
            onAuto={setAutoRefresh}
          />
          <Failure error={error} />
          {loading ? (
            <Spin />
          ) : (
            !error && (
              <ReportLayout
                cellHeight={23}
                name="live-hub-risk"
                panels={panels}
              />
            )
          )}
        </div>
      </>
    );
  return (
    <div className="balance-report dealer-risk">
      <TradingPageTitle route={route} />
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
          {!daily && (
            <label>
              {t("账户")}
              <Input
                value={login}
                allowClear
                onChange={(e) => setLogin(e.target.value.replace(/\D/g, ""))}
              />
            </label>
          )}
          {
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
          }
          {(daily || open || route === "hub-currency") && (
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
          <Button onClick={refresh}>
            {t(historical || open || eod ? "查询" : "刷新")}
          </Button>
          <div ref={setToolbar} />
        </div>
        {daily && <p>{t("出入金按账户归集。品种筛选作用于成交。")}</p>}
        {eod && (
          <p>
            {t("持仓按日切时的剩余手数统计。手续费为该持仓截至日切已记账的成交佣金。缺少日终估值时，市价、库存费和盈亏显示为 —。")}
          </p>
        )}
      </section>
      <Failure error={error} retry={refresh} />
      {loading ? (
        <Spin />
      ) : error ? null : (
        <ReportLayout
          cellHeight={46}
          name={"live-" + route}
          toolbarTarget={toolbar}
          panels={panels}
        />
      )}
    </div>
  );
}
