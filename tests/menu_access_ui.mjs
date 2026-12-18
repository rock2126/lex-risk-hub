// Exercise the console as a reader with exactly one menu grant at a time on a disposable installation.
import assert from "node:assert/strict";
import fs from "node:fs";
import { randomBytes } from "node:crypto";
import { chromium } from "playwright";

const origin = new URL(process.argv[2]).origin;
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(new URL(origin).hostname));
const chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const browser = await chromium.launch({
  executablePath: process.env.CHROME_EXECUTABLE || (fs.existsSync(chrome) ? chrome : undefined),
});
const username = "menu_" + randomBytes(5).toString("hex");
const password = randomBytes(24).toString("base64url");
const admin = await browser.newContext({ baseURL: origin });
const issues = [];
let user;
const totals = { pages: 0, denied: 0, checked: 0 };

async function read(context, path, expected = 200) {
  const response = await context.request.get("/api" + path);
  assert.equal(response.status(), expected, path + " HTTP " + response.status() + " expected " + expected);
  if (expected === 403) {
    totals.denied++;
    return;
  }
  return response.json();
}
async function submit(context, path, method, data) {
  const csrf = await read(context, "/session/csrf");
  const response = await context.request.fetch("/api" + path, {
    method,
    headers: { [csrf.header]: csrf.token },
    ...(path === "/session/login" ? { form: data } : { data }),
  });
  assert.equal(response.status(), 200, method + " " + path + " HTTP " + response.status());
}
async function checkApi(context, menu) {
  const only = async (target, ...allowed) => {
    if (!allowed.includes(menu)) await read(context, target, 403);
  };
  if (menu === "products") {
    await read(context, "/reports/products/2/directory");
    assert.ok((await read(context, "/reports")).every((item) => item.dataset === "products"));
    for (const target of [
      "/reports/trading-accounts?size=1", "/reports/hub-report/positions?size=1",
      "/reports/hub-report/positions/csv", "/reports/hub-account/customers?q=100001",
      "/reports/hub-account/customers/csv?q=100001", "/reports/hub-risk/totals-scoped",
      "/mt5/accounts?mode=live", "/mt5/deals/csv?mode=live", "/mt5/dealer/accounts?mode=live",
      "/liquidity", "/routing-rules", "/exposure-limits", "/analysis/trades", "/settings/profile",
    ]) await read(context, target, 403);
  } else if (menu === "hub-account") {
    await read(context, "/reports/hub-report/positions?login=100001&server=MT5-Live-01");
    await read(context, "/reports/hub-report/positions", 403);
    await read(context, "/reports/hub-report/positions?login=7&login=&server=MT5-Live-01", 403);
    await read(context, "/reports/hub-report/positions/csv?login=7&server=MT5-Live-01", 403);
    await read(context, "/mt5/dealer/fills?mode=live", 403);
  } else if (menu === "hub-currency" || menu === "hub-daily") {
    const options = await read(context, "/reports/scope-options");
    assert.ok(options.length && options.every((o) => Object.keys(o).length === 3));
    await read(context, "/reports/hub-risk/totals-scoped", 403);
  } else if (menu === "hub-open") {
    await read(context, "/analysis/trades?book=open");
    await read(context, "/analysis/trades?book=closed", 403);
    await read(context, "/analysis/trades?book=open&book=closed", 403);
  } else if (menu === "category" || menu === "group-profiles") {
    await only("/settings/profile", "group-profiles");
    await only("/settings/category", "category");
  }
  await only("/reports/trading-accounts?size=1", "accounts");
  await only("/admin/companies");
  await only("/admin/sources/mt5-snapshot/103?mode=live");
  await only("/sources/103/snapshot?mode=live");
  if (menu === "sources") {
    const sources = await read(context, "/sources?mode=live");
    assert.ok(sources.length && sources.every((s) => !("managerEndpoint" in s) && !("serverAddress" in s)));
  }
}

async function checkPage(context, menu, mode) {
  const page = await context.newPage();
  const pending = new Set();
  const unavailable = [];
  const label = mode + "/" + menu;
  let last = Date.now();
  page.on("pageerror", (error) => issues.push(label + " " + error.message));
  page.on("request", (req) => {
    const url = new URL(req.url());
    if (!url.pathname.startsWith("/api/") || url.pathname === "/api/alerts/stream") return;
    pending.add(req);
    last = Date.now();
  });
  const finish = (req) => { if (pending.delete(req)) last = Date.now(); };
  page.on("requestfinished", finish);
  page.on("requestfailed", finish);
  page.on("response", (r) => {
    const path = new URL(r.url()).pathname;
    if (!path.startsWith("/api/")) return;
    totals.checked++;
    // The gateway fixture deliberately has no external MT5 database.
    if (mode === "live" && r.status() === 503) {
      unavailable.push(r.json().then((body) => {
        if (body.code !== "SNAPSHOT_UNCONFIGURED") issues.push(label + " unexpected 503 " + path);
      }).catch(() => issues.push(label + " missing error details " + path)));
    } else if (r.status() >= 400)
      issues.push(label + " HTTP " + r.status() + " " + path);
  });
  try {
    await page.goto(origin + "/?mode=" + mode + "#/" + menu);
    await page.locator('main[data-route="' + menu + '"] h1').first().waitFor({ timeout: 10000 });
    const deadline = Date.now() + 15000;
    while (Date.now() < deadline && (pending.size || Date.now() - last < 240))
      await new Promise((resolve) => setTimeout(resolve, 60));
    if (pending.size) issues.push(label + " pending " + [...pending].map((r) => new URL(r.url()).pathname));
    await Promise.all(unavailable);
    const content = await page.locator("main").innerText();
    if (/没有执行权限|页面不存在|页面加载失败/.test(content)) issues.push(label + " " + content.slice(0, 68));
    const deniedActions = /^(新增公司|新增用户|新增角色|新增数据源|新建规则|编辑限额|新增邮件服务|批量复制规则)$/;
    if (await page.getByRole("button", { name: deniedActions }).count()) issues.push(label + " edit control");
    totals.pages++;
  } catch (error) {
    issues.push(label + " " + error.message.slice(0, 150));
  } finally {
    await page.close();
  }
}

try {
  await submit(admin, "/session/login", "POST", { username: "admin", password: process.env.LEX_ADMIN_PASSWORD });
  const menus = (await read(admin, "/roles/menus")).map((m) => m.key);
  await submit(admin, "/users", "POST", { username, password, role: "GUEST", customAccess: true, menus: ["products"] });
  user = (await read(admin, "/users")).find((u) => u.username === username);
  for (const menu of menus) {
    await submit(admin, "/users/" + user.id + "/access", "PUT", {
      role: "GUEST", enabled: true, customAccess: true, menus: [menu], revision: user.revision,
    });
    user.revision++;
    const context = await browser.newContext({ baseURL: origin, viewport: { width: 1360, height: 920 } });
    try {
      await submit(context, "/session/login", "POST", { username, password });
      const session = await read(context, "/session");
      assert.deepEqual(session.menus, [menu]);
      assert.ok(session.permissions.every((grant) => grant.endsWith("_READ")));
      await checkApi(context, menu);
      if (!menu.startsWith("mt5-")) await checkPage(context, menu, "demo");
      if (menu.startsWith("mt5-") || menu.startsWith("hub-")) await checkPage(context, menu, "live");
    } finally {
      await context.close();
    }
  }
  assert.deepEqual(issues, []);
  console.log("Passed:", menus.length, "single-menu roles,", totals.pages, "screens,", totals.denied,
    "direct access denials,", totals.checked, "browser responses");
} finally {
  if (user) await submit(admin, "/users/" + user.id + "/access", "PUT",
    { role: "GUEST", enabled: false, revision: user.revision });
  await browser.close();
}
