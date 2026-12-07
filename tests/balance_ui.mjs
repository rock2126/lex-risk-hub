import assert from "node:assert/strict";

export async function verifyBalance(page, origin, capture) {
  await page.goto(origin + "/?mode=demo#/hub-balance");
  const report = page.locator(".balance-report");
  const field = (name) => report.getByLabel(name, { exact: true });
  const from = field("开始时间");
  const to = field("结束时间");
  const button = (name) => report.getByRole("button", { name, exact: true });
  const table = report.getByRole("table");
  const records = table.locator("tbody tr").filter({ has: page.locator("td:nth-child(11)") });
  const headers = [
    "时间", "服务器", "账号", "姓名", "订单号", "组", "类型", "CCY", "金额(原币)", "金额(USD)", "备注",
  ];
  const load = async (action, predicate) => {
    const pending = page.waitForResponse((res) => {
      const url = new URL(res.url());
      return url.pathname === "/api/reports/hub-balance/rows" && predicate(url.searchParams);
    });
    await action();
    const res = await pending;
    assert.equal(res.status(), 200);
    return res.json();
  };

  await from.waitFor();
  for (const [label, preset] of [
    [/^当\s*日$/, "today"], [/^近三日$/, "three"], [/^本\s*周$/, "week"],
    [/^本\s*月$/, "month"], [/^近\s*7\s*天$/, "seven"], [/^近\s*30\s*天$/, "thirty"],
  ]) {
    await button(label).click();
    const end = new Date((await to.inputValue()) + "Z");
    const start = new Date(end);
    if (preset === "seven" || preset === "thirty") {
      start.setUTCDate(start.getUTCDate() - (preset === "seven" ? 7 : 30));
    } else {
      start.setUTCHours(0, 0, 0, 0);
      if (preset === "three") start.setUTCDate(start.getUTCDate() - 2);
      if (preset === "week") start.setUTCDate(start.getUTCDate() - ((start.getUTCDay() + 6) % 7));
      if (preset === "month") start.setUTCDate(1);
    }
    assert.equal(await from.inputValue(), start.toISOString().slice(0, 16), String(label));
  }

  // These dates are present in both the portable and full Demo snapshots.
  await from.fill("2026-11-25T21:56");
  await to.fill("2026-12-02T21:56");
  const dates = await load(() => button(/^查\s*询$/).click(), (q) => q.get("fromAt")?.startsWith("2026-11-25T"));
  assert.ok(dates.rows.some((r) => r.amountUsd > 0) && dates.rows.some((r) => r.amountUsd < 0));
  await records.getByText(String(dates.rows[0].dealId), { exact: true }).waitFor();
  const firstTime = dates.rows[0].dealTimeUtc.slice(0, 19).replace("T", " ");
  assert.equal((await records.first().locator("td").first().innerText()).trim(), firstTime);
  assert.deepEqual(
    (await table.getByRole("columnheader").allInnerTexts()).map((s) => s.replace(/[▲▼▴▾↑↓\s]/g, "")),
    headers,
  );
  const colorFor = (row) => records.filter({ hasText: String(row.dealId) }).locator("td").nth(8)
    .evaluate((el) => getComputedStyle(el.firstElementChild || el).color.match(/\d+/g).map(Number));
  const positive = await colorFor(dates.rows.find((r) => r.amountUsd > 0));
  const negative = await colorFor(dates.rows.find((r) => r.amountUsd < 0));
  assert.ok(positive[1] > positive[0] && negative[0] > negative[1]);
  const metric = (id) => report.locator('[data-balance-card="' + id + '"] strong');
  await metric("count").filter({ hasText: dates.total.toLocaleString("en-US") }).waitFor();
  assert.equal(await report.locator(".balance-metric").count(), 9);
  await capture(page, "balance-cash-flows");

  await report.getByRole("combobox", { name: /^服务器/ }).selectOption("MT5-Live-01");
  await report.getByRole("combobox", { name: /^类型/ }).selectOption("deposit");
  await field("备注包含").fill("DEP,missing");
  await field("备注不包含").fill("commission,missing");
  await button(/全部组别/).click();
  const groups = ["real\\SGD\\B", "real\\EUR\\B"];
  for (const group of groups) await page.getByRole("checkbox", { name: group, exact: true }).check();
  await from.click();
  const selected = await load(() => button(/^查\s*询$/).click(), (q) => q.get("kind") === "deposit");
  assert.ok(selected.total > 1 && selected.total === selected.rows.length);
  assert.deepEqual(new Set(selected.rows.map((r) => r.group)), new Set(groups));
  assert.ok(selected.rows.every((r) => r.server === "MT5-Live-01" && r.kind === "deposit" && r.comment.includes("DEP")));
  await records.getByText(String(selected.rows[0].dealId), { exact: true }).waitFor();
  assert.equal(await records.count(), selected.total);
  const net = selected.rows.reduce((sum, r) => sum + r.amountUsd, 0);
  const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
  await report.locator('[data-balance-card="net"] strong[title="' + usd.format(net) + '"]').waitFor();
  assert.equal(await metric("deposit").getAttribute("title"), usd.format(net));
  assert.equal(await metric("withdraw").getAttribute("title"), usd.format(0));
  assert.equal(await metric("internal-net").getAttribute("title"), usd.format(0));
  assert.equal(await metric("count").innerText(), String(selected.total));

  const amountHeader = table.getByRole("columnheader", { name: /金额\s*\(USD\)/ });
  for (const order of ["desc", "asc"]) {
    const sorted = await load(() => amountHeader.getByRole("button").click(), (q) => q.get("directionOrder") === order && q.get("sort") === "amountUsd");
    const amounts = sorted.rows.map((r) => Number(r.amountUsd));
    assert.deepEqual(amounts, [...amounts].sort((a, b) => order === "asc" ? a - b : b - a));
    await records.first().getByText(String(sorted.rows[0].dealId), { exact: true }).waitFor();
  }
  const downloadEvent = page.waitForEvent("download");
  await report.getByText(/导出 CSV/).click();
  const download = await downloadEvent;
  assert.equal(await download.failure(), null);
  const chunks = [];
  for await (const bytes of await download.createReadStream()) chunks.push(bytes);
  const csv = Buffer.concat(chunks).toString("utf8").trim().split(/\r?\n/);
  assert.equal(csv[0], "Time,Server,Account,Name,Order #,Group,Type,CCY,Amount (orig),Amount (USD),Comment");
  assert.equal(csv.length, selected.total + 1);
  for (const r of selected.rows) assert.ok(csv.some((line) => line.includes('"' + r.dealId + '"')));

  // A complete server selection is equivalent to the server filter alone, even
  // when the native group names would exceed the request's count and URI limits.
  const extraGroups = Array.from({ length: 120 }, (_, i) => "acceptance\\long-native-group-name\\trading-desk-" + i);
  assert.ok(extraGroups.join(",").length > 4000);
  const serverOptions = /\/api\/reports\/hub-balance\/options\?[^#]*server=/;
  await page.route(serverOptions, async (route) => {
    const response = await route.fetch();
    const options = await response.json();
    await route.fulfill({ response, json: { ...options, groups: [...options.groups, ...extraGroups] } });
  });
  try {
    await page.reload();
    await report.getByLabel("服务器", { exact: true }).selectOption("MT5-Live-01");
    await button(/全部组别/).click();
    await page.getByRole("checkbox", { name: extraGroups[119], exact: true }).waitFor();
    const choices = page.locator(".balance-group-list").getByRole("checkbox");
    const count = await choices.count();
    await page.getByRole("button", { name: /^全\s*选$/ }).click();
    assert.equal(await page.locator(".balance-group-list input:checked").count(), count);
    await from.click();
    const requests = ["rows", "totals"].map((type) => page.waitForResponse((res) => {
      const url = new URL(res.url());
      return url.pathname === "/api/reports/hub-balance/" + type && url.searchParams.get("server") === "MT5-Live-01";
    }));
    await button(/^查\s*询$/).click();
    for (const response of await Promise.all(requests)) {
      assert.equal(response.status(), 200);
      assert.equal(new URL(response.url()).searchParams.has("groups"), false);
    }
    const exportUrl = new URL(await report.locator(".balance-export").getAttribute("href"), origin);
    assert.equal(exportUrl.searchParams.get("server"), "MT5-Live-01");
    assert.equal(exportUrl.searchParams.has("groups"), false);
  } finally {
    await page.unroute(serverOptions);
  }
}
