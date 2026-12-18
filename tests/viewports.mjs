import assert from "node:assert/strict";

// A wide table may scroll inside its panel. The entire document must fit the viewport.
export async function checkWidths(page, route, widths) {
  const initial = page.viewportSize();
  try {
    for (const width of widths) {
      await page.setViewportSize({ width, height: width > 800 ? 980 : 845 });
      await page.evaluate(() => new Promise((done) =>
        requestAnimationFrame(() => requestAnimationFrame(() => done()))));
      const result = await page.evaluate(() => {
        const root = document.documentElement;
        const content = document.querySelector("main")?.innerText.trim() || "";
        return {
          extra: root.scrollWidth - root.clientWidth,
          blank: content.length < 10,
          invalid: /\bNaN\b|\bInfinity\b|页面加载失败|\ufffd/.test(content),
        };
      });
      assert.ok(result.extra <= 1 && !result.invalid && !result.blank,
        route + " at " + width + "px " + JSON.stringify(result));
    }
  } finally {
    await page.setViewportSize(initial);
  }
}
