import { test, expect, type Page } from "@playwright/test";

const click = (page: Page, name: string) => page.getByRole("button", { name, exact: true }).click();
async function enter(page: Page) {
  await page.goto("/");
  await click(page, "Map explorer");
  await click(page, "Civic");
}
async function read(page: Page, name = "Export analysis") {
  const wait = page.waitForEvent("download");
  await click(page, name);
  const file = await wait;
  return JSON.parse(Buffer.concat(await (await file.createReadStream()).toArray()).toString());
}

test("historical civic map distinguishes record coverage from reported borough totals", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await enter(page);
  const totals = page.getByTestId("city-totals");
  await expect(totals).toContainText("45,568");
  await expect(totals).toContainText("42,688");
  await expect(page.getByText(/2,880 outside the map/)).toBeVisible();
  await page.getByRole("combobox", { name: "Measure", exact: true }).selectOption("injured");
  await expect(totals).toContainText("26,232");
  await expect(totals).toContainText("24,336");
  await click(page, "View Jan 2024");
  await expect(page.getByLabel("Crash month")).toHaveValue("2024-01");
  await expect(page.getByTestId("city-date")).toContainText("Jan 2024");
  const report = await read(page);
  expect(report.monthly[0].selected).toEqual(report.totals.selected);
  expect(report.values).toHaveLength(263);
  await click(page, "Reset civic filters");
  await page.getByLabel("City layer").selectOption("permits");
  await expect(totals).toContainText("18,019");
  await expect(page.getByTestId("city-date")).toContainText("Whole boroughs");
  await expect(page.locator(".domain-pin")).toHaveCount(5);
  await click(page, "Queens · 3,908");
  await expect(totals).toContainText("3,908");
  await expect(page.locator(".civic-panel .mob-scope")).toContainText("Queens");
  const area = await read(page);
  expect(area.support).toBe("borough");
  expect(area.values).toHaveLength(5);
  expect(area.values.every((r: { zone_id: number | null }) => r.zone_id === null)).toBe(true);
  await click(page, "Clear filter");
  await page.getByLabel("Event type or closure").selectOption("Full street closure permits");
  await expect(totals).toContainText("1,275");
  await page.getByRole("combobox", { name: "Measure", exact: true }).selectOption("starts");
  await expect(totals).toContainText("1,377");
  const source = await read(page, "City source receipts · JSON");
  expect(source.release).toEqual(report.release);
  expect(source.layers.permits.multi_month_ids).toBe(5104);
  expect(errors).toEqual([]);
});

test("inventory dates, bounded filters and recovery remain visible on phones", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.route(
    "**/map/civic?*",
    (r) => r.fulfill({ status: 503, json: { detail: "Archive offline" } }),
    { times: 1 },
  );
  await enter(page);
  await click(page, "Retry layer");
  const totals = page.getByTestId("city-totals");
  await expect(totals).toContainText("45,568");
  const choice = page.getByLabel("City layer");
  await choice.selectOption("meters");
  await expect(page.getByTestId("city-date")).toContainText("2026-12-21");
  await expect(page.getByLabel("Crash month")).toHaveCount(0);
  await page.getByLabel("Meter status").selectOption("Active");
  await expect(totals).toContainText("12,798");
  await choice.selectOption("facilities");
  await expect(page.getByTestId("city-date")).toContainText("2026-07-16");
  await page.getByLabel("Facility group").selectOption("SCHOOLS (K-12)");
  await expect(totals).toContainText("3,108");
  await page.locator(".civic-panel .journey-list button").first().click();
  await expect(page.locator(".civic-panel .mob-scope")).not.toContainText("All mapped zones");
  await click(page, "Clear filter");
  await choice.selectOption("blockfaces");
  await page.getByLabel("Vehicle category").selectOption("Commercial Only");
  await expect(totals).toContainText("605");
  await expect(page.locator(".civic-panel a")).toHaveAttribute(
    "href",
    "https://data.cityofnewyork.us/d/e7yp-wx55",
  );
  for (const selector of [".insights", ".explore-tabs", ".civic-panel"]) {
    expect(
      await page.locator(selector).evaluate((e) => e.scrollWidth - e.clientWidth),
    ).toBeLessThanOrEqual(1);
  }
  await click(page, "People");
  await expect(page.getByTestId("census-totals")).toBeVisible();
});

test("inspect the fixed citywide H3 holdout and change assumptions on a phone", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.route(
    "**/api/v1/map/civic/scale-study",
    (r) => r.fulfill({ status: 503, json: { detail: "Study unavailable" } }),
    { times: 1 },
  );
  await enter(page);
  await click(page, "View Jan 2024");
  await click(page, "Compare spatial resolutions");
  const panel = page.locator(".scale-study");
  await expect(panel.getByRole("alert")).toContainText("Study unavailable");
  await panel.getByRole("button", { name: "Retry" }).click();
  await expect(panel.locator(".scale-choice")).toContainText("7,493 mapped June reports");
  await expect(panel.getByRole("row")).toHaveCount(5);
  await expect(panel.getByRole("status")).toContainText("H3 9");
  await expect(panel.locator(".scale-interval")).toContainText("-0.132");
  const mix = panel.getByRole("combobox");
  await mix.selectOption("1");
  await expect(panel.getByRole("status")).toContainText("H3 8");
  await mix.selectOption("4");
  await expect(panel.getByRole("status")).toContainText("H3 10");
  await expect(panel.locator(".scale-choice")).toContainText("H3 9");
  await expect(panel.locator(".scale-interval")).toHaveCount(0);
  await expect(page.getByLabel("Crash month")).toHaveValue("2024-01");
  const exportData = await read(page, "Export location study");
  expect(exportData.choice).toEqual(9);
  expect(exportData.primary_by_day).toHaveLength(30);
  expect(exportData.sensitivity).toHaveLength(4);
  expect(await panel.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  await page.getByLabel("City layer").selectOption("meters");
  await expect(panel).toHaveCount(0);
});
