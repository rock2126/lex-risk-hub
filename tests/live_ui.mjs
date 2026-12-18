import assert from "node:assert/strict";
import fs from "node:fs";
import { chromium } from "playwright";
import { verifyLiveWorkspace } from "./live_workspace_ui.mjs";

const target = new URL(process.argv[2]);
const origin = target.origin;
assert.ok(target.protocol === "https:" || ["localhost", "127.0.0.1", "[::1]"].includes(target.hostname),
  "Use HTTPS for a remote account");
assert.ok(process.env.LEX_ADMIN_PASSWORD, "Provide LEX_ADMIN_PASSWORD via the environment");
const chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const browser = await chromium.launch({
  executablePath: process.env.CHROME_EXECUTABLE || (fs.existsSync(chrome) ? chrome : undefined),
});
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  await page.goto(origin + "/?mode=live#/sources");
  assert.equal(new URL(page.url()).origin, origin, "Unexpected login redirect");
  await page.getByLabel("用户名").fill(process.env.LEX_ADMIN_USER || "admin");
  await page.getByLabel("密码", { exact: true }).fill(process.env.LEX_ADMIN_PASSWORD);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await page.locator('main[data-route="sources"] h1').waitFor();
  const result = await verifyLiveWorkspace(page, origin);
  console.log("Verified " + result.pages + " Live pages and " + result.endpoints + " API paths.");
} finally {
  await browser.close();
}
