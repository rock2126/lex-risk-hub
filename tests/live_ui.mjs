import assert from "node:assert/strict";
import fs from "node:fs";
import { chromium } from "playwright";

const origin = new URL(process.argv[2]).origin;
const chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const browser = await chromium.launch({
  executablePath:
    process.env.CHROME_EXECUTABLE ||
    (fs.existsSync(chrome) ? chrome : undefined),
});
try {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 1000 },
  });
  page.setDefaultTimeout(15000);
  await page.goto(origin);
  await page
    .getByLabel("用户名")
    .fill(
      process.env.LEX_ADMIN_USER || process.env.FINCTRA_ADMIN_USER || "admin",
    );
  await page
    .getByLabel("密码", { exact: true })
    .fill(process.env.LEX_ADMIN_PASSWORD || process.env.FINCTRA_ADMIN_PASSWORD);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await page.locator("aside .workspace-mode").selectOption("live");
  await page.waitForURL((url) => url.searchParams.get("mode") === "live");
  const accounts = new Map();
  await page.goto(origin + "/?mode=live#/accounts");
  {
    const platform = "MT5";
    const form = page.locator(".account-filters");
    await form.getByLabel("平台", { exact: true }).press("ArrowDown");
    await page
      .locator(".ant-select-dropdown:visible")
      .getByTitle(platform, { exact: true })
      .click();
    const [response] = await Promise.all([
      page.waitForResponse((res) => {
        const url = new URL(res.url());
        return (
          url.pathname === "/api/reports/trading-accounts" &&
          url.searchParams.get("platform") === platform
        );
      }),
      form.getByRole("button", { name: /查\s*询/ }).click(),
    ]);
    assert.equal(response.status(), 200);
    const list = await response.json();
    const login = String(list.rows[0].login);
    await page
      .locator("main tbody tr[data-row-key]")
      .first()
      .getByText(login, { exact: true })
      .waitFor();
    accounts.set(platform.toLowerCase(), login);
    console.log(
      platform + " account directory matched UI and API, total " + list.total,
    );
  }
  for (const [route, kind, field] of [
    ["hub-open", "positions", "positionId"],
    ["mt5-deals", "deals", "ticket"],
    ["mt5-orders", "orders", "ticket"],
  ]) {
    const source = "mt5";
    const [fetched] = await Promise.all([
      page.waitForResponse(
        (res) => {
          const u = new URL(res.url());
          return (
            u.pathname === "/api/" + source + "/" + kind &&
            u.searchParams.get("mode") === "live"
          );
        },
        { timeout: 65000 },
      ),
      page.goto(origin + "/?mode=live#/" + route),
    ]);
    assert.equal(fetched.status(), 200, source + "/" + kind);
    const data = await fetched.json();
    assert.equal(data.rows.length, Math.min(data.total, 50));
    await page
      .locator("main .table-toolbar strong")
      .filter({ hasText: data.total.toLocaleString() + " 条记录" })
      .waitFor();
    if (data.rows.length)
      await page
        .locator("main tbody tr[data-row-key]")
        .first()
        .getByText(String(data.rows[0][field]), { exact: true })
        .first()
        .waitFor();
    console.log(
      source +
        "/" +
        kind +
        " matched UI and authenticated API, total " +
        data.total,
    );
  }
  await page.goto(origin + "/?mode=live#/hub-account");
  for (const [platform, login] of accounts) {
    await page.getByLabel("交易账号").fill(login);
    await page.getByRole("button", { name: /查\s*询/ }).click();
    await page
      .locator("main .table-toolbar strong")
      .filter({ hasText: platform.toUpperCase() + " · " + login })
      .waitFor();
    await page
      .locator("main tbody tr[data-row-key]")
      .first()
      .getByText(login, { exact: true })
      .first()
      .waitFor();
    console.log(platform + " customer lookup matched the Live account");
  }
  {
    const endpoint = "/mt5/eod";
    const [response] = await Promise.all([
      page.waitForResponse(
        (r) => new URL(r.url()).pathname === "/api" + endpoint,
      ),
      page.goto(origin + "/?mode=live#/hub-eodpos"),
    ]);
    assert.equal(response.status(), 200);
    const result = await response.json();
    assert.ok(Number.isInteger(result.total));
    const panel = page.locator("main");
    await panel
      .locator(".table-toolbar strong")
      .filter({ hasText: result.total.toLocaleString() + " 条记录" })
      .waitFor();
    console.log(
      endpoint + " matched the authenticated Live view, total " + result.total,
    );
  }
} finally {
  await browser.close();
}
