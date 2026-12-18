import assert from "node:assert/strict";
import { checkWidths } from "./viewports.mjs";

const routes = [
  "hub-risk", "hub-currency", "hub-symrisk", "hub-nop", "hub-daily", "hub-country",
  "hub-clients", "hub-account", "hub-open", "hub-report", "hub-eodpos", "hub-sympnl",
  "hub-recent", "hub-balance", "mt5-orders", "mt5-deals", "hub-abadmin", "liquidity",
  "accounts", "products", "category", "dashboard", "alerts", "rules", "sources",
  "users", "roles", "audit", "settings", "support", "profile", "group-profiles",
];

// Run on a dedicated, authenticated page. No mutations or external destinations are needed.
export async function verifyLiveWorkspace(page, origin, { fixture = false } = {}) {
  const failures = [];
  const pending = new Set();
  const paths = new Set();
  let last = Date.now();
  let route = "";
  page.on("pageerror", (error) => failures.push(route + " " + error.message));
  page.on("request", (req) => {
    const path = new URL(req.url()).pathname;
    if (!path.startsWith("/api/") || path === "/api/alerts/stream") return;
    pending.add(req);
    last = Date.now();
  });
  const finish = (req) => { if (pending.delete(req)) last = Date.now(); };
  page.on("requestfinished", finish);
  page.on("requestfailed", finish);
  page.on("response", (response) => {
    const url = new URL(response.url());
    if (!url.pathname.startsWith("/api/")) return;
    paths.add(url.pathname);
    if (!response.ok()) failures.push(route + " " + response.status() + " " + url.pathname);
    if (url.searchParams.get("mode") === "demo") failures.push(route + " requested Demo data");
  });
  async function settled() {
    const deadline = Date.now() + 30000;
    last = Date.now();
    while (Date.now() < deadline && (pending.size || Date.now() - last < 350))
      await new Promise((resolve) => setTimeout(resolve, 75));
    assert.equal(pending.size, 0, "pending " + [...pending].map((r) => new URL(r.url()).pathname));
  }
  const goto = (target) => page.goto(origin + "/?mode=live#/" + target);
  const main = page.locator("main");
  const responseFor = (path) => page.waitForResponse(
    (res) => new URL(res.url()).pathname === "/api/" + path, { timeout: 30000 });
  for (route of routes) {
    try {
      const table = route === "mt5-orders" || route === "mt5-deals";
      const [response] = await Promise.all([
        table ? responseFor("mt5/" + route.slice(4)) : undefined, goto(route),
      ]);
      await page.locator('main[data-route="' + route + '"] h1').first().waitFor({ timeout: 15000 });
      await settled();
      const text = await main.innerText();
      const problem = text.match(/页面不存在|没有执行权限|页面加载失败|服务遇到了一点问题|尚未配置，请联系管理员|\bNaN\b|\bInfinity\b/);
      if (problem) {
        const at = problem.index;
        throw new Error("Unexpected content " + (fixture ?
          text.slice(Math.max(at - 36, 0), at + 40).replaceAll("\n", " ") : problem[0]));
      }
      if (fixture) await checkWidths(page, route, [1440, 1024, 768, 390, 375]);
      if (route === "hub-report") {
        if (fixture) {
          const dates = main.locator('input[type="datetime-local"]');
          await dates.first().fill("2026-01-06T00:00");
          await dates.last().fill("2026-01-06T23:59");
        }
        const [closed] = await Promise.all([responseFor("mt5/dealer/closed-report"),
          main.getByRole("button", { name: /查\s*询/ }).click()]);
        assert.equal(closed.status(), 200);
        assert.ok(Array.isArray(await closed.json()));
        await settled();
      }
      if (table) {
        const data = await response.json();
        assert.equal(data.rows.length, Math.min(data.total, 50));
        assert.equal(await main.locator(".table-toolbar strong").first().innerText(),
          data.total.toLocaleString() + " 条记录");
        if (data.rows.length) await main.locator("tbody tr[data-row-key]").first()
          .getByText(String(data.rows[0].ticket), { exact: true }).first().waitFor({ timeout: 5000 });
      }
      if (route === "accounts") {
        const form = main.locator(".account-filters");
        await form.locator(".ant-select-selector").nth(1).click();
        await page.locator(".ant-select-dropdown:visible").getByTitle("MT5", { exact: true }).click();
        const [response] = await Promise.all([
          page.waitForResponse((r) => {
            const u = new URL(r.url());
            return u.pathname === "/api/reports/trading-accounts" &&
              u.searchParams.get("platform") === "MT5" && u.searchParams.get("mode") === "live";
          }),
          form.getByRole("button", { name: /查\s*询/ }).click(),
        ]);
        const accounts = await response.json();
        assert.ok(accounts.total > 0 && accounts.rows.every((r) => r.platform === "MT5"));
        await main.locator("tbody tr[data-row-key]").first()
          .getByText(String(accounts.rows[0].login), { exact: true }).first().waitFor();
        await settled();
      }
      if (route === "hub-account") {
        let login = "7";
        if (!fixture) {
          const response = await page.request.get(origin + "/api/mt5/accounts?mode=live&size=1");
          assert.equal(response.status(), 200);
          const [sample] = (await response.json()).rows;
          assert.ok(sample?.login, "No MT5 account available for the customer lookup");
          login = String(sample.login);
        }
        const search = main.getByLabel("客户查询", { exact: true });
        await search.fill(login);
        const [found] = await Promise.all([responseFor("mt5/dealer/search"), search.press("Enter")]);
        assert.ok((await found.json()).some((row) => String(row.login) === login));
        await main.locator("tbody").getByText(login, { exact: true }).first().waitFor({ timeout: 5000 });
        const [detail] = await Promise.all([responseFor("mt5/accounts"), goto("hub-account?login=" + encodeURIComponent(login))]);
        assert.ok(String((await detail.json()).rows[0].login) === login);
        await main.getByText("MT5 · " + login, { exact: true }).waitFor({ timeout: 5000 });
        await main.getByRole("tab", { name: "按成交重算" }).click({ timeout: 5000 });
        await settled();
      }
    } catch (error) {
      failures.push(route + " " + error.message.slice(0, 150));
    }
  }
  for (const path of ["dealer/positions", "dealer/closed-report", "dealer/eod", "dealer/accounts",
    "dealer/fills", "country-analysis/facts", "orders", "deals"]) {
    if (!paths.has("/api/mt5/" + path)) failures.push("Missing Live query " + path);
  }
  assert.deepEqual(failures, []);
  return { pages: routes.length, endpoints: paths.size };
}
