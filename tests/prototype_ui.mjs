import { verifyTradingCenter } from "./trading_center_ui.mjs";
import { verifyBalance } from "./balance_ui.mjs";
import { verifySymbolCategories } from "./symbol_categories_ui.mjs";
import { verifyDirectories } from "./directories_ui.mjs";
import { verifyAlertDetails } from "./alert_details_ui.mjs";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright";

const origin = new URL(process.argv[2]).origin;
const macChrome =
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const output =
  process.env.LEX_UI_CAPTURE_DIR;
const browser = await chromium.launch({
  executablePath:
    process.env.CHROME_EXECUTABLE ||
    (fs.existsSync(macChrome) ? macChrome : undefined),
});
async function capture(page, name) {
  if (!output) return;
  fs.mkdirSync(output, { recursive: true });
  await page.screenshot({
    path: path.join(output, name + ".png"),
    animations: "disabled",
  });
}
try {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 1000 },
  });
  await page.goto(origin + "/?mode=demo#/dashboard");
  await page.getByLabel("用户名").waitFor();
  await capture(page, "lex-login");
  await page.getByLabel("用户名").fill("admin");
  await page
    .getByLabel("密码", { exact: true })
    .fill(process.env.LEX_ADMIN_PASSWORD);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await page.locator(".dashboard-chart canvas").first().waitFor();
  await page.locator(".latest-alerts tbody tr a").first().waitFor();
  const cards = await page.locator(".dashboard-stat").evaluateAll((nodes) =>
    nodes.map((e) => {
      const r = e.getBoundingClientRect();
      return { x: r.x, y: r.y, w: r.width };
    }),
  );
  assert.equal(cards.length, 4);
  assert.ok(cards.every((c) => c.y === cards[0].y));
  assert.ok(Math.abs(cards[0].x - 288) < 6 && Math.abs(cards[0].w - 268) < 8);
  const panels = await page
    .locator(".dashboard-charts>section")
    .evaluateAll((nodes) =>
      nodes.map((e) => {
        const r = e.getBoundingClientRect();
        return { x: r.x, y: r.y, w: r.width };
      }),
    );
  assert.equal(panels[0].y, panels[1].y);
  assert.ok(Math.abs(panels[0].w - panels[1].w) < 2);
  assert.equal(await page.locator(".latest-alerts thead th").count(), 8);
  await capture(page, "dashboard-dark");
  await page
    .locator("header .connection-pill.online")
    .filter({ has: page.locator("i") })
    .waitFor();
  const toolbar = page.locator("header .header-actions");
  assert.deepEqual(
    await toolbar
      .locator(":scope > span")
      .evaluateAll((nodes) => nodes.slice(0, 3).map((n) => n.classList[0])),
    ["connection-pill", "theme-switch", "language-switch"],
  );
  await page.getByLabel("界面主题").selectOption("light");
  await page.waitForFunction(
    () => document.documentElement.dataset.theme === "light",
  );
  await capture(page, "dashboard-light");
  await page.emulateMedia({ colorScheme: "dark" });
  await page.getByLabel("界面主题").selectOption("system");
  await page.waitForFunction(
    () => document.documentElement.dataset.theme === "dark",
  );
  await page.getByRole("button", { name: "折叠侧栏" }).click();
  await page.reload();
  await page.locator(".nav-collapsed").waitFor();
  await page.getByRole("button", { name: "展开侧栏" }).click();
  const mostRecent = page.locator(".latest-alerts tbody tr a").first();
  const id = await mostRecent.innerText();
  await mostRecent.click();
  await page.waitForFunction(
    () => document.querySelector("main")?.dataset.route === "alerts",
  );
  await page.locator(".alert-results tbody tr[data-row-key]").first().waitFor();
  assert.equal(
    await page.getByLabel("告警 ID", { exact: true }).inputValue(),
    id,
  );
  assert.equal(
    await page.locator(".alert-results tr[data-row-key]").count(),
    1,
  );
  // The dashboard deep link opens the selected alert automatically.
  assert.equal(new URLSearchParams(new URL(page.url()).hash.split("?")[1]).get("view"), "detail");
  await page.getByRole("dialog").waitFor();
  assert.ok((await page.getByRole("dialog").textContent()).includes(id));
  await page
    .getByRole("dialog")
    .getByRole("heading", { name: "基本信息" })
    .waitFor();
  await capture(page, "alert-detail");
  await page.getByRole("dialog").locator(".ant-modal-close").click();
  await page.getByRole("button", { name: "详情", exact: true }).first().click();
  await page.getByRole("dialog").getByRole("heading", { name: "基本信息" }).waitFor();
  await page.getByRole("dialog").locator(".ant-modal-close").click();
  await page.getByRole("button", { name: "重置", exact: true }).click();
  await page.waitForFunction(
    () =>
      document.querySelectorAll(".alert-results tr[data-row-key]").length > 1,
  );
  await capture(page, "alerts-dark");
  await verifySymbolCategories(
    page,
    origin,
    capture,
    process.argv.includes("--test-alert-decisions"),
  );
  await verifyDirectories(page, origin, capture);
  await verifyAlertDetails(
    page,
    origin,
    capture,
    process.argv.includes("--test-alert-decisions"),
  );
  await page.goto(origin + "/?mode=demo#/hub-daily");
  await page.locator(".finance-series canvas").first().waitFor();
  await page.waitForFunction(() => Array.from(document.querySelectorAll('input[type="date"]'))
    .some(input => input.value));
  assert.equal(await page.locator(".finance-series canvas").count(), 3);
  const before = await page
    .getByLabel("截止日期", { exact: true })
    .inputValue();
  await page.getByRole("button", { name: "今天", exact: true }).click();
  assert.equal(
    await page.getByLabel("起始日期", { exact: true }).inputValue(),
    await page.getByLabel("截止日期", { exact: true }).inputValue(),
  );
  assert.notEqual(
    await page.getByLabel("截止日期", { exact: true }).inputValue(),
    before,
  );
  await page.getByRole("button", { name: "近七日", exact: true }).click();
  assert.equal(
    await page.getByLabel("截止日期", { exact: true }).inputValue(),
    before,
  );
  await capture(page, "daily-dark");
  for (const [route, panels] of Object.entries({
    "hub-open": ["kpi", "chart-bysymbol", "positions", "aggregate"],
    "hub-report": [
      "kpi",
      "chart-bysymbol",
      "chart-byday",
      "positions",
      "aggregate",
    ],
    "hub-eodpos": ["kpi", "chart", "table"],
    "hub-balance": ["kpi", "table"],
    "hub-symrisk": ["kpi", "chart", "table", "abpnl", "srvpnl"],
    "hub-country": [
      "kpi",
      "chart",
      "volume",
      "cash",
      "daily",
      "toptradeVolumeUsd",
      "topintervalPnlUsd",
      "toplots",
      "table",
      "symtable",
    ],
    "hub-recent": ["kpi", "chart", "profit", "loss"],
    "hub-nop": ["kpi", "table", "spark"],
  })) {
    await page.goto(origin + "/?mode=demo#/" + route);
    for (const panel of panels)
      await page
        .locator('[gs-id="' + panel + '"]')
        .waitFor({ state: "attached" });
    if (route === "hub-country" || route === "hub-symrisk")
      await page
        .locator(
          '[gs-id="' +
            (route === "hub-country" ? "volume" : "abpnl") +
            '"] canvas',
        )
        .waitFor();
    if (route === "hub-balance") {
      for (const name of ["deposit", "withdraw", "refund-wd", "net", "transfer-in", "transfer-out", "refund-tf", "internal-net", "count"])
        await page.locator('[data-balance-card="' + name + '"]').waitFor();
    }
    if (route === "hub-eodpos") {
      const server = page.getByRole("combobox", {
        name: "服务器",
        exact: true,
      });
      const day = page.getByRole("combobox", { name: "日切日期", exact: true });
      await day.waitFor();
      const kpis = page.locator('[gs-id="kpi"] .dealer-kpis');
      await server.press("ArrowDown");
      await page
        .locator(".ant-select-item-option:visible")
        .filter({ hasText: "MT5-Live-02" })
        .click();
      await kpis.getByText("969", { exact: true }).waitFor();
      await page.locator('[gs-id="chart"] canvas').waitFor();
      const details = page.locator('[gs-id="table"]');
      await details.locator("tbody tr[data-row-key]").first().waitFor();
      await capture(page, "eod-positions");
      await details
        .locator("form")
        .getByLabel("账号", { exact: true })
        .fill("00000000000000000000");
      await details.getByRole("button", { name: /查\s*询/ }).click();
      await details.getByText("0 条记录", { exact: true }).waitFor();
      await kpis.getByText("969", { exact: true }).waitFor();
      await server.press("ArrowDown");
      await page
        .locator(".ant-select-item-option:visible")
        .filter({ hasText: "MT5-Live-01" })
        .click();
      await details.locator("tbody tr[data-row-key]").first().waitFor();
      await day.press("ArrowDown");
      await page
        .locator(".ant-select-item-option:visible")
        .filter({ hasText: "2026-11-27" })
        .click();
      await kpis.getByText("1,127", { exact: true }).waitFor();
    }
    if (route === "hub-recent") {
      for (const board of ["profit", "loss"])
        await page.locator(`[gs-id="${board}"] .symbol-table tbody tr td`).first().waitFor();
    }
  }

  await verifyTradingCenter(page, origin, capture);
  await verifyBalance(page, origin, capture);
  await page.goto(origin + "/?mode=demo#/hub-risk");
  const exposure = page.locator('[gs-id="exposure"]');
  await exposure.locator("tbody tr[data-row-key]").first().waitFor();
  await page.locator('[gs-id="trend"] canvas').waitFor();
  await page
    .getByRole("combobox", { name: "服务器", exact: true })
    .press("ArrowDown");
  await page
    .locator(".ant-select-item-option")
    .filter({ hasText: "MT5-Live-01" })
    .click();
  await page.locator(".risk-servers").getByText("MT5-Live-01").waitFor();
  assert.equal(
    await page.locator(".risk-servers").getByText("MT5-Live-02").count(),
    0,
  );
  await capture(page, "risk-selected");
  await page.goto(origin + "/?mode=demo#/rules?type=2");
  const families = page.locator("aside .rule-families nav");
  await families.locator('a[aria-current="page"]').waitFor();
  assert.equal(await families.locator("a").count(), 34);
  assert.equal(await families.locator("button").count(), 0);
  await families.locator("a").nth(2).click();
  await page.waitForFunction(() => location.hash.includes("type=3"));
  await page.goto(origin + "/?mode=demo#/rules?type=1");
  await page.locator(".rule-card .rule-details").first().waitFor();
  await page.locator(".rule-recent tbody tr a").first().waitFor();
  await capture(page, "rule-cards");
  await page
    .locator(".page-introduction p")
    .filter({ hasText: "开仓手数" })
    .waitFor();
  const typeHelp = page.locator(".rule-title-line .rule-help");
  await typeHelp.hover();
  await page
    .getByRole("tooltip")
    .filter({ hasText: "开仓手数" })
    .first()
    .waitFor();
  await page.mouse.move(0, 0);
  await typeHelp.focus();
  await typeHelp.press("Enter");
  await typeHelp.press("Escape");
  await page.getByRole("button", { name: "新建规则" }).click();
  const editor = page.getByRole("dialog");
  const threshold = editor.getByRole("spinbutton").first();
  await threshold.fill("12");
  await editor.locator(".ant-modal-title .rule-help").click();
  await page
    .getByRole("tooltip")
    .filter({ hasText: /开仓手数 >= 12/ })
    .waitFor();
  await editor.locator(".ant-modal-title .rule-help").press("Escape");
  const fieldHelp = editor.locator(".ant-form-item-label .rule-help").first();
  await fieldHelp.click();
  await page.getByRole("tooltip").filter({ hasText: "正好等于该值" }).waitFor();
  await fieldHelp.press("Escape");
  assert.match(
    await editor.locator(".rule-meaning").innerText(),
    /开仓手数 >= 12/,
  );
  await capture(page, "rule-editor");
  await editor.locator(".ant-modal-close").click();
  await page.getByRole("button", { name: /^放\s*弃$/ }).click();
  await page.goto(origin + "/?mode=demo#/hub-abadmin");
  const simulator = page.locator(".routing-block").filter({
    has: page.getByRole("heading", { name: "路由试算器" }),
  });
  await simulator.getByLabel("品种", { exact: true }).fill("XAUUSD.m");
  await simulator.getByRole("button", { name: /试\s*算/ }).click();
  await simulator.getByText(/A-Book 75%/).waitFor();

  await page.goto(origin + "/?mode=demo#/hub-open");
  await page.getByRole("heading", { name: "持仓报告", exact: true }).waitFor();
  const modeSwitch = page.locator("aside .workspace-mode");
  const rect = await modeSwitch.boundingBox();
  assert.ok(rect && rect.x < 260 && rect.y > 800);
  assert.equal(await page.locator("header .workspace-mode").count(), 0);
  for (const mode of ["live", "demo"]) {
    await modeSwitch.selectOption(mode);
    await page.waitForURL(
      (url) =>
        url.searchParams.get("mode") === mode && url.hash === "#/hub-open",
    );
    await page
      .getByRole("heading", { name: "持仓报告", exact: true })
      .waitFor();
    assert.equal(await modeSwitch.inputValue(), mode);
    assert.equal(new URL(page.url()).searchParams.get("mode"), mode);
    assert.equal(await page.getByText("页面不存在", { exact: true }).count(), 0);
  }
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto(origin + "/?mode=demo#/dashboard");
  await page.locator(".dashboard-chart canvas").first().waitFor();
  assert.ok(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth + 1,
    ),
  );
  await capture(page, "dashboard-mobile");
  await page.getByRole("button", { name: "菜单", exact: true }).click();
  await page.locator(".mobile-drawer .workspace-mode").selectOption("live");
  await page.waitForURL(
    (url) =>
      url.searchParams.get("mode") === "live" && url.hash === "#/dashboard",
  );
  await page.getByRole("heading", { name: "总览", exact: true }).waitFor();

  console.log(
    "Passed: dashboard reference geometry, chart layout, theme and sidebar persistence, alert drill-through, date presets and mobile overflow",
  );
} finally {
  await browser.close();
}
