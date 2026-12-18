import assert from "node:assert/strict";

export async function verifyAlertFilters(page, origin) {
  await page.goto(origin + "/?mode=demo#/alerts");
  const form = page.locator(".alert-filters");
  const tabs = page.getByRole("group", { name: "告警状态" });
  const rules = form.getByRole("combobox", { name: "规则名称", exact: true });
  const status = form.getByLabel("状态", { exact: true });
  const selectedTab = tabs.locator('[aria-pressed="true"]');
  const search = form.getByRole("button", { name: "查询" });
  async function run(action, selectedStatus, ruleName = null) {
    const response = page.waitForResponse((r) => {
      const url = new URL(r.url());
      return url.pathname === "/api/alerts" &&
        url.searchParams.get("status") === selectedStatus &&
        url.searchParams.get("ruleName") === ruleName;
    });
    await action.click();
    const result = await response;
    assert.equal(result.status(), 200);
    return result.json();
  }
  await page.locator(".alert-results tbody tr[data-row-key]").first().waitFor();
  assert.equal(await form.locator(".alert-filter-field").count(), 10);
  assert.equal(await form.evaluate((el) => getComputedStyle(el).display), "grid");
  assert.deepEqual(
    await form.locator("select").evaluateAll((selects) =>
      selects.map((s) => s.selectedOptions[0].textContent)),
    ["全部产品", "全部数据源", "全部类型", "全部状态", "全部优先级"],
  );
  assert.equal(await tabs.getByRole("button").count(), 5);
  assert.match(await selectedTab.innerText(), /待处理/);

  const missing = "NO_MATCH_ALERT_FILTER_QA";
  await rules.fill(missing);
  assert.equal((await run(tabs.getByRole("button", { name: /已查看/ }), "viewed", missing)).total, 0);
  assert.equal(await rules.inputValue(), missing);
  assert.ok((await rules.boundingBox()).width > 60, "Rule search must remain editable after changing queues");
  await rules.fill("");
  await status.selectOption("ignored");
  const ignored = await run(search, "ignored");
  assert.ok(ignored.rows.every((r) => r.status === "ignored"));
  assert.match(await selectedTab.innerText(), /已忽略/);
  const csv = page.getByRole("link", { name: "导出 CSV" });
  assert.equal(new URL(await csv.getAttribute("href"), origin).searchParams.get("status"), "ignored");
  await run(tabs.getByRole("button", { name: /全部/ }), "");
  assert.equal(await status.inputValue(), "");
  await status.selectOption("handled");
  await run(search, "handled");
  assert.match(await selectedTab.innerText(), /已处理/);
  await status.selectOption("");
  await run(search, "handled");

  const options = await page.request.get(origin + "/api/alerts/rule-names?mode=demo");
  assert.ok(options.ok());
  const [name] = await options.json();
  assert.ok(name);
  await rules.fill(name);
  await page.locator(".ant-select-dropdown:visible .ant-select-item-option-content")
    .getByText(name, { exact: true }).click();
  const matched = await run(tabs.getByRole("button", { name: /全部/ }), "", name);
  assert.ok(matched.total > 0 && matched.rows.every((r) => r.ruleName.includes(name)));
  const reset = await run(form.getByRole("button", { name: "重置" }), "pending");
  assert.ok(reset.total > 0);
  assert.equal(await rules.inputValue(), "");
  assert.equal(await status.inputValue(), "");
  assert.match(await selectedTab.innerText(), /待处理/);
}

export async function verifyAlertDetails(
  page,
  origin,
  capture,
  allowDecisions,
) {
  await verifyAlertFilters(page, origin);
  for (const [mode, product, heading] of [
    ["demo", "HUB", "LP 告警"],
    ["demo", "RG", "触发规则快照"],
    ["live", "RG", "触发规则快照"],
  ]) {
    const path =
      "/api/alerts?status=&product=" + product + "&mode=" + mode + "&size=1";
    const result = await page.request.get(origin + path);
    assert.equal(result.status(), 200);
    const [row] = (await result.json()).rows;
    if (!row && mode === "live") continue; // Portable installations may have no trading feed.
    assert.ok(row);
    const target = "/?mode=" + mode + "#/alerts?status=&alertId=" + row.id;
    await page.goto(origin + target);
    const eye = page.getByRole("button", { name: "详情", exact: true });
    await eye.click();
    const detail = page.getByRole("dialog");
    await detail.getByRole("heading", { name: heading, exact: true }).waitFor();
    if (product === "RG")
      await detail
        .getByRole("heading", { name: "关联交易记录", exact: true })
        .waitFor();
    if (product === "HUB")
      await detail.getByText("Hub 告警 ID", { exact: true }).waitFor();
    await detail.getByText("触发维度", { exact: true }).waitFor();
    assert.ok((await detail.innerText()).includes(row.summary));
    const lookup =
      origin + "/api/alerts?status=&mode=" + mode + "&alertId=" + row.id;
    const readRow = async () =>
      (await (await page.request.get(lookup)).json()).rows[0];
    assert.equal((await readRow()).revision, row.revision);
    await capture(page, "alert-" + mode + "-" + product.toLowerCase());
    if (!allowDecisions || mode !== "demo" || product !== "RG") {
      await detail.locator(".ant-modal-close").click();
      continue;
    }
    // A deliberately stalled refresh must not expose the previous editable revision.
    let release;
    const resume = new Promise((resolve) => { release = resolve; });
    const isList = (url) => url.pathname === "/api/alerts" &&
      url.searchParams.get("alertId") === String(row.id);
    await page.route(isList, async (request) => {
      await resume;
      await request.continue();
    }, { times: 1 });
    for (const [i, [status, caption]] of [
      ["viewed", "标记已读"],
      ["ignored", "忽略"],
      ["handled", "标记已处理"],
    ].entries()) {
      if (i) await eye.click();
      const note = "Isolated UI check " + status;
      await detail.getByRole("textbox", { name: "处理备注" }).fill(note);
      const responsePromise = page.waitForResponse(
        (r) =>
          r.request().method() === "PUT" &&
          new URL(r.url()).pathname === "/api/alerts/" + row.id,
      );
      await detail
        .getByRole("button", {
          name: new RegExp(caption.split("").join("\\s*")),
        })
        .click();
      assert.equal((await responsePromise).status(), 200);
      await detail.waitFor({ state: "hidden" });
      if (i === 0) {
        try {
          await eye.waitFor({ state: "hidden", timeout: 3000 });
        } finally {
          release();
        }
      }
      const current = await readRow();
      assert.equal(current.status, status);
      assert.equal(current.note, note);
      assert.equal(current.revision, row.revision + i + 1);
    }
    const before = await readRow();
    for (const [i, [action, status]] of [
      ["忽略", "ignored"],
      ["处理", "handled"],
    ].entries()) {
      const saved = page.waitForResponse(
        (r) =>
          r.request().method() === "PUT" &&
          new URL(r.url()).pathname === "/api/alerts/" + row.id,
      );
      await page.getByRole("button", { name: action, exact: true }).click();
      assert.equal((await saved).status(), 200);
      assert.equal(await page.getByRole("dialog").count(), 0);
      const updated = await readRow();
      assert.equal(updated.status, status);
      assert.equal(updated.note, before.note);
      assert.equal(updated.revision, before.revision + i + 1);
    }
    // A concurrent operator edits the same item while a deep-linked dialog is open.
    await page.goto(origin + target + "&view=detail");
    const text = detail.getByRole("textbox", { name: "处理备注" });
    await text.fill("Unsaved edit");
    const prior = await readRow();
    const csrf = await (await page.request.get(origin + "/api/session/csrf")).json();
    const otherNote = "Concurrent decision";
    const other = await page.request.put(origin + "/api/alerts/" + row.id + "?mode=demo", {
      headers: { [csrf.header]: csrf.token },
      data: { revision: prior.revision, status: "handled", note: otherNote },
    });
    assert.equal(other.status(), 200);
    const refreshed = page.waitForResponse((r) => isList(new URL(r.url())));
    await page.evaluate(() => window.dispatchEvent(new Event("risk-alert-created")));
    assert.equal((await refreshed).status(), 200);
    await page.locator(".alert-results").getByText(otherNote, { exact: true }).waitFor();
    const conflict = page.waitForResponse((r) => r.request().method() === "PUT" &&
      new URL(r.url()).pathname === "/api/alerts/" + row.id);
    const ignore = detail.getByRole("button", { name: /忽\s*略/ });
    await ignore.click();
    assert.equal((await conflict).status(), 409);
    await detail.locator("button:disabled").filter({ hasText: /忽\s*略/ }).waitFor();
    assert.equal(await text.inputValue(), "Unsaved edit");
    const persisted = await readRow();
    assert.equal(persisted.note, otherNote);
    assert.equal(persisted.revision, prior.revision + 1);
    await detail.locator(".ant-modal-close").click();
  }
}
