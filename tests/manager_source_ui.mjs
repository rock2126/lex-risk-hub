import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright";
import { verifyLiveWorkspace } from "./live_workspace_ui.mjs";

const input = JSON.parse(fs.readFileSync(0, "utf8"));
const origin = new URL(input.base).origin;
const endpoint = input.endpoint;
assert.ok(endpoint, "Supply the Manager test endpoint explicitly");
const chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const browser = await chromium.launch({
  executablePath: process.env.CHROME_EXECUTABLE || (fs.existsSync(chrome) ? chrome : undefined),
});
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  if (input.serveDist) {
    // Run the built console against the disposable Java listener, without a second gateway.
    assert.equal(new URL(origin).hostname, "127.0.0.1");
    const root = path.resolve("frontend/dist");
    await page.route(origin + "/**", async (route) => {
      const url = new URL(route.request().url());
      if (url.pathname.startsWith("/api/")) return route.continue();
      const file = path.resolve(root, url.pathname === "/" ? "index.html" : "." + url.pathname);
      if (!file.startsWith(root + path.sep) || !fs.existsSync(file)) return route.fulfill({ status: 404 });
      return route.fulfill({ path: file });
    });
  }
  const errors = [];
  const observations = [];
  if (input.serveDist) page.on("response", (res) => {
    const path = new URL(res.url()).pathname;
    if (path.startsWith("/api/")) observations.push([res.request().method(), path, res.status()]);
  });
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(origin + "/?mode=live#/sources");
  await page.getByLabel("用户名").fill(input.username);
  await page.getByLabel("密码", { exact: true }).fill(input.password);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await page.getByRole("heading", { name: "实时数据源", exact: true }).waitFor();

  await page.locator(".account-name").click();
  const menu = page.locator(".ant-dropdown:visible");
  await menu.getByText("个人资料", { exact: true }).waitFor();
  const menuText = await menu.innerText();
  for (const removed of ["流动性提供商", "当前挂单", "成交明细"])
    assert.ok(!menuText.includes(removed), removed + " remains in account menu");
  await page.getByRole("heading", { name: "实时数据源" }).click();

  const original = await page.evaluate(async () => (await fetch("/api/sources?mode=live")).json());
  const existing = original.find((source) => source.intake === "mt5-manager" && source.managerEndpoint === endpoint);
  await page.getByRole("button", { name: "新增数据源", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.locator(".ant-form-item").filter({ hasText: "接入方式" }).locator(".ant-select").click();
  await page.getByText("MT5 Manager API", { exact: true }).last().click();
  await dialog.getByLabel("Manager API 地址").fill(endpoint);
  if (input.token) await dialog.getByLabel("内部访问令牌（可选）").fill(input.token);
  const probed = page.waitForResponse((response) => new URL(response.url()).pathname.endsWith("/manager-api/test"));
  await dialog.getByRole("button", { name: "测试连接", exact: true }).click();
  const response = await probed;
  assert.equal(response.status(), 200);
  const identity = await response.json();
  assert.ok(identity.serverName);
  await dialog.getByText(identity.serverName + " · " + identity.serverAddress, { exact: true }).waitFor();

  let id = existing?.id;
  if (!existing && process.argv.includes("--register")) {
    const saved = page.waitForResponse((response) => new URL(response.url()).pathname === "/api/admin/sources/manager-api",
      { timeout: 10000 }).catch(() => null);
    await dialog.getByRole("button", { name: /保\s*存/ }).click();
    const created = await saved;
    assert.ok(created, "Source save did not submit: " + JSON.stringify({
      errors: await dialog.locator(".ant-form-item-explain-error,.ant-alert-error").allTextContents(),
      fields: await dialog.locator("input:not([type=password])").evaluateAll((inputs) =>
        inputs.map((node) => ({ id: node.id, value: node.value, disabled: node.disabled }))),
    }));
    assert.equal(created.status(), 200);
    id = (await created.json()).id;
    await dialog.waitFor({ state: "hidden" });
  } else {
    await dialog.locator(".ant-modal-close").click();
    if (existing) await page.locator("tbody tr").filter({ hasText: existing.name }).first().waitFor();
  }
  assert.ok(id, "No Manager source registered; pass --register to create it");
  let result;
  const deadline = Date.now() + 60000;
  while (Date.now() < deadline) {
    result = await page.evaluate(async (sourceId) => {
      const read = async (target) => {
        const response = await fetch("/api" + target);
        if (!response.ok) throw new Error(target + " HTTP " + response.status);
        return response.json();
      };
      const sources = await read("/sources?mode=live");
      const source = sources.find((item) => item.id === sourceId);
      if (!source?.lastSuccessAt || source.lastError || source.streamState !== "STREAMING")
        return { source };
      const [snapshot, accounts, catalog] = await Promise.all([
        read(`/sources/${sourceId}/snapshot?mode=live&size=1`),
        read(`/reports/trading-accounts?mode=live&source=${sourceId}&size=1`),
        read(`/reports/products/${sourceId}/directory?mode=live`),
      ]);
      return { source, inventory: snapshot.total, accounts: accounts.total, products: catalog.products.length, sources };
    }, id);
    if (result.accounts > 0 && result.inventory >= result.accounts && result.products > 0) break;
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  assert.ok(result?.source?.lastSuccessAt && !result.source.lastError, result?.source?.lastError);
  assert.equal(result.source.streamState, "STREAMING");
  assert.equal(result.source.serverName, identity.serverName);
  assert.ok(result.accounts > 0 && result.inventory >= result.accounts && result.products > 0,
    `accounts=${result.accounts} inventory=${result.inventory} products=${result.products}`);
  for (const old of original.filter((source) => source.intake !== "mt5-manager"))
    assert.equal(result.sources.find((source) => source.id === old.id)?.name, old.name);
  const live = input.serveDist ? await verifyLiveWorkspace(page, origin, { fixture: true }) : undefined;
  assert.deepEqual(errors, []);
  console.log(JSON.stringify({ sourceId: id, serverName: identity.serverName,
    ...(input.serveDist ? { live, observations } : {}),
    accounts: result.accounts, inventory: result.inventory, products: result.products,
    streamState: result.source.streamState, accountMenuShortcutsRemoved: true }));
} finally {
  await browser.close();
}
