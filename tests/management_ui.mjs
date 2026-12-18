import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright";

const origin = new URL(process.argv[2]).origin;
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(new URL(origin).hostname));
const suffix = randomBytes(4).toString("hex");
const chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const browser = await chromium.launch({
  executablePath: process.env.CHROME_EXECUTABLE || (fs.existsSync(chrome) ? chrome : undefined),
});
const page = await browser.newPage({ viewport: { width: 1440, height: 950 } });
const errors = [];
page.setDefaultTimeout(12000);
page.on("pageerror", (error) => errors.push(error.message));
page.on("response", (response) => {
  const url = new URL(response.url());
  if (response.status() >= 400 && url.pathname.startsWith("/api/") && url.pathname !== "/api/session")
    errors.push(response.status() + " " + url.pathname);
});
const button = (root, name) => root.getByRole("button", { name, exact: typeof name === "string" });
const dialog = page.getByRole("dialog");
const save = (root) => button(root, /^保\s*存$/);
const row = (text) => page.locator("tbody tr").filter({ hasText: text }).first();
async function capture(label) {
  const folder = process.env.LEX_UI_CAPTURE_DIR;
  if (await dialog.isVisible()) {
    await page.waitForFunction(() => {
      const modal = document.querySelector(".ant-modal");
      return modal && getComputedStyle(modal).opacity === "1" &&
        getComputedStyle(modal).transform === "none";
    });
    await page.waitForFunction(() => [...document.querySelectorAll(".ant-modal .metric")]
      .every((el) => el.scrollWidth <= el.clientWidth + 1));
  }
  if (folder) {
    fs.mkdirSync(folder, { recursive: true });
    await page.screenshot({ path: path.join(folder, label + ".png"), animations: "disabled" });
  }
}
async function go(route, mode = "demo") {
  await page.goto(origin + "/?mode=" + mode + "#/" + route);
  await page.locator('main[data-route="' + route + '"] h1').first().waitFor();
}
async function saved(click, method, pattern) {
  const pending = page.waitForResponse((r) => r.request().method() === method
    && pattern.test(new URL(r.url()).pathname));
  await click.click();
  const response = await pending;
  assert.equal(response.status(), 200, response.url());
  await response.finished();
  return response;
}
async function fits() {
  await page.waitForFunction(() => document.documentElement.scrollWidth <= innerWidth + 1);
}
async function login(username, password) {
  await page.goto(origin + "/?mode=demo#/settings");
  await page.getByLabel("用户名").fill(username);
  await page.getByLabel("密码", { exact: true }).fill(password);
  await button(page, "登录").click();
}
try {
  await login("admin", process.env.LEX_ADMIN_PASSWORD);
  await button(page, "新增公司").click();
  await dialog.getByLabel("公司代码").fill("QA_" + suffix);
  await dialog.getByLabel("公司名称").fill("Company " + suffix);
  await saved(save(dialog), "POST", /\/admin\/companies$/);
  await dialog.waitFor({ state: "hidden" });
  await page.getByPlaceholder("公司代码或名称").fill(suffix);
  await button(row(suffix), /编\s*辑/).click();
  await dialog.getByLabel("公司名称").fill("Updated " + suffix);
  await dialog.getByRole("spinbutton").fill("2");
  await saved(save(dialog), "PUT", /\/admin\/companies\/\d+$/);
  await row("Updated " + suffix).getByText("MT5 2", { exact: true }).waitFor();
  console.log("Passed: company creation, filtering and quota update");
  await go("sources", "live");
  await button(page, "新增数据源").click();
  await dialog.getByLabel("数据源名称").fill("Source " + suffix);
  const response = await saved(save(dialog), "POST", /\/admin\/sources$/);
  const source = (await response.json()).id;
  const sourceRow = row(suffix);
  await button(sourceRow, /编\s*辑/).click();
  assert.equal(await dialog.locator("input[readonly]").inputValue(),
    "POST " + origin + "/api/sources/" + source + "/events?mode=live");
  await dialog.getByLabel("数据源名称").fill("Edited " + suffix);
  const endpoint = new RegExp("/admin/sources/" + source + "$");
  await saved(dialog.locator(".ant-modal-footer .ant-btn-primary"), "PUT", endpoint);
  await sourceRow.getByText("Edited " + suffix, { exact: true }).waitFor();
  for (const operation of [/停\s*用/, /启\s*用/, /停\s*用/]) {
    await button(sourceRow, operation).click();
    await saved(page.locator(".ant-popconfirm:visible .ant-btn-primary"), "PUT", endpoint);
    await page.locator(".ant-popconfirm:visible").waitFor({ state: "hidden" });
  }
  await button(sourceRow, /启\s*用/).waitFor();
  console.log("Passed: Live event source creation, address, editing, stop and resume");
  for (const [route, book] of [["hub-open", "open"], ["hub-report", "closed"]]) {
    await go(route);
    const request = page.waitForResponse((r) => {
      const url = new URL(r.url());
      return url.pathname === "/api/analysis/trades" && url.searchParams.get("book") === book;
    });
    await button(page, "交易统计").click();
    const result = await (await request).json();
    assert.ok(result.totals.trades > 0);
    await dialog.getByText(result.totals.trades.toLocaleString("en-US"), { exact: true }).first().waitFor();
    await dialog.getByLabel("账号", { exact: true }).fill("9999999999999");
    await button(dialog, /^计\s*算$/).click();
    await dialog.locator(".ant-statistic-content-value").first().getByText("0", { exact: true }).waitFor();
    await dialog.locator(".ant-modal-close").click();
    await dialog.waitFor({ state: "hidden" });
  }
  console.log("Passed: trade statistics entry points, query scope and empty filters");
  await go("hub-symrisk");
  await button(page, "敞口限额").click();
  const limits = page.getByRole("dialog", { name: "敞口限额", exact: true });
  const editLimit = button(limits, "编辑限额").first();
  await editLimit.click();
  const editor = page.getByRole("dialog", { name: /编辑限额/ });
  const initial = await editor.getByRole("spinbutton").inputValue();
  await editor.getByRole("spinbutton").fill("1");
  const put = await saved(save(editor), "PUT", /\/exposure-limits\//);
  await editor.waitFor({ state: "hidden" });
  const core = decodeURIComponent(new URL(put.url()).pathname.split("/").pop());
  const edited = limits.locator("tr").filter({ has: page.getByText(core, { exact: true }) }).first();
  await edited.getByText("已超限").waitFor();
  await button(edited, "编辑限额").click();
  assert.equal(Number(await editor.getByRole("spinbutton").inputValue()), 1);
  await editor.getByRole("spinbutton").fill(initial);
  await saved(save(editor), "PUT", /\/exposure-limits\//);
  await editor.waitFor({ state: "hidden" });
  await limits.locator(".ant-modal-close").click();
  await page.getByRole("button", { name: /方案.*▾/ }).first().click();
  await page.getByRole("link", { name: "账户组筛选方案" }).click();
  await page.getByRole("heading", { name: "账户组筛选方案" }).waitFor();
  console.log("Passed: exposure override, breach state, reset and group profile navigation");
  await page.setViewportSize({ width: 375, height: 812 });
  await go("settings");
  await button(page, "新增公司").click();
  await dialog.getByLabel("公司名称").waitFor();
  await fits();
  await capture("company-mobile");
  await dialog.locator(".ant-modal-close").click();
  await go("sources", "live");
  await button(page, "新增数据源").click();
  await dialog.getByLabel("数据源名称").waitFor();
  await fits();
  await capture("source-mobile");
  await dialog.locator(".ant-modal-close").click();
  await go("hub-open");
  await button(page, "交易统计").click();
  await dialog.locator(".ant-statistic-content-value").first().waitFor();
  await fits();
  await capture("analysis-mobile");
  assert.deepEqual(errors, []);
  console.log("Passed: mobile company, source and trade statistics dialogs without API or script errors");
} catch (error) {
  console.error("Failed at", page.url(), errors);
  await capture("management-error");
  throw error;
} finally {
  await browser.close();
}
