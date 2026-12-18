// Drive the same SSE listener as the server without creating an alert or changing user preferences.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright";

const origin = new URL(process.argv[2]).origin;
const chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const browser = await chromium.launch({
  executablePath:
    process.env.CHROME_EXECUTABLE ||
    (fs.existsSync(chrome) ? chrome : undefined),
});
try {
  const auth = await browser.newContext();
  const login = await auth.newPage();
  await login.goto(origin + "/?mode=demo#/dashboard");
  await login.getByLabel("用户名").fill(process.env.LEX_ADMIN_USER || "admin");
  await login
    .getByLabel("密码", { exact: true })
    .fill(process.env.LEX_ADMIN_PASSWORD);
  await login.getByRole("button", { name: "登录", exact: true }).click();
  await login.locator(".workspace-mode").first().waitFor();
  const storageState = await auth.storageState();
  await auth.close();

  async function check(width, height) {
    const context = await browser.newContext({
      storageState,
      viewport: { width, height },
    });
    await context.addInitScript(() => {
      localStorage.setItem("lex:language", "en");
      const Native = window.EventSource;
      window.EventSource = class extends EventTarget {
        constructor(url, options) {
          super();
          if (new URL(url, location.origin).pathname !== "/api/alerts/stream")
            return new Native(url, options);
          window.emitTestAlert = (id, summary = "UI countdown " + id) =>
            this.dispatchEvent(
              new MessageEvent("alert", {
                data: JSON.stringify({
                  id,
                  priority: "high",
                  summary,
                }),
              }),
            );
        }
        close() {}
      };
    });
    const page = await context.newPage();
    for (const [route, overrides] of [
      ["profile", { alertPopup: true, alertSound: false }],
      ["policy", { frontendPush: true, sound: false, stormLimitPerMin: 10 }],
    ]) {
      await page.route("**/api/session/" + route + "?*", async (r) => {
        const result = await r.fetch();
        await r.fulfill({
          response: result,
          json: { ...(await result.json()), ...overrides },
        });
      });
    }
    await Promise.all([
      page.waitForResponse(
        (r) => new URL(r.url()).pathname === "/api/session/policy",
      ),
      page.waitForResponse(
        (r) => new URL(r.url()).pathname === "/api/session/profile",
      ),
      page.goto(origin + "/?mode=demo#/alerts"),
    ]);
    await page
      .locator(".alert-results tbody tr[data-row-key]")
      .first()
      .waitFor();
    await page.waitForFunction(
      () => typeof window.emitTestAlert === "function",
    );
    await page.evaluate(() =>
      window.emitTestAlert(
        900001,
        "波动率 · US30 60s 报价波动 100 点（阈值 100 点）",
      ),
    );
    const notices = page.locator(".ant-notification-notice");
    const first = notices.filter({
      hasText:
        "Volatility · US30 60s quote movement 100 points (threshold 100 points)",
    });
    await first.waitFor();
    const progress = first.locator("progress");
    const remaining = () => progress.evaluate((el) => el.value / el.max);
    await first.hover();
    const start = await remaining();
    await page.waitForFunction(
      () =>
        document.querySelector(".ant-notification-notice progress")?.value < 80,
    );
    const beforeReplacement = await remaining();
    assert.ok(beforeReplacement < start);
    await page.evaluate(() => window.emitTestAlert(900002));
    const second = notices.filter({ hasText: "UI countdown 900002" });
    await second.waitFor();
    // Ignore the old toast while it animates out.
    await page.waitForFunction((prior) => {
      const progress = [...document.querySelectorAll(".ant-notification-notice")]
        .find(node => node.textContent.includes("UI countdown 900002"))?.querySelector("progress");
      return progress && progress.value / progress.max > prior;
    }, beforeReplacement, { timeout: 2000 });
    await first.waitFor({ state: "detached" });
    assert.equal(await notices.count(), 1);
    await page.waitForTimeout(300); // Allow the entrance animation to settle before measuring the corner.
    const rects = await notices.evaluateAll((nodes) =>
      nodes.map((n) => n.getBoundingClientRect().toJSON()),
    );
    assert.ok(
      rects.every((r) => r.x >= 0 && width - r.right < 48 && r.top >= 0),
    );
    assert.ok(height - Math.max(...rects.map((r) => r.bottom)) < 65);
    const output = process.env.LEX_UI_CAPTURE_DIR;
    if (output) {
      fs.mkdirSync(output, { recursive: true });
      await page.screenshot({
        path: path.join(output, "alert-toast-" + width + ".png"),
      });
    }
    assert.ok(await second.isVisible());
    await second.locator(".ant-notification-notice-close").click();
    await second.waitFor({ state: "detached" });
    await page.evaluate(() => {
      for (let i = 0; i < 5; i++) window.emitTestAlert(900010 + i);
    });
    await notices.filter({ hasText: "UI countdown 900014" }).waitFor();
    await page.waitForFunction(
      () => document.querySelectorAll(".ant-notification-notice").length === 1,
    );
    assert.equal(await notices.count(), 1);
    await notices.first().waitFor({ state: "detached", timeout: 7500 });
    await context.close();
  }
  await Promise.all([check(1440, 1000), check(375, 812)]);
  const reconnect = await browser.newContext({ storageState });
  await reconnect.addInitScript(() => {
    const Native = window.EventSource;
    window.EventSource = class extends Native {
      constructor(url, options) {
        super(url, options);
        window.testAlertStream = this;
        for (const type of ["ready", "alert"])
          this.addEventListener(type, (event) => { window.testAlertId = event.lastEventId; });
      }
    };
  });
  const page = await reconnect.newPage();
  const nopRows = "**/api/reports/hub-nop/rows?*";
  await page.route(nopRows, route => route.abort("connectionreset"), { times: 1 });
  await page.goto(origin + "/?mode=demo#/hub-nop", { waitUntil: "domcontentloaded" });
  await page.locator(".connection-pill.online").waitFor();
  await page.locator("main .network-status").waitFor();
  assert.equal(await page.locator("main .request-failure").count(), 0);
  const autoRefresh = page.getByRole("switch", { name: "自动刷新", exact: true });
  await autoRefresh.click();
  let failedRequest;
  await page.route("**/api/alerts/stream?*", route => {
    failedRequest = new URL(route.request().url());
    return route.fulfill({ status: 502 });
  }, { times: 1 });
  const recoveredRows = page.waitForResponse(response =>
    new URL(response.url()).pathname === "/api/reports/hub-nop/rows" && response.ok());
  const cursor = await page.evaluate(() => {
    const stream = window.testAlertStream;
    stream.close();
    stream.dispatchEvent(new Event("error"));
    return window.testAlertId;
  });
  await page.locator(".connection-pill.pending").waitFor();
  await page.locator(".connection-pill.online").waitFor();
  await recoveredRows;
  await page.locator('main [gs-id="table"] tr[data-row-key]').first().waitFor();
  assert.equal(await page.locator("main .network-status").count(), 0);
  assert.equal(await autoRefresh.isChecked(), false);
  assert.equal(failedRequest.searchParams.get("afterId"), cursor);
  await reconnect.close();
  console.log(
    "Passed: bottom-right alert, latest-only replacement, countdown reset, auto/manual dismissal, cursor reconnect and network recovery.",
  );
} finally {
  await browser.close();
}
