import assert from "node:assert/strict";
import fs from "node:fs";
import { chromium } from "playwright";

const input = JSON.parse(fs.readFileSync(0, "utf8"));
const origin = new URL(input.base).origin;
const endpoint = input.endpoint || "https://api.chenwei1996.com";
const chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const browser = await chromium.launch({
  executablePath: fs.existsSync(chrome) ? chrome : undefined,
});
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const errors = [];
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
  const probed = page.waitForResponse((response) => new URL(response.url()).pathname.endsWith("/manager-api/test"));
  await dialog.getByRole("button", { name: "测试连接", exact: true }).click();
  const response = await probed;
  assert.equal(response.status(), 200);
  const identity = await response.json();
  assert.ok(identity.serverName);
  await dialog.getByText("服务器名称: " + identity.serverName, { exact: true }).waitFor();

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
    if (existing) await page.getByRole("button", { name: existing.name, exact: true }).click();
  }
  assert.ok(id, "No Manager source registered; pass --register to create it");
  await page.waitForFunction(async (sourceId) => {
    const sources = await (await fetch("/api/sources?mode=live")).json();
    const source = sources.find((item) => item.id === sourceId);
    if (!source?.lastSuccessAt || source.lastError || source.streamState !== "STREAMING") return false;
    const [snapshot, accounts, catalog] = await Promise.all([
      fetch(`/api/sources/${sourceId}/snapshot?mode=live&size=1`).then((response) => response.json()),
      fetch(`/api/reports/trading-accounts?mode=live&source=${sourceId}&size=1`).then((response) => response.json()),
      fetch(`/api/reports/products/${sourceId}/directory?mode=live`).then((response) => response.json()),
    ]);
    return accounts.total > 0 && snapshot.total >= accounts.total && catalog.products?.length > 0;
  }, id, { timeout: 90000, polling: 2000 });
  const result = await page.evaluate(async (sourceId) => {
    const sources = await (await fetch("/api/sources?mode=live")).json();
    const source = sources.find((item) => item.id === sourceId);
    const snapshot = await (await fetch(`/api/sources/${sourceId}/snapshot?mode=live&size=1`)).json();
    const accounts = await (await fetch(`/api/reports/trading-accounts?mode=live&source=${sourceId}&size=1`)).json();
    const catalog = await (await fetch(`/api/reports/products/${sourceId}/directory?mode=live`)).json();
    return { source, inventory: snapshot.total, accounts: accounts.total, products: catalog.products.length, sources };
  }, id);
  assert.equal(result.source.serverName, identity.serverName);
  assert.ok(result.accounts > 0 && result.inventory >= result.accounts && result.products > 0);
  for (const old of original.filter((source) => source.intake !== "mt5-manager"))
    assert.equal(result.sources.find((source) => source.id === old.id)?.name, old.name);
  assert.deepEqual(errors, []);
  console.log(JSON.stringify({ sourceId: id, serverName: identity.serverName,
    accounts: result.accounts, inventory: result.inventory, products: result.products,
    streamState: result.source.streamState, accountMenuShortcutsRemoved: true }));
} finally {
  await browser.close();
}
