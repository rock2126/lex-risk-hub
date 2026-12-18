import assert from "node:assert/strict";
import fs from "node:fs";
import { chromium } from "playwright";
import { checkWidths } from "./viewports.mjs";

const origin = new URL(process.argv[2]).origin;
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(new URL(origin).hostname));
const chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const browser = await chromium.launch({
  executablePath: process.env.CHROME_EXECUTABLE || (fs.existsSync(chrome) ? chrome : undefined),
});
const routes = [
  "hub-risk", "hub-currency", "hub-symrisk", "hub-nop", "hub-daily", "hub-country",
  "hub-clients", "hub-account", "hub-open", "hub-report", "hub-eodpos", "hub-sympnl",
  "hub-recent", "hub-balance", "hub-abadmin", "liquidity", "accounts", "products",
  "category", "dashboard", "alerts", "rules", "sources", "users", "roles", "audit",
  "settings", "support", "profile", "group-profiles",
];
const widths = [1440, 1024, 768, 390, 375];
const languages = ["zh", "en"];
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 980 } });
  const errors = [];
  const go = (route) => page.goto(origin + "/?mode=demo#/" + route);
  page.on("pageerror", (e) => errors.push(e.message));
  await go("hub-risk");
  await page.getByLabel("用户名").fill("admin");
  await page.getByLabel("密码", { exact: true }).fill(process.env.LEX_ADMIN_PASSWORD);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await page.locator(".risk-servers span").first().waitFor();
  page.on("response", (response) => {
    const path = new URL(response.url()).pathname;
    if (path.startsWith("/api/") && response.status() >= 400)
      errors.push(path + " HTTP " + response.status());
  });
  for (const lang of languages) {
    await page.evaluate((value) => localStorage.setItem("lex:language", value), lang);
    await page.reload();
    await page.locator("header .connection-pill.online").waitFor();
    assert.equal(await page.locator("html").getAttribute("lang"), lang === "zh" ? "zh-CN" : "en");
    for (const route of routes) {
      await go(route);
      await page.locator('main[data-route="' + route + '"] h1').first().waitFor();
      await page.evaluate(() => document.fonts.ready);
      await page.waitForTimeout(200);
      await page.locator(".api-request-status").waitFor({ state: "hidden" });
      try {
        await checkWidths(page, lang + " " + route, widths);
      } catch (e) {
        errors.push(e.message);
      }
    }
    console.log(lang, "checked", routes.length, "pages,", errors.length, "issues so far");
  }
  assert.deepEqual([...new Set(errors)], []);
  console.log("Passed:", languages.length * widths.length * routes.length,
    "Demo page, language and viewport combinations including 375px");
} finally {
  await browser.close();
}
