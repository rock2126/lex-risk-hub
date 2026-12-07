import { t } from "../../i18n/locale";

export const exposureColumns = {
  symbol: "品种",
  longVolume: "多头手数",
  shortVolume: "空头手数",
  netVolume: "净手数",
  longAvgPrice: "多头均价",
  shortAvgPrice: "空头均价",
  currentPrice: "现价",
  netNotional: "≈ 名义价值",
  floatingUsd: "浮动盈亏(客户)",
  floatingChange: "浮动盈亏变化(公司)",
  closedPnl: "平仓盈亏(公司)",
  tradeVolumeUsd: "成交额(USD)",
  dpm: "当前 DPM",
  todayPnl: "今日盈亏(公司)",
  breakEven: "当日平衡价",
  distancePct: "距平衡%",
  positionCount: "持仓数",
  servers: "服务器",
};
export const currencyColumns = {
  currency: "币种",
  netVolume: "净量",
  rate: "汇率→USD",
  netUsd: "净敞口 (USD)",
  exposureM: "敞口 (M)",
  coverage: "对冲覆盖",
};
export const symbolExposureColumns = {
  symbol: "品种",
  netNotionalUsd: "净敞口 (USD)",
  absUsd: "绝对敞口 (USD)",
  limitUsd: "Limit",
  utilisationPct: "占用率",
  status: "状态",
  accounts: "账户数",
};
export const dailyColumns = {
  date: "交易日",
  volumeUsd: "成交额 (USD)",
  volumeAUsd: "A Book 成交额 (USD)",
  volumeBUsd: "B Book 成交额 (USD)",
  executions: "成交笔数",
  depositUsd: "入金",
  withdrawalUsd: "出金",
  netDepositUsd: "净入金",
  floatingUsd: "浮动盈亏(公司)",
  dayPnlUsd: "已实现(公司)",
  floatingChangeUsd: "浮动盈亏变化(公司)",
  dayTotalUsd: "区间盈亏(公司)",
  dpm: "DPM",
};
export const eodColumns = {
  server: "服务器",
  positionId: "持仓ID",
  login: "账号",
  name: "姓名",
  country: "国家",
  symbol: "品种",
  side: "方向",
  lots: "手数",
  openTime: "开仓时间",
  priceOpen: "开仓价",
  priceCurrent: "市价",
  commission: "手续费",
  taxes: "税费",
  agentCommission: "代理佣金",
  swap: "库存费",
  profit: "盈亏",
  currency: "币种",
  comment: "备注",
};
export const translatedColumns = (columns: Record<string, string>) =>
  Object.fromEntries(
    Object.entries(columns).map(([key, caption]) => [key, t(caption)]),
  );
