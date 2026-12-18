import { dataMode } from "../../api/mode";
import { clientSummaries, unpricedTrades, type DealerFact } from "./liveDealer";
import { groupBook } from "./dealerFilters";
import { Button, Select } from "antd";
import { useEffect, useState } from "react";
import { useResource } from "../../api/client";
import { Failure } from "../../components/Results";
import ReportLayout from "../../components/ReportLayout";
import { t } from "../../i18n/locale";
import BalanceGroups from "./BalanceGroups";
import { clientBoard, exportClients, type ClientRow } from "./ClientBoards";
import "./clientOverview.css";

interface Scope {
  from: string;
  to: string;
  symbols: string[];
}
interface Access {
  readProfiles: boolean;
  writeProfiles: boolean;
}
const base = "/reports/hub-clients/periods";
const presets = ["当日", "近三日", "本周", "本月"];
const money = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  notation: "compact",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const options = (items: string[]) =>
  items.map((value) => ({ value, label: value }));
function startOf(period: string, day: string) {
  if (!day) return "";
  const date = new Date(day + "T00:00:00Z");
  if (period === "近三日") date.setUTCDate(date.getUTCDate() - 2);
  if (period === "本周")
    date.setUTCDate(date.getUTCDate() - ((date.getUTCDay() + 6) % 7));
  if (period === "本月") date.setUTCDate(1);
  return date.toISOString().slice(0, 10);
}
function ClientPeriodView({ scopes, ...access }: { scopes: Scope } & Access) {
  const live = dataMode() === "live";
  const latest = scopes.to;
  const [selectedFrom, setFrom] = useState<string>();
  const from = selectedFrom ?? latest;
  const [selectedTo, setTo] = useState<string>();
  const to = selectedTo ?? latest;
  const [symbols, setSymbols] = useState<string[]>([]);
  const [server, setServer] = useState("");
  const [groups, setGroups] = useState<string[]>([]);
  const [countries, setCountries] = useState<string[]>([]);
  const [book, setBook] = useState("");
  const [toolbarTarget, setToolbarTarget] = useState<HTMLDivElement | null>(
    null,
  );
  const available = !!from && from >= scopes.from && from <= to && to <= latest;
  const data = useResource<(ClientRow & DealerFact)[]>(
    available
      ? (live ? "/mt5/dealer/fills?" : base + "/rows?") +
          new URLSearchParams({ from, to, symbols: symbols.join(",") })
      : null,
  );
  const reload = data.reload;
  useEffect(() => {
    const timer = window.setInterval(reload, 60000);
    return () => window.clearInterval(timer);
  }, [reload]);
  const values = data.data ?? [];
  const choices = (field: "server" | "group" | "country") =>
    [
      ...new Set(
        values
          .filter((r) => field === "server" || !server || r.server === server)
          .map((r) => r[field]),
      ),
    ].sort();
  const selected = values.filter(
    (r) =>
      (!server || r.server === server) &&
      (!groups.length || groups.includes(r.group)) &&
      (!countries.length || countries.includes(r.country)) &&
      (!book || (live ? r.book : groupBook(r.group)) === book) &&
      (!live || !symbols.length || symbols.includes(r.symbol)),
  );
  const filtered = live ? clientSummaries(selected) : selected;
  const excluded = live ? unpricedTrades(selected) : 0;
  const rankingPnl = (row: ClientRow) =>
    live ? row.pnlUsd : (row.todayPnlUsd ?? 0);
  const descending = [...filtered].sort(
    (a, b) => rankingPnl(b) - rankingPnl(a),
  );
  const profit = descending.filter((r) => rankingPnl(r) > 0).slice(0, 200);
  const loss = filtered
    .filter((r) => rankingPnl(r) < 0)
    .sort((a, b) => rankingPnl(a) - rankingPnl(b))
    .slice(0, 200);
  const net =
    Math.round(filtered.reduce((sum, r) => sum + rankingPnl(r), 0) * 100) / 100;
  const period =
    (latest &&
      to === latest &&
      presets.find((p) => startOf(p, latest) === from)) ||
    "区间";
  const ready = available && !!data.data && !data.loading;
  const metrics = [
    [
      t("账户数"),
      filtered.length,
      t(period) + " · " + t(live ? "有已折算平仓记录" : "有平仓或持仓"),
      "neutral",
    ],
    [
      t(period) + t("净盈亏 (公司口径)"),
      money.format(net),
      t(live ? "公司已实现平仓净盈亏" : "平仓+浮动变化 · 正=公司赚"),
      net > 0 ? "positive" : net < 0 ? "negative" : "neutral",
    ],
    [
      t("盈利账户数"),
      filtered.filter((r) => rankingPnl(r) > 0).length,
      t(live ? "平仓盈亏(公司) > 0" : "区间盈亏(公司) > 0"),
      "positive",
    ],
    [
      t("亏损账户数"),
      filtered.filter((r) => rankingPnl(r) < 0).length,
      t(live ? "平仓盈亏(公司) < 0" : "区间盈亏(公司) < 0"),
      "negative",
    ],
  ];
  return (
    <div className="balance-report client-overview">
      <div className="balance-heading">
        <h1>{t("客户总览")}</h1>
        <span>
          {t(
            live
              ? "客户盈亏排行榜 · 公司已实现平仓净额，A/B 按当前规则试算"
              : "客户盈亏排行榜 · 盈利 / 亏损 Top 200 · 分时段（公司口径）",
          )}
        </span>
      </div>
      <div className="panel balance-filters">
        <div className="balance-filter-line">
          <div className="client-period-field">
            <span>{t("时段")}</span>
            <div className="client-presets">
              {presets.map((p) => (
                <Button
                  key={p}
                  autoInsertSpace={false}
                  type={period === p ? "primary" : "default"}
                  aria-pressed={period === p}
                  onClick={() => {
                    setFrom(startOf(p, latest));
                    setTo(latest);
                  }}
                >
                  {t(p)}
                </Button>
              ))}
            </div>
          </div>
          <label>
            {t("开始时间")}
            <input
              type="date"
              value={from}
              min={scopes.from}
              max={to}
              onChange={(e) => setFrom(e.target.value)}
            />
          </label>
          <label>
            {t("结束时间")}
            <input
              type="date"
              value={to}
              min={from}
              max={latest}
              onChange={(e) => setTo(e.target.value)}
            />
          </label>
          <label>
            {t("服务器")}
            <select
              value={server}
              onChange={(e) => {
                setServer(e.target.value);
                setGroups([]);
                setCountries([]);
              }}
            >
              <option value="">{t("全部服务器")}</option>
              {choices("server").map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </label>
          <label>
            {t("产品筛选")}
            <Select
              mode="multiple"
              aria-label={t("产品筛选")}
              showSearch
              allowClear
              placeholder={t("全部产品")}
              value={symbols}
              onChange={setSymbols}
              popupMatchSelectWidth={false}
              options={options(scopes.symbols)}
            />
          </label>
          <BalanceGroups
            groups={choices("group")}
            retry={reload}
            selected={groups}
            change={setGroups}
            {...access}
          />
          <label>
            {t("国家筛选")}
            <Select
              mode="multiple"
              aria-label={t("国家筛选")}
              allowClear
              showSearch
              popupMatchSelectWidth={false}
              placeholder={t("全部国家")}
              options={options(choices("country"))}
              value={countries}
              onChange={setCountries}
            />
          </label>
          <label>
            A/B Book
            <select value={book} onChange={(e) => setBook(e.target.value)}>
              <option value="">{t("全部")}</option>
              <option value="a">A Book - 100%</option>
              <option value="b">B Book - 0%</option>
              <option value="hybrid">Hybrid</option>
            </select>
          </label>
          <Button onClick={reload} loading={data.loading}>
            {t("刷新")}
          </Button>
          <Button
            disabled={!ready}
            onClick={() =>
              exportClients(
                descending,
                `client-full-list-${filtered.length}-${to}`,
              )
            }
          >
            ⬇️ {t("导出整份清单")}
          </Button>
          <div ref={setToolbarTarget} />
        </div>
        <p>
          {t(
            live
              ? "按可折算美元的已实现平仓净盈亏排名。A/B 拆分采用当前路由比例。日期采用券商时间。"
              : "账户按所选日期区间内的区间盈亏排名。公司口径为平仓盈亏加浮动变化，正值表示公司赚、客户亏。仅有持仓的账户也计入。日期使用服务器时间，页面每分钟自动刷新。",
          )}
        </p>
      </div>
      <Failure error={data.error} retry={reload} />
      {excluded > 0 && <p role="status">{t("缺少美元换算的平仓笔数")} {excluded}</p>}
      {!available && <p role="status">{t("所选日期或产品暂无完整快照")}</p>}
      <ReportLayout
        name="demo-client-overview"
        toolbarTarget={toolbarTarget}
        panels={[
          {
            id: "kpi",
            title: "",
            width: 12,
            height: 2,
            fitSummary: true,
            content: (
              <div className="client-metrics panel-handle">
                {metrics.map(([title, value, note, tone]) => (
                  <div key={title} className="balance-metric" data-tone={tone}>
                    <h2>{title}</h2>
                    <div>
                      <strong>{ready ? value : "—"}</strong>
                      <small>{note}</small>
                    </div>
                  </div>
                ))}
              </div>
            ),
          },
          clientBoard("profit", profit, to, ready),
          clientBoard("loss", loss, to, ready),
        ]}
      />
    </div>
  );
}
export default function ClientOverview(access: Access) {
  const scopes = useResource<Scope>(
    dataMode() === "live" ? "/mt5/country-analysis/options" : base,
  );
  return (
    <>
      <Failure error={scopes.error} retry={scopes.reload} />
      <ClientPeriodView
        scopes={scopes.data ?? { from: "", to: "", symbols: [] }}
        {...access}
      />
    </>
  );
}
