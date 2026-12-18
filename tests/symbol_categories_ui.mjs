import assert from "node:assert/strict";

export async function verifySymbolCategories(
  page,
  origin,
  capture,
  writable = false
) {
  await page.goto(origin + "/?mode=demo#/symcat");
  const panel = page.locator(".symbol-categories");
  const input = panel.getByRole("textbox", { name: "测试品种" });
  await panel.getByText("XAU*", { exact: true }).first().waitFor();
  assert.deepEqual(
    await panel.locator("thead").first().locator("th").allTextContents(),
    ["ID", "优先级", "匹配模式", "分类", "更新时间", "操作"]
  );
  await input.fill("xauusd.b");
  await input.press("Enter");
  await panel.getByRole("status").filter({ hasText: "Metals" }).waitFor();
  assert.match(await panel.getByRole("status").innerText(), /XAU\*.*10/);
  await capture(page, "symbol-categories");
  await input.fill("UNKNOWN_CAT_TEST");
  await input.press("Enter");
  await panel.getByRole("status").filter({ hasText: "未命中映射" }).waitFor();
  await panel.getByRole("button", { name: "新增映射" }).click();
  const dialog = page.getByRole("dialog");
  assert.equal(await dialog.getByRole("spinbutton").inputValue(), "100");
  await dialog.getByText(/数字越小越先匹配/).waitFor();
  const category = dialog.getByRole("combobox", { name: /分类/ });
  await category.click();
  const choices = page.locator(
    ".ant-select-dropdown:visible .ant-select-item-option-content"
  );
  for (const name of ["Forex", "Indices", "Metals"]) {
    await choices.filter({ hasText: new RegExp("^" + name + "$") }).waitFor();
  }
  assert.equal(
    await choices.filter({ hasText: /^(FX_JPY|CRYPTO)$/ }).count(),
    0
  );
  await category.fill("made_up_bucket");
  await page.locator(".ant-select-dropdown:visible .ant-empty").waitFor();
  await category.press("Enter");
  assert.equal(await dialog.locator(".ant-select-selection-item").count(), 0);
  await category.fill("met");
  await choices.filter({ hasText: /^Metals$/ }).click();
  assert.equal(
    await dialog.locator(".ant-select-selection-item").innerText(),
    "Metals"
  );
  await capture(page, "symbol-category-form");
  if (!writable) {
    await dialog.getByRole("button", { name: /取\s*消/ }).click();
    return;
  }
  await dialog.getByLabel("品种匹配模式").fill("QA_UI_*");
  await dialog.getByRole("button", { name: /保\s*存/ }).click();
  const row = panel.getByRole("row").filter({ hasText: "QA_UI_*" });
  await row.getByText("Metals", { exact: true }).waitFor();
  await row.getByRole("button", { name: /编\s*辑/ }).click();
  // The option list is fetched again on edit. Wait for the accessible control
  // to be enabled before clicking, including on slow connections.
  await dialog.locator(".ant-select:not(.ant-select-disabled) .ant-select-selector").click();
  await choices.filter({ hasText: /^Forex$/ }).click();
  await dialog.getByRole("button", { name: /保\s*存/ }).click();
  await row.getByText("Forex", { exact: true }).waitFor();
  await panel.getByRole("button", { name: /刷\s*新/ }).click();
  await row.getByRole("button", { name: /删\s*除/ }).click();
  await dialog.getByText(/QA_UI_\* → Forex/).waitFor();
  await dialog.getByRole("button", { name: /删\s*除/ }).click();
  await row.waitFor({ state: "detached" });
}
