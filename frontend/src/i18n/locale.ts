import translations from "./messages.json";

export type Language = "zh" | "en";
const key = "lex:language";
const stored = localStorage.getItem(key);
// Migrate the retired locale once so that saved preferences remain valid.
if (stored === "ja") localStorage.setItem(key, "en");
export const language: Language =
  stored === "en" || stored === "ja" ? "en" : "zh";
const messages: Record<string, string> = translations;
export function t(text: string): string {
  return language === "zh" ? text : (messages[text] ?? text);
}
export function translateAlertSummary(summary: string): string {
  if (language !== "en") return summary;
  const quoteMove =
    /^(.+?) · (.+?) (\d+)s 报价波动 ([-+\d.eE]+)( 点|%)（阈值 ([-+\d.eE]+)( 点|%)）$/.exec(
      summary,
    );
  if (quoteMove) {
    const [, name, symbol, seconds, metric, unit, threshold, thresholdUnit] =
      quoteMove;
    const englishUnit = (value: string) => (value === " 点" ? " points" : "%");
    return `${t(name)} · ${symbol} ${seconds}s quote movement ${metric}${englishUnit(unit)} (threshold ${threshold}${englishUnit(thresholdUnit)})`;
  }
  const quoteGap =
    /^(.+?) · (.+?) 已连续 ([-+\d.eE]+) 秒未收到报价$/.exec(summary);
  if (quoteGap)
    return `${t(quoteGap[1])} · ${quoteGap[2]} has received no quote for ${quoteGap[3]} seconds`;
  const metric =
    /^(.+?) · (.+) ([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)$/.exec(
      summary,
    );
  return metric ? `${t(metric[1])} · ${t(metric[2])} ${metric[3]}` : summary;
}
export function setLanguage(value: Language) {
  if (value === language) return;
  localStorage.setItem(key, value);
  location.reload();
}
document.documentElement.lang = language === "zh" ? "zh-CN" : language;
