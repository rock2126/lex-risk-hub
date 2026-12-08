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
export function setLanguage(value: Language) {
  if (value === language) return;
  localStorage.setItem(key, value);
  location.reload();
}
document.documentElement.lang = language === "zh" ? "zh-CN" : language;
