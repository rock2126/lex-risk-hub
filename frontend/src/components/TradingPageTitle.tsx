import type { ReactNode } from "react";
import { titles } from "../catalog";
import { dataMode } from "../api/mode";
import { language } from "../i18n/locale";

type Description = [zh: string, en: string];

const descriptions: Record<string, Description> = {
  "hub-risk": [
    "汇总所选服务器、账户组和分仓的权益、保证金与敞口。今日平仓盈亏、浮盈变化和 B 仓盈亏采用公司视角，正值表示公司盈利。",
    "Review equity, margin and exposure across the selected servers, groups and books. Today's closed P&L, floating P&L change and B-book P&L use the company perspective. Positive values mean a company profit.",
  ],
  "hub-currency": [
    "按货币查看净敞口及其美元价值。外汇拆分为基础货币和报价货币，正值表示客户净多头。",
    "View net exposure by currency and its USD value. FX positions are split into base and quote currencies. Positive exposure means clients are net long.",
  ],
  "hub-symrisk": [
    "按品种汇总跨服务器净敞口、名义金额和今日盈亏。DPM 表示每百万美元成交额对应的公司盈亏。",
    "Compare net exposure, notional value and today's P&L by symbol across servers. DPM measures company P&L per million USD of turnover.",
  ],
  "hub-nop": [
    "按核心品种比较 A 仓应对冲头寸与各流动性提供商的净头寸。差额等于应对冲量减去实际对冲量，零表示已完全对冲。",
    "Compare expected A-book hedges with net positions held at liquidity providers by core symbol. The difference is expected minus actual hedge. Zero indicates a fully hedged position.",
  ],
  "hub-daily": [
    "按服务器交易日查看成交额、入金、出金和盈亏，比较所选日期范围内的变化。",
    "Compare turnover, deposits, withdrawals and P&L by server trading day over the selected period.",
  ],
  "hub-country": [
    "按客户所在国家或地区汇总交易手数和已实现盈亏。盈亏采用公司视角，正值表示公司盈利。",
    "Compare lots and realised P&L by client country or region. Positive P&L means a company profit.",
  ],
  "hub-clients": [
    "按所选期间查看客户盈利和亏损排行。此页采用公司视角，同一笔交易在客户查询中的盈亏方向相反。",
    "Rank client accounts by gains and losses for the selected period. This leaderboard uses the company perspective. Client Lookup shows the corresponding P&L from the client's perspective.",
  ],
  "hub-account": [
    "按证件号、邮箱、姓名或交易账号查找客户，查看关联账户、美元汇总和当前持仓。账户盈亏采用客户视角，正值表示客户盈利。",
    "Find a client by ID, email, name or trading login to see linked accounts, USD totals and open positions. Positive account P&L means the client made a profit.",
  ],
  "hub-open": [
    "查看当前持仓的方向、手数、开仓价和浮动盈亏，可按交易账户或品种核对敞口。",
    "Review open positions, including side, lots, entry price and floating P&L, and check exposure by account or symbol.",
  ],
  "hub-report": [
    "查询所选期间的平仓记录，核对开平仓时间、成交价格和已实现盈亏。",
    "Review positions closed during the selected period, including entry and exit times, execution prices and realised P&L.",
  ],
  "hub-eodpos": [
    "选择平台和交易日，查看日切时仍持有的头寸，核对账户、品种、方向和手数。",
    "Choose a platform and trading date to inspect positions held at day cut, including account, symbol, side and lots.",
  ],
  "hub-sympnl": [
    "按品种查看所选期间的公司平仓盈亏与区间盈亏。区间 DPM 等于公司区间盈亏除以同期成交额的百万美元数。",
    "Review company closed and interval P&L by symbol. Interval DPM divides company P&L by turnover in millions of USD over the same period.",
  ],
  "hub-recent": [
    "按账户查看所选期间的已实现盈亏，识别盈利和亏损账户。正值表示客户盈利。",
    "Review realised P&L by account for the selected dates and identify winning and losing accounts. Positive values mean client profit.",
  ],
  "hub-balance": [
    "逐笔核对入金、出金和信用调整，可按服务器、账户、币种和资金流水类型筛选。",
    "Inspect deposits, withdrawals and credit adjustments. Filter cash movements by server, account, currency and transaction type.",
  ],
  "hub-abadmin": [
    "查看 STP 路由规则、账户分仓记录和结转事件，并核对 A/B 快照与 LP 对账结果。路由规则按顺序取首个匹配项。",
    "Review STP routing rules, account book assignments, carry transfers, A/B snapshots and LP reconciliation. The first matching routing rule applies.",
  ],
  liquidity: [
    "查看各流动性提供商的期初净值、当前净值与净入金。当前净值减去期初净值及净入金，即为该账户的区间盈亏。",
    "Review beginning equity, current equity and net deposits for each liquidity provider. Period P&L equals current equity minus beginning equity and net deposits.",
  ],
  "mt5-orders": [
    "按账户或品种查询 MT5 当前挂单，核对订单方向、价格和剩余数量。",
    "Inspect current MT5 pending orders by account or symbol, including side, price and remaining volume.",
  ],
  "mt5-deals": [
    "按交易时间、账户或品种查询逐笔成交，核对成交价格和手数。",
    "Look up executions by time, account or symbol and check the fill price and volume.",
  ],
};

const liveDescriptions: Record<string, Description> = {
  "hub-risk": [
    "汇总 MT5 服务器的权益、余额、保证金和净敞口。平仓盈亏采用公司口径，正值表示公司盈利。",
    "Review MT5 server equity, balance, margin and net exposure. Positive realised P&L means a company profit.",
  ],
  "hub-nop": [
    "按品种核对快照中的多仓、空仓和净头寸，查看尚未抵消的敞口。",
    "Review long, short and net positions by symbol to identify outstanding exposure in the snapshot.",
  ],
  "hub-account": [
    "输入 MT5 交易账号，查看账户、持仓、成交、已实现盈亏和成交后价格变化。",
    "Enter an MT5 login to inspect the account, positions, deals, realised P&L and execution markouts.",
  ],
  "hub-currency": [
    "将持仓拆分为基础币种和盈利币种两侧，按各币种原始单位汇总净敞口。",
    "Split positions into base and profit currency legs and review net exposure in each currency’s own units.",
  ],
  "hub-symrisk": [
    "按品种核对所选平台的持仓手数及净敞口。",
    "Review open volume and net exposure by symbol on the selected platform.",
  ],
  "hub-daily": [
    "按日汇总所选平台的成交与盈亏，比较指定期间的交易活动。",
    "Review daily trading activity and P&L over the selected period.",
  ],
  "hub-clients": [
    "按交易账户汇总指定期间的成交和已实现盈亏，查看客户交易表现。",
    "Compare client trading activity and realised P&L by account over the selected period.",
  ],
  "hub-country": [
    "按客户国家或地区汇总指定期间的交易活动及盈亏。",
    "Review trading activity and P&L by client country or region over the selected period.",
  ],
  "hub-balance": [
    "按账户和日期查询资金流水，核对金额、币种和交易类型。",
    "Review cash movements by account and date, including amount, currency and transaction type.",
  ],
  "hub-sympnl": [
    "按品种汇总所选期间的成交和公司盈亏。",
    "Review turnover and company P&L by symbol for the selected period.",
  ],
};

export function tradingPageDescription(route: string) {
  const description =
    (dataMode() === "live" ? liveDescriptions[route] : undefined) ??
    descriptions[route];
  return description?.[language === "en" ? 1 : 0];
}

export default function TradingPageTitle({
  route,
  status,
}: {
  route: string;
  status?: ReactNode;
}) {
  const description = tradingPageDescription(route);
  return (
    <div className="page-introduction">
      {status ? (
        <div className="page-title-row">
          <h1>{titles[route]}</h1>
          {status}
        </div>
      ) : (
        <h1>{titles[route]}</h1>
      )}
      {description && <p>{description}</p>}
    </div>
  );
}
