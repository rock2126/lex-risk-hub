// Check dashboard refresh with a real session and controlled gateway outages.
import assert from "node:assert/strict";
import fs from "node:fs";
import { chromium } from "playwright";

const origin = new URL(process.argv[2]).origin;
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(new URL(origin).hostname));
const chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const browser = await chromium.launch({
  executablePath: process.env.CHROME_EXECUTABLE || (fs.existsSync(chrome) ? chrome : undefined),
});
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 980 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const main = page.locator("main");
  const refresh = main.getByRole("button", { name: /^刷\s*新$/ });
  const automatic = main.getByRole("switch", { name: "自动刷新", exact: true });
  const status = main.locator(".network-status");
  await page.goto(origin + "/?mode=demo#/hub-risk");
  await page.getByLabel("用户名").fill("admin");
  await page.getByLabel("密码", { exact: true }).fill(process.env.LEX_ADMIN_PASSWORD);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await main.locator(".risk-servers span").first().waitFor();
  await automatic.click();
  const book = "**/api/reports/hub-risk/book-turnover?*";
  let attempts = 0;
  await page.route(book, (route) => {
    attempts++;
    return route.fulfill({ status: 502, body: "<h1>502 Bad Gateway</h1>" });
  });
  await refresh.click();
  await status.waitFor();
  // Speed up the three scheduled GET retries via the real online event.
  for (let i = 0; i < 3; i++) {
    const response = page.waitForResponse(book);
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await (await response).finished();
    await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => done())));
  }
  await status.getByText("连接暂时中断，部分数据无法显示。").waitFor();
  assert.equal(attempts, 4);
  assert.doesNotMatch(await main.innerText(), /502 Bad Gateway|重试/);
  assert.equal(await main.locator(".request-failure").count(), 0);
  await page.unroute(book);
  const reads = ["book-turnover", "risk-status", "history-scoped", "exposure-scoped", "risk-exceptions"];
  const results = await Promise.all([
    ...reads.map((name) => page.waitForResponse("**/api/reports/hub-risk/" + name + "?*")),
    refresh.click(),
  ]);
  for (const res of results.slice(0, -1)) assert.equal(res.status(), 200);
  await status.waitFor({ state: "hidden" });
  assert.equal(await automatic.isChecked(), false);

  // The browser and the broker need not agree on today's date.
  let day = "2026-03-28";
  await page.route("**/api/mt5/**", (route) => {
    const path = new URL(route.request().url()).pathname;
    return route.fulfill({ json: path.endsWith("/country-analysis/options")
      ? { serverDay: day, serverZone: "Europe/Helsinki", from: "2026-03-01", to: day, symbols: [] }
      : [] });
  });
  await page.route("**/api/reports/hub-balance/options?*", (r) =>
    r.fulfill({ json: { groups: [], servers: [] } }));
  const untilDay = (date) => page.waitForResponse((res) => {
    const u = new URL(res.url());
    return u.pathname === "/api/mt5/dealer/fills" && u.searchParams.get("to") === date;
  });
  await Promise.all([untilDay(day), page.goto(origin + "/?mode=live#/hub-risk")]);
  await automatic.click();
  day = "2026-03-29";
  await Promise.all([untilDay(day), refresh.click()]);
  assert.equal(await main.locator(".request-failure").count(), 0);
  assert.deepEqual(errors, []);
  console.log("Passed: bounded 502 recovery, single status, complete risk refresh and broker-day rollover");
} finally {
  await browser.close();
}
