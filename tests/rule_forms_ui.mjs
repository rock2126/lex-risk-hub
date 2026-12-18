// Use real saves and reads on the generated validation stack. All test rules stay disabled.
import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import fs from "node:fs";
import { chromium } from "playwright";

const origin = new URL(process.argv[2]).origin;
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(new URL(origin).hostname));
const chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const browser = await chromium.launch({
  executablePath: process.env.CHROME_EXECUTABLE || (fs.existsSync(chrome) ? chrome : undefined),
});
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
const errors = [];
page.on("pageerror", (error) => errors.push(error.message));
page.on("response", (response) => {
  const url = new URL(response.url());
  if (response.status() >= 400 && url.pathname.startsWith("/api/") && url.pathname !== "/api/session")
    errors.push(response.status() + " " + url.pathname);
});
page.setDefaultTimeout(14000);
async function api(path) {
  const result = await page.request.get(origin + "/api" + path);
  assert.ok(result.ok(), path + " " + result.status());
  return result.json();
}
const editor = page.getByRole("dialog");
let current;
try {
  await page.goto(origin + "/?mode=demo#/rules?type=1");
  await page.getByLabel("用户名").fill("admin");
  await page.getByLabel("密码", { exact: true }).fill(process.env.LEX_ADMIN_PASSWORD);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await page.locator("aside .rule-families a").first().waitFor();
  for (const [mode, lang, count] of [["demo", "en", 34], ["live", "zh", 35]]) {
    await page.evaluate((lang) => localStorage.setItem("lex:language", lang), lang);
    await page.goto(origin + "/?mode=" + mode + "#/rules?type=1");
    await page.reload();
    const schemas = await api("/rules/schemas?mode=" + mode);
    assert.equal(schemas.length, count);
    const select = page.locator("aside .rule-families nav a");
    await select.first().waitFor();
    assert.equal(await select.count(), count);
    const csrf = await api("/session/csrf?mode=" + mode);
    let fieldCount = 0;
    for (const schema of schemas) {
      current = mode + "/" + schema.slug;
      const suffix = "?mode=" + mode;
      const ruleName = "QA-" + randomBytes(6).toString("hex");
      const translated = lang === "en" ? schema.nameEn : schema.nameZh;
      await page.locator('aside .rule-families nav a[href="#/rules?type=' + schema.type + '"]').click();
      await page.getByRole("heading", { level: 1, name: translated, exact: true }).waitFor();
      await page.locator('.rule-recent a[href*="ruleType=' + schema.type + '"]').first().waitFor();
      await page.getByRole("button", { name: lang === "en" ? "New rule" : "新建规则", exact: true }).click();
      await editor.locator("#name").waitFor();
      assert.equal(await editor.locator("#name").inputValue(), translated, current);
      await editor.locator("#name").fill(ruleName);
      assert.ok((await editor.locator(".rule-meaning").innerText()).length > 12, current);
      assert.equal(await editor.locator(".rule-scope-input").count(), schema.scopeDimensions.length, current);
      for (const field of schema.fields) {
        assert.equal(await editor.locator('[id="params_' + field.key + '"]').count(), 1, current + "/" + field.key);
        fieldCount++;
      }
      if (schema.slug === "synthetic-arbitrage") {
        const input = editor.locator("#params_symbolSets");
        await input.fill("XAUUSD+XAUEUR+EURUSD");
        await input.press("Enter");
        await input.press("Escape");
      }
      const pending = page.waitForResponse((r) => r.request().method() === "POST"
        && new URL(r.url()).pathname === "/api/rules");
      await editor.getByRole("button", { name: lang === "en" ? "Save rule" : "保存规则", exact: true }).click();
      const response = await pending;
      assert.equal(response.status(), 200, current + " " + (await response.text()).slice(0, 180));
      const created = await response.json();
      try {
        await editor.waitFor({ state: "hidden" });
        const rows = await api("/rules" + suffix + "&type=" + schema.type);
        const saved = rows.find((r) => r.id === created.id);
        assert.equal(saved.name, ruleName);
        assert.equal(saved.type, schema.type);
        assert.equal(saved.enabled, false);
        assert.ok(saved.revision === 1 && saved.dataSourceId > 0);
        if (schema.slug === "synthetic-arbitrage")
          assert.deepEqual(saved.params.symbolSets, ["XAUUSD+XAUEUR+EURUSD"]);
        for (const field of schema.fields) {
          const value = field.format === "hubCoreSuffixes" && mode === "demo"
            ? ["b", "j", "m", "n", "r"] : field.default;
          if (value !== null && value !== undefined && field.key !== "symbolSets")
            assert.deepEqual(saved.params[field.key], value, current + "/" + field.key);
        }
        if (mode === "live" && [6, 11, 80].includes(schema.type)) {
          assert.ok(saved.unavailableReason, current);
          const card = page.locator(".rule-card").filter({ hasText: ruleName });
          await card.getByText(saved.unavailableReason, { exact: false }).waitFor();
          assert.ok(await card.getByRole("button", { name: /^启\s*用$/ }).isDisabled());
        }
      } finally {
        const deleted = await page.request.delete(origin + "/api/rules/" + created.id + suffix + "&revision=1",
          { headers: { [csrf.header]: csrf.token } });
        assert.equal(deleted.status(), 200);
      }
    }
    console.log("Passed:", mode, lang, schemas.length, "rule families,", fieldCount, "parameter controls, saves, readbacks and deletes");
  }
  assert.deepEqual(errors, []);
} catch (error) {
  console.error("Rule form failed", current, errors,
    await editor.locator(".ant-alert-error,.ant-form-item-explain-error").allTextContents());
  throw error;
} finally {
  await browser.close();
}
