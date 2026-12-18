import assert from "node:assert/strict";

export async function verifyTradingCenter(page, origin, capture) {
  const open = (route) => page.goto(origin + "/?mode=demo#/" + route);
  const item = (id) => page.locator(`main [gs-id="${id}"]`);
  await open("hub-risk");
  const cards = page.locator(".risk-indicators");
  await cards.last().waitFor();
  await page.locator(".risk-indicator strong").filter({ hasText: "$39.50M" }).first().waitFor();
  assert.deepEqual(
    await page.locator("main .report-layout h2.panel-handle").evaluateAll((titles) =>
      titles.filter((title) => !title.querySelector(".report-panel-icon svg")?.getBoundingClientRect().width).map((title) => title.textContent),
    ),
    [],
    "Every risk panel heading should display an icon",
  );
  assert.deepEqual(
    await cards.evaluateAll((groups) => groups.map((el) => el.children.length)),
    [3, 2, 5, 8],
  );
  assert.equal(await cards.locator(".metric-meter").count(), 2);
  assert.equal(await cards.locator("svg rect").count(), 32);
  const bookCards = item("book-volume").locator(".book-turnover-card");
  await bookCards.first().getByText("$4.97M", { exact: true }).waitFor();
  assert.equal(
    await bookCards.locator("[role=listitem][data-amount]").count(),
    16,
  );
  assert.deepEqual(await bookCards.locator("small").allTextContents(), [
    "占今日成交额 20.7%",
    "占今日成交额 79.3%",
  ]);
  const scope = new URLSearchParams({
    mode: "demo",
    scope: '["","",""]',
    size: "200",
  });
  const response = await page.request.get(
    origin + "/api/reports/hub-risk/exposure-scoped?" + scope,
  );
  assert.ok(response.ok());
  const { rows } = await response.json();
  const expected = rows
    .map((r) => [r.symbol, r.tradeVolumeUsd])
    .sort(([a, va], [b, vb]) => vb - va || a.localeCompare(b))
    .slice(0, 20);
  await item("turnover").locator("canvas").waitFor();
  const ranks = item("turnover").locator("li");
  await ranks.first().waitFor();
  assert.deepEqual(
    await ranks.evaluateAll((items) =>
      items.map((el) => [
        el.firstElementChild.textContent,
        Number(el.querySelector("data").value),
      ]),
    ),
    expected,
  );
  const servers = item("servers").locator("article");
  await servers.getByText("900 / 1,622", { exact: true }).waitFor();
  await servers.getByText("500 / 969", { exact: true }).waitFor();
  for (const [name, value] of [
    ["服务器", "MT5-Live-01"],
    ["账户组", "real\\AUD\\A"],
  ]) {
    const select = page.getByRole("combobox", { name, exact: true });
    await select.fill(value);
    await page
      .locator(".ant-select-dropdown:visible .ant-select-item-option-active")
      .getByText(value, { exact: true })
      .waitFor();
    await select.press("Enter");
    if (name === "服务器") {
      await page.waitForFunction(
        () =>
          document.querySelectorAll(".risk-server-cards article").length === 1,
      );
    }
  }
  await servers.getByText("53 / 106", { exact: true }).waitFor();
  assert.equal(await servers.count(), 1);
  await page.getByRole("button", { name: /^重\s*置$/ }).click();
  await servers.getByText("900 / 1,622", { exact: true }).waitFor();
  const exceptions = item("exceptions").locator(".exception-cards > div");
  await exceptions.first().waitFor();
  assert.equal(await exceptions.count(), 4);
  assert.ok(
    (await exceptions.locator("small").allTextContents()).every(Boolean),
  );
  await page
    .getByText("LP 盈亏：今日未结，今天没有点。", { exact: true })
    .waitFor();
  for (const days of [14, 30, 7]) {
    await item("trend").locator(".ant-select-selector").click();
    await page
      .locator(".ant-select-dropdown:visible .ant-select-item-option")
      .getByText(days + "D", { exact: true })
      .click();
    await item("trend")
      .getByText("（近 " + days + " 天）", { exact: true })
      .waitFor();
  }
  const history = await (
    await page.request.get(
      origin +
        "/api/reports/hub-risk/history-scoped?" +
        new URLSearchParams({ mode: "demo", scope: '["","",""]', size: "200" }),
    )
  ).json();
  assert.equal(history.rows.length, 30);
  assert.ok(
    history.rows.every(
      (row) => Number.isFinite(row.settledLp) && row.date < row.snapshotDay,
    ),
  );
  const currency = item("currency").locator(".exposure-ranks a").first();
  const target = await currency.getAttribute("href");
  await currency.click();
  await page.waitForFunction((hash) => location.hash === hash, target);
  await item("table").locator("tr[data-row-key]").first().waitFor();
  assert.equal(await item("table").locator("tr[data-row-key]").count(), 1);
  assert.equal(
    await item("table").locator("tr[data-row-key] td").first().innerText(),
    new URLSearchParams(target.split("?")[1]).get("currency"),
  );
  await page.goBack();
  await item("liquidity").getByRole("link", { name: "流动性提供商 →" }).click();
  await page.locator('main[data-route="liquidity"] h1').waitFor();
  await page.goBack();
  await item("exposure")
    .locator("button.ant-table-row-expand-icon")
    .first()
    .click();
  await item("exposure")
    .locator("tr.ant-table-expanded-row tbody tr[data-row-key]")
    .first()
    .waitFor();

  await open("hub-balance");
  const account = item("table").locator('a[href^="#/hub-account?"]').first();
  await account.waitFor();
  assert.equal(
    await item("table")
      .getByRole("button", { name: "明细", exact: true })
      .count(),
    0,
  );
  const accountLink = new URLSearchParams(
    (await account.getAttribute("href")).split("?")[1],
  );
  await account.click();
  await page
    .locator('main[data-route="hub-account"] tr[data-row-key]')
    .first()
    .waitFor();
  const customer = page.locator("main tr[data-row-key]").first();
  await customer.getByText(accountLink.get("login"), { exact: true }).waitFor();
  await customer
    .getByText(accountLink.get("server"), { exact: true })
    .waitFor();
  await customer.locator("button.ant-table-row-expand-icon").click();
  const ledger = page.locator("main tr.ant-table-expanded-row").first();
  await ledger.getByRole("tab", { name: "出入金", exact: true }).click();
  const download = new URL(
    await ledger.getByRole("link", { name: "导出 CSV" }).getAttribute("href"),
    origin,
  );
  assert.equal(download.searchParams.get("server"), accountLink.get("server"));
  assert.equal(download.searchParams.get("login"), accountLink.get("login"));
  await page.goBack();
  await account.waitFor();

  for (const [route, panel] of [
    ["hub-nop", "table"],
    ["hub-open", "aggregate"],
  ]) {
    await open(route);
    const grid = item(panel);
    const row = grid.locator("tr.ant-table-row-level-0").first();
    await row.waitFor();
    const symbol = await row.getAttribute("data-row-key");
    await row.locator("td").nth(1).click();
    const detail = grid.locator("tr.ant-table-expanded-row");
    await detail
      .getByRole("heading", { name: "账户明细 · " + symbol })
      .waitFor();
    await detail.locator("tbody tr[data-row-key]").last().waitFor();
    assert.equal(await page.locator(".ant-drawer-open").count(), 0);
    await row.locator("button.ant-table-row-expand-icon").click();
    await detail.waitFor({ state: "hidden" });
  }

  // Persisted three-row cards formerly cut off the KPI values when text wrapped.
  await page.evaluate(() => {
    for (const name of ["demo-nop", "hub-symrisk-overview"]) {
      localStorage.setItem(
        "lex:layout:v1:" + name,
        JSON.stringify([{ id: "kpi", x: 0, y: 0, w: 12, h: 3 }]),
      );
    }
  });
  for (const width of [1440, 1024, 768, 375]) {
    await page.setViewportSize({ width, height: 900 });
    if (width === 1440 || width === 375) {
      await open("hub-abadmin");
      await page.getByRole("tab", { name: "对账", exact: true }).click();
      assert.equal(
        await page
          .getByRole("tab", { name: "对账", exact: true })
          .getAttribute("aria-selected"),
        "true",
      );
      assert.equal(
        await page.getByText("报表下钻", { exact: true }).count(),
        0,
      );
    }
    for (const route of ["hub-risk", "hub-nop", "hub-symrisk"]) {
      await open(route);
      const metrics = page.locator(
        ".report-summary-content strong, .report-summary-content .dealer-kpis b",
      );
      await metrics.first().waitFor();
      await page.waitForFunction(
        () => {
          const items = [
            ...document.querySelectorAll(".report-summary-content"),
          ];
          return (
            items.length &&
            items.every((content) => {
              const section = content.parentElement;
              const bounds = section.getBoundingClientRect();
              return (
                bounds.width > 0 &&
                section.clientHeight >= section.scrollHeight - 1 &&
                [...content.querySelectorAll("strong, b")].every((el) => {
                  const r = el.getBoundingClientRect();
                  return (
                    r.right <= bounds.right + 1 && r.bottom <= bounds.bottom + 1
                  );
                })
              );
            }) &&
            document.documentElement.scrollWidth <= innerWidth + 1
          );
        },
        undefined,
        { timeout: 8000 },
      );
      if (route === "hub-risk" && (width === 1440 || width === 375)) {
        await page.locator(".risk-indicator strong").filter({ hasText: "$39.50M" }).first().waitFor();
        await capture(page, "trading-risk-" + width);
      }
    }
  }
  await page.setViewportSize({ width: 1440, height: 1000 });
  console.log(
    "Passed: 18 risk cards, exposure and LP page links, exact balance account/server, NOP and position expansion, small saved layouts at 1440/1024/768/375.",
  );
}
