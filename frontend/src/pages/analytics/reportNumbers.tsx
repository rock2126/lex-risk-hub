import { t } from "../../i18n/locale";

const decimal = (digits: number) =>
  new Intl.NumberFormat("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
const two = decimal(2);
const four = decimal(4);
const five = decimal(5);
const price = new Intl.NumberFormat("en-US", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 8,
});
const usd = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});
const compact = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  notation: "compact",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const signedUsd = new Set([
  "closedPnl",
  "clientPnlUsd",
  "floatingChange",
  "todayPnl",
  "pnlUsd",
  "pnlA",
  "pnlB",
  "todayPnlUsd",
  "intervalPnlUsd",
  "profitUsd",
  "floatingUsd",
  "dayPnlUsd",
  "realisedUsd",
  "floatingChangeUsd",
  "unrealisedUsd",
  "anchorFloatingUsd",
  "aInterval",
  "aRealised",
  "lpPnl",
  "residual",
  "detailIntervalUsd",
  "detailDifferenceUsd",
  "dayTotalUsd",
  "depositUsd",
  "withdrawUsd",
  "withdrawalUsd",
  "netDepositUsd",
  "netUsd",
]);
const signedLots = new Set([
  "netVolume",
  "netLots",
  "profitPerMm",
  "dpm",
  "expectedAUnits",
  "serverNetUnits",
  "diffUnits",
  "sweepUnits",
  "clientNetUnits",
]);
const rawTwo = new Set([
  "volume",
  "lots",
  "closedLots",
  "buyLots",
  "sellLots",
  "buyVolume",
  "sellVolume",
  "coverage",
  "commission",
  "fee",
  "swap",
]);
export function signedValue(number: number, text = two.format(number)) {
  return (
    <span className="report-number" data-sign={Math.sign(number)}>
      {text}
    </span>
  );
}
export function reportNumber(key: string, value: unknown) {
  if (
    value == null ||
    value === "" ||
    typeof value !== "number" ||
    !Number.isFinite(value)
  )
    return;
  if (signedUsd.has(key)) return signedValue(value, usd.format(value));
  if (["longLots", "shortLots", "longVolume", "shortVolume"].includes(key))
    return signedValue(
      key.startsWith("short") ? -Math.abs(value) : Math.abs(value),
      two.format(value),
    );
  if (
    key === "netNotional" ||
    key === "netNotionalUsd" ||
    key === "longVolumeUsd" ||
    key === "shortVolumeUsd"
  )
    return signedValue(
      key === "shortVolumeUsd" ? -Math.abs(value) : value,
      compact.format(value),
    );
  if (
    [
      "tradeVolumeUsd",
      "volumeUsd",
      "volumeAUsd",
      "volumeBUsd",
      "absUsd",
      "limitUsd",
    ].includes(key)
  )
    return usd.format(value);
  if (["clientWinRate", "distancePct", "utilisationPct"].includes(key))
    return value.toFixed(1) + "%";
  if (key === "rate") return five.format(value);
  if (key === "exposureM") return signedValue(value, four.format(value));
  if (signedLots.has(key)) return signedValue(value);
  if (rawTwo.has(key)) return two.format(value);
}
const common = [
  "server",
  "login",
  "name",
  "group",
  "country",
  "ticket",
  "direction",
  "volume",
  "symbol",
  "openTimeUtc",
  "priceOpen",
  "priceSL",
  "priceTP",
];
export const positionFields = (closed: boolean) => [
  ...common,
  ...(closed
    ? ["closeTimeUtc", "holdingSeconds", "priceClose", "reason"]
    : ["priceCurrent"]),
  "commission",
  "fee",
  "swap",
  "profit",
  "currency",
  "comment",
];
export const positionCaptions = (closed: boolean) => ({
  ticket: "Ticket",
  direction: t("类型"),
  priceSL: "S/L",
  priceTP: "T/P",
  openTimeUtc: t("开仓时间"),
  closeTimeUtc: t("平仓时间"),
  holdingSeconds: t("持仓时间(秒)"),
  priceCurrent: t("当前价"),
  reason: "Reason",
  fee: "Fee",
  swap: "Swap",
  profit: t(closed ? "盈亏" : "浮动盈亏"),
});
export function positionCell(key: string, value: unknown) {
  if (key === "direction" || key === "side") {
    const side = String(value).toLowerCase();
    if (side === "buy" || side === "sell")
      return (
        <span className={"trade-side " + side}>
          {t(side === "buy" ? "买" : "卖")}
        </span>
      );
  }
  if (
    (key === "openTimeUtc" || key === "closeTimeUtc") &&
    typeof value === "string"
  )
    return value.slice(0, 19).replace("T", " ");
  if (typeof value === "number") {
    if (key === "profit") return signedValue(value);
    if (
      key.startsWith("price") ||
      ["longAvgPrice", "shortAvgPrice", "currentPrice", "breakEven"].includes(
        key,
      ) ||
      key === "buyAvgPrice" ||
      key === "sellAvgPrice"
    ) {
      if (!value && (key === "priceSL" || key === "priceTP")) return "—";
      return price.format(value);
    }
  }
  return reportNumber(key, value);
}
