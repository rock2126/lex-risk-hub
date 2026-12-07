export const presets = [
  "当日",
  "近三日",
  "本周",
  "本月",
  "近 7 天",
  "近 30 天",
] as const;
export type Preset = (typeof presets)[number];

export interface BalanceOptions {
  servers: string[];
  currencies: string[];
  groups: string[];
  offsetMinutes: number;
  asOf: string;
}
export const emptyBalanceOptions: BalanceOptions = {
  servers: [],
  currencies: [],
  groups: [],
  asOf: "",
  offsetMinutes: 0,
};
export interface BalanceFilters {
  server: string;
  fromAt: string;
  toAt: string;
  kind: string;
  currency: string;
  groups: string[];
  book: string;
  login: string;
  comment: string;
  commentNot: string;
}

// UTC accessors on a shifted instant keep these server wall times independent of the browser zone.
export function period(
  preset: Preset,
  { asOf, offsetMinutes }: BalanceOptions,
) {
  if (!asOf) return { fromAt: "", toAt: "" };
  const end = new Date(Date.parse(asOf) + offsetMinutes * 60_000);
  const start = new Date(end);
  if (preset === "近 7 天" || preset === "近 30 天") {
    start.setUTCDate(start.getUTCDate() - (preset === "近 7 天" ? 7 : 30));
  } else {
    start.setUTCHours(0, 0, 0, 0);
    if (preset === "近三日") start.setUTCDate(start.getUTCDate() - 2);
    if (preset === "本周")
      start.setUTCDate(start.getUTCDate() - ((start.getUTCDay() + 6) % 7));
    if (preset === "本月") start.setUTCDate(1);
  }
  return {
    fromAt: start.toISOString().slice(0, 16),
    toAt: end.toISOString().slice(0, 16),
  };
}

export function queryFor(filters: BalanceFilters, live: boolean) {
  const { groups, fromAt, toAt, ...fields } = filters;
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(fields)) {
    if (value.trim()) query.set(key, value.trim());
  }
  if (groups.length) query.set("groups", groups.join("\u0001"));
  if (fromAt) query.set("fromAt", fromAt);
  if (toAt) query.set("toAt", toAt);
  if (live) query.set("serverClock", "true");
  return query;
}
