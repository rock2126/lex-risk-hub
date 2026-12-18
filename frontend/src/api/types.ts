export type Row = Record<string, unknown>;
export interface Section {
  dataset: string;
  name: string;
  fields: string[];
}
export interface Page<T> {
  rows: T[];
  total: number;
}
export interface Source {
  intake?: "managed" | "api" | "mt5-quotes" | "mt5-manager";
  serverName?: string;
  serverAddress?: string;
  managerEndpoint?: string;
  serverZone?: string;
  streamState?: "CONNECTING" | "STREAMING" | "DISCONNECTED";
  ruleCount?: number;
  alertCount?: number;
  active?: boolean;
  revision?: number;
  id: number;
  name: string;
  platform: string;
  mode: "DEMO" | "LIVE";
  lastSuccessAt?: string;
  lastError?: string;
  sourceAsOf?: string;
}
export interface Overview {
  asOf: string;
  period: { from: string; to: string };
  sources: Source[];
  rules: number;
  activity: {
    todayAlerts: number;
    alertedAccounts: number;
    resolutionRate: number;
  };
  distribution: {
    ruleType: number | null;
    ruleTypeName?: string;
    total: number;
  }[];
  latest: Pick<
    AlertRow,
    | "id"
    | "occurredAt"
    | "summary"
    | "status"
    | "priority"
    | "sourceName"
    | "ruleType"
    | "ruleTypeName"
    | "tradeAccount"
    | "symbol"
    | "valueText"
  >[];
  queues: { status: string; total: number }[];
  trend: { day: string; total: number }[];
}
export interface RuleField {
  key: string;
  type:
    "bool" | "int" | "number" | "string" | "stringList" | "enumMulti" | "enum";
  labelZh: string;
  labelEn: string;
  format?: string | null;
  unit?: string | null;
  placeholderEn?: string | null;
  placeholderZh?: string | null;
  helpEn?: string;
  helpZh?: string;
  min: number | null;
  max: number | null;
  required: boolean;
  default: unknown;
  options?: { labelEn: string; labelZh: string; value: string }[];
}
export type ScopeDimension = "groups" | "symbols" | "logins" | "currencies";
export interface RuleSchema {
  nameEn: string;
  scopeDimensions: ScopeDimension[];
  type: number;
  slug: string;
  nameZh: string;
  meaningTemplateZh: string;
  meaningTemplateEn: string;
  meaningTemplateRangeEn?: string;
  meaningTemplateRangeZh?: string;
  fields: RuleField[];
  throttle: {
    reportIntervalSec: number;
    maxRemindCount: number;
    resetOnValueChange: boolean;
  };
}
export interface Rule {
  dataSourceName?: string;
  sourceActive?: boolean;
  unavailableReason?: string;
  coverage?: {
    state:
      "READY" | "WAITING_HISTORY" | "MISSING_MARKS" | "NO_ELIGIBLE_ACCOUNTS";
    checkedAt: string;
    coveredSymbols?: string[];
    missingSymbols?: string[];
    historyFrom?: string;
    readyAt?: string;
    ageEligible?: number;
  };
  triggerCount?: number;
  appliedVersion?: number;
  updatedAt?: string;
  id?: number;
  revision?: number;
  type: number;
  dataSourceId: number;
  enabled: boolean;
  name: string;
  priority: string;
  params: Record<string, unknown>;
  scopeLogins: string[];
  scopeGroups: string[];
  scopeSymbols: string[];
  scopeCurrencies: string[];
  reportIntervalSec: number;
  maxRemindCount: number;
  resetOnValueChange: boolean;
}
export interface AlertRow {
  product: string;
  sourceName?: string;
  platform?: string;
  ruleTypeName?: string;
  ruleName?: string;
  tradeAccount?: string;
  accountName?: string;
  groupName?: string;
  currency?: string;
  valueText?: string;
  serverTime?: string;
  serverZone?: string;
  assignee?: string;
  handledAt?: string;
  id: number;
  sourceId: number | null;
  ruleType: number | null;
  summary: string;
  status: string;
  priority: string;
  login?: string;
  symbol?: string;
  occurredAt: string;
  revision: number;
  note?: string;
  handledBy?: string;
}
