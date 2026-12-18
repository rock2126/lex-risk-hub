import { useEffect, useRef, useState } from "react";
import { Button, Input, Select } from "antd";
import { useResource } from "../../api/client";
import { usePolicy } from "../../api/policy";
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
function LedgerPage({
  route,
  search,
  alerts,
  ...access
}: Props) {
  const dates = useResource<Options>("/mt5/country-analysis/options");
  const options = dates.data;
  const policy = usePolicy();
  const risk = route === "hub-risk",
    daily = route === "hub-daily",
    open = route === "hub-open",
    eod = route === "hub-eodpos";
  const initial = new URLSearchParams(search);
  const [selectedFrom, setFrom] = useState<string>();
  const [selectedTo, setTo] = useState<string>();
  const from =
    selectedFrom ??
    (options ? [options.from, shiftDay(options.to, -6)].sort()[1] : "");
  const to =
    selectedTo ??
    (options ? (eod ? shiftDay(options.to, -1) : options.to) : "");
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
  const today = options?.serverDay ?? "";
  const data = useLiveLedger({
    route,
    from: risk && today ? shiftDay(today, 1 - Math.max(21, trendDays)) : from,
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
  const { scope } = data;
  const error = dates.error || data.error;
  function refresh() {
    dates.reload();
    data.refresh();
  }
  const refreshRef = useRef(refresh);
  refreshRef.current = () => {
    dates.refreshIfIdle();
    data.refreshIfIdle();
  };
  useEffect(() => {
    if (!risk || !autoRefresh) return;
    const timer = window.setInterval(() => refreshRef.current(), (policy?.refreshSec ?? 60) * 1000);
    return () => window.clearInterval(timer);
  }, [risk, autoRefresh, policy?.refreshSec]);
  const view = ledgerPresentation(
    route,
    setSymbol,
    eod ? !to || !data.ready.closing : !data.ready.positions,
  );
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
            data={{ ...data, refresh }}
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
          {data.unpriced && <p role="status">{t("部分记录缺少美元估值，相关合计显示为 —。")}</p>}
          <ReportLayout cellHeight={23} name="live-hub-risk" panels={panels} />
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
                min={eod ? options?.from : from}
                max={eod && options ? shiftDay(options.to, -1) : options?.to}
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
                options={(options?.symbols ?? []).map((value) => ({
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
        {daily && <p>{t("出入金按账户归集。品种筛选作用于成交。")} {t("盈亏按已实现平仓净额统计，不含浮动盈亏变化。")}</p>}
        {eod && (
          <p>
            {t(
              "持仓按日切时的剩余手数统计。手续费为该持仓截至日切已记账的成交佣金。缺少日终估值时，市价、库存费和盈亏显示为 —。",
            )}
          </p>
        )}
      </section>
      <Failure error={error} retry={refresh} />
      {data.unpriced && <p role="status">{t("部分记录缺少美元估值，相关合计显示为 —。")}</p>}
      <ReportLayout
        cellHeight={46}
        name={"live-" + route}
        toolbarTarget={toolbar}
        panels={panels}
      />
    </div>
  );
}
