// Compare the deployed UI to the recorded prototype without persisting acceptance edits.
import assert from "node:assert/strict";
import fs from "node:fs";
import { chromium } from "playwright";

const origin = new URL(process.argv[2]).origin;
const reference = (name) =>
  JSON.parse(
    fs.readFileSync(
      new URL("../reference/live-audit/" + name, import.meta.url),
      "utf8",
    ),
  );
const original = reference("api.json")["/api/rule/schemas"];
const captures = reference("rule-save-payloads.json");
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
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(origin);
  await page.getByLabel("用户名").fill(process.env.LEX_ADMIN_USER || "admin");
  await page
    .getByLabel("密码", { exact: true })
    .fill(process.env.LEX_ADMIN_PASSWORD);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await page.locator(".workspace-mode").first().waitFor();
  async function get(path, mode) {
    const url = new URL("/api" + path, origin);
    url.searchParams.set("mode", mode);
    const res = await page.request.get(url.href);
    assert.equal(res.status(), 200, url.pathname);
    return res.json();
  }
  const schemas = await get("/rules/schemas", "demo");
  assert.equal(schemas.length, original.length);
  assert.ok(!JSON.stringify(schemas).includes("MT4"));
  // The schema parity suite compares every field, including MT5-specific copy edits.

  const directory = reference("api.json");
  for (const source of [2]) {
    const options = await get("/rules/scope-options?source=" + source, "demo");
    assert.deepEqual(
      options.groups,
      directory["/api/product/groups?dataSourceId=" + source].rows,
    );
    assert.deepEqual(
      options.currencies,
      directory["/api/product/currencies?dataSourceId=" + source].rows,
    );
    assert.equal(
      options.symbols.length,
      directory["/api/product/tree?dataSourceId=" + source].symbolCount,
    );
  }
  let submitted;
  await page.route("**/api/rules?*", async (route) => {
    if (route.request().method() !== "POST") return route.continue();
    submitted = route.request().postDataJSON();
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: '{"id":1,"revision":1}',
    });
  });
  for (const [mode, lang] of [
    ["demo", "en"],
    ["live", "zh"],
  ]) {
    await page.evaluate(
      (value) => localStorage.setItem("lex:language", value),
      lang,
    );
    await page.goto(origin + "/?mode=" + mode + "#/rules?type=1");
    const records = await get("/rules", mode);
    for (const schema of original) {
      const hash = "#/rules?type=" + schema.type;
      await page.evaluate((v) => (location.hash = v), hash);
      await page
        .getByRole("heading", {
          level: 1,
          name: lang === "en" ? schema.nameEn : schema.nameZh,
          exact: true,
        })
        .waitFor();
      const links = page.locator("aside .rule-families nav a");
      assert.equal(await links.count(), original.length);
      assert.equal(
        await page.locator("aside .rule-families button").count(),
        0,
      );
      const count = records.filter((r) => r.type === schema.type).length;
      await page
        .locator("aside .rule-families a[aria-current=page] small")
        .waitFor();
      assert.equal(
        await page
          .locator("aside .rule-families a[aria-current=page] small")
          .textContent(),
        String(count),
      );
      const card = page.locator(".rule-card").first();
      if (count) {
        await card.waitFor();
        assert.equal(
          await page.locator(".rule-card").count(),
          Math.min(10, count),
        );
        assert.ok(
          (await card.locator(".rule-meaning").innerText()).length > 12,
        );
      }
      const alerts = await get(
        "/alerts?status=&ruleType=" + schema.type + "&page=1&size=8",
        mode,
      );
      await page.waitForFunction(
        (n) =>
          document.querySelectorAll(".rule-recent tbody tr[data-row-key]")
            .length === n,
        alerts.rows.length,
      );
      if (alerts.rows.length)
        assert.ok(
          (
            await page
              .locator(".rule-recent tbody a")
              .first()
              .getAttribute("href")
          ).includes("ruleType=" + schema.type),
        );
      await page
        .getByRole("button", {
          name:
            lang === "en" ? /^(New rule|Add rule|Create rule)$/i : "新建规则",
        })
        .click();
      const editor = page.getByRole("dialog");
      assert.equal(
        await editor.locator(".rule-scope-input").count(),
        schema.scopeDimensions.length,
        schema.slug,
      );
      for (const f of schema.fields)
        await editor
          .locator('[id="params_' + f.key + '"]')
          .first()
          .waitFor({ state: "attached" });
      if (mode === "demo" && schema.type === 1) {
        const symbols = editor
          .locator(".rule-scope-input")
          .filter({ has: page.locator("#scopeSymbols") });
        const search = symbols.getByRole("textbox", {
          name: "Search categories and names",
        });
        await search.fill("Forex");
        await symbols
          .getByRole("checkbox", { name: "Add as exclusion" })
          .check();
        await symbols.locator("summary").click();
        const firstBranch = symbols
          .locator(".ant-tree-treenode")
          .filter({ hasText: "Forex" })
          .first();
        await firstBranch.locator(".ant-tree-checkbox").click();
        const tags = symbols.locator(".ant-select-selection-item-content");
        assert.ok((await tags.count()) > 1);
        assert.ok(
          (await tags.allTextContents()).every((s) => s.startsWith("!")),
        );
        await symbols
          .getByRole("button", { name: "Clear matching results" })
          .click();
        assert.equal(await tags.count(), 0);
        await search.fill("EURUSD");
        await symbols
          .getByRole("button", { name: /Select matching results/ })
          .click();
        assert.ok((await tags.allTextContents()).includes("!EURUSD"));
        await symbols
          .getByRole("button", { name: "Clear matching results" })
          .click();
      }
      if (mode === "live") {
        await editor.locator(".ant-modal-close").click();
        continue;
      }
      const expected = structuredClone(
        captures.find((c) => c.slug === schema.slug).requests[0].body,
      );
      if (schema.slug === "synthetic-arbitrage") {
        // The captured empty set is the initial value. The engine requires a tradable set on save.
        assert.equal(
          await editor.locator("#params_symbolSets").inputValue(),
          "",
        );
        const set = "XAUUSD+XAUEUR+EURUSD";
        await editor.locator("#params_symbolSets").fill(set);
        await editor.locator("#params_symbolSets").press("Enter");
        expected.params.symbolSets = [set];
      }
      submitted = undefined;
      await editor.getByRole("button", { name: /save rule/i }).click();
      await editor.waitFor({ state: "hidden", timeout: 6500 });
      assert.ok(submitted, schema.slug);
      assert.equal(submitted.enabled, false);
      delete submitted.enabled;
      for (const k of Object.keys(submitted.params))
        if (submitted.params[k] === null && !(k in expected.params))
          delete submitted.params[k];
      assert.deepEqual(submitted, expected, schema.slug);
    }
    console.log(
      mode,
      records.length,
      "rules checked in",
      original.length,
      "families",
    );
  }
  assert.deepEqual(errors, []);
} finally {
  await browser.close();
}
