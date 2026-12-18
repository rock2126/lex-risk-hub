// Simulate a tab left open while the previous release's lazy chunks are removed.
import assert from "node:assert/strict";
import fs from "node:fs";
import { chromium } from "playwright";

const origin = new URL(process.argv[2]).origin;
const chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const browser = await chromium.launch({
  executablePath: process.env.CHROME_EXECUTABLE || (fs.existsSync(chrome) ? chrome : undefined),
});
try {
  const page = await browser.newPage();
  const scripts = [];
  page.on("request", (request) => {
    if (request.resourceType() === "script") scripts.push(new URL(request.url()).pathname);
  });
  let stale = true;
  let misses = 0;
  await page.route(/\/assets\/Sources-[^/]+\.js$/, (route) => {
    if (!stale) return route.continue();
    misses++;
    return route.fulfill({ status: 404, contentType: "text/plain", body: "gone" });
  });
  const navigate = (route) => page.goto(origin + "/?mode=demo#/" + route);
  await navigate("dashboard");
  await page.getByLabel("用户名").fill("admin");
  assert.equal(scripts.some((path) => /\/(Shell|Sources|Dashboard|Chart)-/.test(path)), false);
  await page.getByLabel("密码", { exact: true }).fill(process.env.LEX_ADMIN_PASSWORD);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  const dashboard = page.locator('main[data-route="dashboard"] h1');
  await dashboard.waitFor();
  assert.ok(scripts.some((path) => path.startsWith("/assets/Shell-")));
  await navigate("sources");
  const failed = page.locator("main .reload-page");
  await failed.getByText("页面加载失败，请重新加载。").waitFor();
  assert.equal(misses, 1);
  await page.locator("header .account-name").waitFor();
  await navigate("dashboard");
  await dashboard.waitFor();
  await navigate("sources");
  await failed.waitFor();
  stale = false;
  await failed.getByRole("button", { name: "重新加载" }).click();
  await page.locator('main[data-route="sources"] h1').waitFor();
  assert.equal(await page.getByLabel("用户名").count(), 0);
  console.log("Passed: login bundle isolation, stale module fallback, navigation and authenticated reload");
} finally {
  await browser.close();
}
