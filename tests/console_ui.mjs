import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright";
const base = new URL(process.argv[2]).origin + "/";
const metrics = JSON.parse(
  fs.readFileSync(new URL("./fixtures/risk-metrics.json", import.meta.url)),
);
const expected = metrics.map((metric) => metric.value);
const password =
  process.env.LEX_ADMIN_PASSWORD;
if (!password) throw Error("Set LEX_ADMIN_PASSWORD");
(async () => {
  const macChrome =
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
  const executablePath =
    process.env.CHROME_EXECUTABLE ||
    (process.platform === "darwin" && fs.existsSync(macChrome)
      ? macChrome
      : undefined);
  const browser = await chromium.launch({ executablePath, headless: true });
  try {
    const page = await browser.newPage({
      viewport: { width: 1440, height: 1000 },
    });
    const errors = [];
    const pending = new Set();
    let lastResponse = Date.now();
    page.on("request", (request) => {
      if (
        request.resourceType() !== "eventsource" &&
        new URL(request.url()).pathname.startsWith("/api/")
      )
        pending.add(request);
    });
    function completed(request) {
      if (pending.delete(request)) lastResponse = Date.now();
    }
    page.on("requestfinished", completed);
    page.on("requestfailed", completed);
    async function waitForReport() {
      const started = Date.now();
      // The persistent alert stream stays open while report queries can spawn detail requests.
      while (
        pending.size ||
        Date.now() - Math.max(started, lastResponse) < 350
      ) {
        if (Date.now() - started > 25000)
          throw Error(
            "Report requests did not settle at " + new URL(page.url()).hash,
          );
        await new Promise((resolve) => setTimeout(resolve, 75));
      }
    }
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(base + "?mode=demo#/dashboard");
    await page.getByLabel("用户名").waitFor();
    const picker = page.getByRole("combobox", {
      name: /^(Language|切换语言)$/,
    });
    const globe = page.locator(".language-switch");
    await globe.getByText("🌐", { exact: true }).waitFor();
    const trigger = await globe.boundingBox();
    assert.ok(trigger && trigger.width === 66 && trigger.height === 32);
    await picker.focus();
    assert.equal(
      await globe.evaluate((el) => getComputedStyle(el).outlineStyle),
      "solid",
    );
    await picker.selectOption("en");
    await page.getByRole("heading", { name: "Login", exact: true }).waitFor();
    await picker.selectOption("zh");
    await page.getByLabel("用户名").waitFor();
    if (
      (await page
        .getByRole("combobox", { name: /^(Language|切换语言)$/ })
        .locator("option")
        .count()) !== 2
    )
      throw Error("Login language options");
    const logo = page.getByRole("img", {
      name: "LEX Risk Console · 风控工作台",
      exact: true,
    });
    await logo.waitFor();
    if (
      !(await logo
        .locator("img")
        .evaluate((el) => el.complete && el.naturalWidth > 0))
    )
      throw Error("Login logo failed to load");
    const iconUrl = await page.locator("link[rel=icon]").getAttribute("href");
    if (!(await page.request.get(new URL(iconUrl, base).href)).ok())
      throw Error("Favicon unavailable");
    const card = await page.locator(".login-card").boundingBox();
    if (card.width !== 392) throw Error("login card width");
    await page.setViewportSize({ width: 375, height: 812 });
    if (
      await page.evaluate(
        () => document.documentElement.scrollWidth > innerWidth,
      )
    )
      throw Error("mobile overflow");
    await page.setViewportSize({ width: 1440, height: 1000 });
    const sharedReads = new Map();
    const countShared = (request) => {
      const path = new URL(request.url()).pathname;
      if (path === "/api/session/policy" || path === "/api/rules/schemas")
        sharedReads.set(path, (sharedReads.get(path) ?? 0) + 1);
    };
    page.on("request", countShared);
    await page.getByLabel("用户名").fill("admin");
    await page.getByLabel("密码", { exact: true }).fill(password);
    await page.getByRole("button", { name: "登录", exact: true }).click();
    await page.locator("main .console-dashboard").waitFor();
    await waitForReport();
    page.off("request", countShared);
    assert.equal(sharedReads.get("/api/session/policy"), 1);
    assert.equal(sharedReads.get("/api/rules/schemas"), 1);
    const account = page.getByRole("button", { name: "admin", exact: true });
    await account.click();
    const profileItem = page.getByRole("menuitem", {
      name: "个人资料",
      exact: true,
    });
    await profileItem.waitFor();
    assert.equal(
      await profileItem.evaluate(
        (el) =>
          el.closest('[role="menu"]').querySelectorAll('[role="menuitem"]')
            .length,
      ),
      2,
    );
    await page.getByRole("menuitem", { name: "退出", exact: true }).waitFor();
    await profileItem.click();
    await page
      .getByRole("heading", { name: "个人资料", exact: true })
      .waitFor();
    assert.equal(
      await page
        .locator("aside")
        .getByRole("menuitem", { name: "个人资料" })
        .count(),
      0,
    );
    await page
      .locator("main")
      .getByRole("button", { name: "修改密码", exact: true })
      .click();
    const passwordDialog = page.getByRole("dialog", { name: "修改密码" });
    await passwordDialog.getByLabel("当前密码").waitFor();
    await passwordDialog.locator(".ant-modal-close").click();
    await passwordDialog.waitFor({ state: "hidden" });
    const routes = JSON.parse(
      fs.readFileSync(
        new URL("./fixtures/prototype-routes.json", import.meta.url),
      ),
    );
    const aliases = {
      symcat: "category",
      account: "accounts",
      operlog: "audit",
      datasource: "sources",
      engine: "sources",
      company: "settings",
      email: "settings",
    };
    const captureDir = process.env.LEX_ROUTE_CAPTURE_DIR;
    if (captureDir) fs.mkdirSync(captureDir, { recursive: true });
    for (const route of routes) {
      await page.goto(base + "?mode=demo#/" + route);
      await page
        .locator('main[data-route="' + (aliases[route] ?? route) + '"] h1')
        .waitFor();
      assert.match(await page.title(), /LEX/i);
      if (captureDir) {
        await waitForReport();
        await page
          .locator("main .ant-spin-spinning")
          .first()
          .waitFor({ state: "hidden" });
        await page.screenshot({
          path: path.join(captureDir, route + ".png"),
          animations: "disabled",
        });
      }
      if (route === "profile")
        await page
          .getByRole("button", { name: "修改密码", exact: true })
          .waitFor();
    }
    console.log(
      "Verified all " +
        routes.length +
        " original page links and LEX workspace branding",
    );
    if (process.argv.includes("--capture-routes")) return;
    for (const route of ["hub-open", "hub-report", "hub-eodpos", "hub-balance"]) {
      const balance = route === "hub-balance";
      const section = balance || route === "hub-eodpos" ? "rows" : "positions";
      const endpoint = "/api/reports/" + route + "/" + section;
      const read = async (action) => {
        const pending = page.waitForResponse((r) => new URL(r.url()).pathname === endpoint);
        await action();
        const response = await pending;
        assert.equal(response.status(), 200);
        await waitForReport();
        return response.json();
      };
      const first = await read(() => page.goto(base + "?mode=demo#/" + route));
      assert.equal(first.size, 50);
      assert.equal(first.rows.length, 50);
      const next = balance
        ? page.locator(".balance-pager button").nth(2)
        : page.locator(".pager .ant-pagination-next button").first();
      const second = await read(() => next.click());
      assert.equal(second.page, 2);
      assert.equal(second.total, first.total);
      assert.notDeepEqual(second.rows, first.rows);
      if (balance) {
        const larger = await read(() => page.locator(".balance-pager select").selectOption("100"));
        assert.equal(larger.page, 1);
        assert.deepEqual(larger.rows, first.rows.concat(second.rows));
      } else {
        const grid = page.locator("main .position-scroll");
        assert.equal(await grid.locator("tbody tr").count(), second.rows.length);
        const heading = grid.locator("thead th").first();
        const before = await heading.getAttribute("aria-sort");
        const sorted = await read(() => heading.getByRole("button").press("Enter"));
        assert.notEqual(await heading.getAttribute("aria-sort"), before);
        assert.equal(await grid.locator("tbody tr").count(), sorted.rows.length);
        assert.equal(sorted.page, 1);
        assert.equal(sorted.total, first.total);
      }
    }
    console.log("Passed: server pagination, sort reset and balance page size");
    await page.goto(base + "?mode=demo#/datasource");
    await page.getByRole("button", { name: "新增数据源", exact: true }).click();
    await page
      .getByRole("dialog")
      .getByText("通过事件 API 接入此数据源")
      .waitFor();
    await page.getByRole("dialog").locator(".ant-modal-close").click();
    const rules = await (
      await page.request.get(base + "api/rules?mode=demo")
    ).json();
    await page.goto(base + "?mode=demo#/rules?type=" + rules[0].type);
    await page
      .locator("main")
      .getByRole("button", { name: /^复\s*制$/ })
      .first()
      .click();
    const copy = page.getByRole("dialog");
    await copy.getByRole("button", { name: /^预\s*览$/ }).click();
    await copy.getByText("新规则默认停用").waitFor();
    await copy.locator(".ant-modal-close").click();
    await page
      .getByRole("button", { name: "批量复制规则", exact: true })
      .click();
    await page
      .getByRole("dialog")
      .getByText("目标数据源", { exact: true })
      .waitFor();
    await page.getByRole("dialog").locator(".ant-modal-close").click();
    await page.goto(base + "?mode=demo#/dashboard");
    const tabs = page.locator("header .workspace-tabs");
    assert.equal(
      await tabs.locator("a > .anticon[aria-hidden=true]:first-child").count(),
      4,
    );
    const settings = tabs.getByRole("link", { name: "设置", exact: true });
    await settings.click();
    await page
      .getByRole("heading", { name: "功能开关", exact: true })
      .waitFor();
    assert.deepEqual(
      await tabs.locator('[aria-current="page"]').allTextContents(),
      ["设置"],
    );
    assert.equal(
      await page
        .locator("aside")
        .getByRole("menuitem", { name: "功能开关", exact: true })
        .count(),
      1,
    );
    const help = page
      .locator("aside")
      .getByRole("menuitem", { name: "帮助", exact: true });
    await help.click();
    await page.getByRole("heading", { name: "帮助", exact: true }).waitFor();
    assert.equal(
      await tabs.locator('[aria-current="page"]').innerText(),
      "设置",
    );
    await tabs.getByRole("link", { name: "平台管理", exact: true }).click();
    await tabs.locator('[aria-current="page"]').filter({ hasText: "平台管理" }).waitFor();
    await page.getByRole("menuitem", { name: "用户管理", exact: true }).waitFor();
    assert.equal(
      await page
        .locator("aside")
        .getByRole("menuitem", { name: "帮助" })
        .count(),
      0,
    );
    await page.getByRole("menuitem", { name: "用户管理", exact: true }).click();
    await page.getByRole("heading", { name: "用户管理" }).waitFor();
    await page.getByRole("button", { name: "新增用户" }).click();
    await page.getByRole("dialog").waitFor();
    await page.getByRole("dialog").locator("button.ant-modal-close").click();
    await page.getByRole("dialog").waitFor({ state: "hidden" });
    await tabs.getByRole("link", { name: "交易运营", exact: true }).click();
    await page.getByRole("menuitem", { name: "风险总览", exact: true }).click();
    await page.locator(".risk-indicator strong").first().waitFor();
    await waitForReport();
    const values = await page
      .locator(".risk-indicator strong")
      .allTextContents();
    if (JSON.stringify(values) !== JSON.stringify(expected))
      throw Error("18 metrics differ: " + JSON.stringify(values));
    const expectedDeltas = metrics.map((metric) => metric.delta);
    const deltas = await page
      .locator(".risk-indicator small")
      .allTextContents();
    for (const [i, delta] of expectedDeltas.entries()) {
      if (delta.endsWith("%") && delta !== deltas[i])
        throw Error("Risk metric change differs at " + i + ": " + deltas[i]);
    }
    await page.getByRole("switch", { name: "编辑布局" }).click();
    const panel = page.locator(".grid-stack-item").first();
    const handle = panel.locator(".ui-resizable-se");
    await panel.hover();
    await handle.waitFor({ state: "visible", timeout: 5000 });
    const bounds = await handle.boundingBox();
    if (!bounds) throw Error("Missing layout resize handle");
    await page.mouse.move(
      bounds.x + bounds.width / 2,
      bounds.y + bounds.height / 2,
    );
    await page.mouse.down();
    await page.mouse.move(
      bounds.x + bounds.width / 2 + 70,
      bounds.y + bounds.height / 2 + 90,
      { steps: 12 },
    );
    await page.mouse.up();
    await page.waitForFunction(() =>
      localStorage.getItem("lex:layout:v1:demo-risk-overview"),
    );
    const dimensions = await panel.getAttribute("gs-h");
    await page.reload();
    await page.locator(".grid-stack-item").first().waitFor();
    if (
      (await page.locator(".grid-stack-item").first().getAttribute("gs-h")) !==
      dimensions
    )
      throw Error("Layout persistence");
    const resetLayout = page.getByRole("button", { name: "重置布局" });
    await resetLayout.waitFor({ state: "hidden" });
    await page.getByRole("switch", { name: "编辑布局" }).click();
    await resetLayout.click();
    await resetLayout.waitFor({ state: "hidden" });
    await page
      .locator('[gs-id="exposure"]')
      .getByRole("button", { name: /列显示|显示列/ })
      .click();
    await page.locator(".column-list label").first().click();
    await page.waitForFunction(
      () => !document.querySelector(".column-list input").checked,
    );
    await page.reload();
    await page
      .locator('[gs-id="exposure"]')
      .getByRole("button", { name: /列显示|显示列/ })
      .click();
    if (await page.locator(".column-list input").first().isChecked())
      throw Error("column persistence");
    await page
      .locator('[gs-id="exposure"]')
      .getByRole("button", { name: /列显示|显示列/ })
      .click();
    // Check every rendered menu destination in both modes. Live connector health is tested separately.
    for (const mode of ["demo", "live"]) {
      await page.goto(base + "?mode=" + mode + "#/dashboard");
      let count = 0;
      for (const area of ["风险监控", "交易运营", "平台管理"]) {
        await tabs.getByRole("link", { name: area, exact: true }).click();
        await page.waitForFunction(
          (label) =>
            document.querySelector("header .workspace-tabs [aria-current]")
              ?.textContent === label,
          area,
        );
        const menu = page.locator("aside .ant-menu-item");
        await menu.first().waitFor();
        const routes = await menu.allTextContents();
        if (area === "交易运营") {
          for (const label of ["交易账户", "产品目录", "品种分类"])
            assert.ok(routes.includes(label), mode + " " + label);
        }
        if (area === "风险监控") {
          for (const label of ["交易账户", "产品目录", "品种分类"])
            assert.ok(!routes.includes(label), mode + " " + label);
        }
        if (area === "风险监控")
          await page.locator(".rule-families[open]").waitFor();
        if (area === "平台管理") {
          assert.deepEqual(routes, ["实时数据源", "用户管理", "角色权限", "操作审计"]);
        }
        assert.ok(!routes.includes("账户组筛选方案"), mode + " sidebar");
        for (const label of routes) {
          await page
            .getByRole("menuitem", { name: label, exact: true })
            .click();
          await page.waitForFunction(
            (title) => document.title === title + " · LEX Risk Console",
            label,
          );
          await page.waitForSelector("main[data-route] h1", {
            state: "visible",
          });
          if (
            area === "交易运营" &&
            !["交易账户", "产品目录", "品种分类"].includes(label)
          ) {
            assert.ok(
              (
                await page.locator("main .page-introduction p, main .balance-heading > span").first().innerText()
              ).trim().length > 10,
              label,
            );
          }
          if (await page.getByText("页面不存在", { exact: true }).count())
            throw Error("Missing route " + label);
        }
        count += routes.length;
      }
      console.log(
        mode + " navigation: " + count + " entries in three workspaces",
      );
    }
    await page.goto(base + "?mode=demo#/hub-account");
    await page.getByRole("textbox", { name: "客户查询" }).waitFor();
    assert.equal(await page.getByText("报表下钻", { exact: true }).count(), 0);
    await page.setViewportSize({ width: 375, height: 812 });
    await tabs.getByRole("link", { name: "设置", exact: true }).click();
    await page.getByRole("button", { name: "菜单", exact: true }).click();
    await page.locator(".mobile-drawer").getByRole("menuitem", { name: "帮助", exact: true }).click();
    await page.getByRole("heading", { name: "帮助", exact: true }).waitFor();
    await tabs.getByRole("link", { name: "平台管理", exact: true }).click();
    await page.getByRole("button", { name: "菜单", exact: true }).click();
    await page
      .locator(".mobile-drawer")
      .getByRole("menuitem", { name: "实时数据源", exact: true })
      .click();
    await page
      .getByRole("heading", { name: "实时数据源", exact: true })
      .waitFor();
    if (
      await page.evaluate(
        () => document.documentElement.scrollWidth > innerWidth + 1,
      )
    )
      throw Error("mobile sources layout overflow");
    await page.setViewportSize({ width: 1440, height: 1000 });
    const languageSelect = page.getByRole("combobox", {
      name: /^(Language|切换语言)$/,
    });
    const options = await languageSelect
      .locator("option")
      .evaluateAll((items) => items.map((el) => el.value));
    if (JSON.stringify(options) !== JSON.stringify(["zh", "en"]))
      throw Error("Unexpected language options");
    await page.evaluate(() => localStorage.setItem("lex:language", "ja"));
    await page.reload();
    await page.waitForFunction(
      () =>
        document.documentElement.lang === "en" &&
        localStorage.getItem("lex:language") === "en",
    );
    for (const language of ["zh", "en", "zh"]) {
      await page
        .getByRole("combobox", { name: /^(Language|切换语言)$/ })
        .selectOption(language);
      await page.waitForFunction(
        (lang) => document.documentElement.lang === lang,
        language === "zh" ? "zh-CN" : language,
      );
      await page.locator("main h1").first().waitFor();
      assert.deepEqual(
        await tabs.getByRole("link").allTextContents(),
        language === "zh"
          ? ["交易运营", "风险监控", "平台管理", "设置"]
          : [
              "Trading Operations",
              "Risk monitoring",
              "Administration",
              "Settings",
            ],
      );
      const heading = await page.locator("main h1").innerText();
      if (language !== "zh" && heading === "实时数据源")
        throw Error("Locale did not change: " + language);
    }
    if (errors.length) throw Error(errors[0]);
    console.log(
      "Login layout at 1440/375, admin user dialog, 18 original KPI values, column persistence, grid resizing and zh/en language switching passed",
    );
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
