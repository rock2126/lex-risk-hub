export const liveReports: Record<
  string,
  { kind: string; login?: boolean; symbol?: boolean }
> = {
  "hub-eodpos": { kind: "eod", login: true, symbol: true },
  "hub-currency": { kind: "currencies" },
  "hub-risk": { kind: "groups" },
  "hub-symrisk": { kind: "exposure", symbol: true },
  "hub-sympnl": { kind: "company-pnl", symbol: true },
  "hub-recent": { kind: "clients", login: true },
  "hub-nop": { kind: "exposure", symbol: true },
  "hub-daily": { kind: "daily" },
  "hub-country": { kind: "country" },
  "hub-clients": { kind: "clients", login: true },
  accounts: { kind: "accounts", login: true },
  "hub-open": { kind: "positions", login: true, symbol: true },
  "hub-report": { kind: "closed", login: true, symbol: true },
  "hub-balance": { kind: "cash", login: true },
  products: { kind: "symbols", symbol: true },
  "mt5-orders": { kind: "orders", login: true, symbol: true },
  "mt5-deals": { kind: "deals", login: true, symbol: true },
};
