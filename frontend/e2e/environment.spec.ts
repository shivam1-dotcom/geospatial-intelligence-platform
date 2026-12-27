import { test, expect, type Page } from "@playwright/test";

const button = (p: Page, name: string) => p.getByRole("button", { name, exact: true });
const select = (p: Page, name: string) => p.getByRole("combobox", { name, exact: true });

async function download(p: Page) {
  const file = p.waitForEvent("download");
  await button(p, "Export analysis").click();
  return JSON.parse(
    Buffer.concat(await (await (await file).createReadStream()).toArray()).toString(),
  );
}

test("offline heat study retries, locates land, changes coverage and exports exact counts", async ({
  page,
  request,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route(
    "**/environment/study",
    (r) => r.fulfill({ status: 503, json: { detail: "Unavailable study" } }),
    { times: 1 },
  );
  await page.goto("/");
  await button(page, "Environment").click();
  await button(page, "Retry study").click();
  const heading = page.locator(".domain-heading");
  const summary = page.getByTestId("heat-comparison");
  await expect(summary).toContainText("166,121");
  await expect(heading).toContainText("2023-09-01");
  const layer = select(page, "Map layer");
  await layer.selectOption("residual_c");
  await expect(heading).toContainText("Filtered residual");
  const map = page.locator(".map-host");
  const box = (await map.boundingBox())!;
  await map.click({ position: { x: box.width / 2 - 33, y: box.height / 2 - 69 } });
  await expect(page.getByTestId("environment-tract")).toContainText("Manhattan");
  await select(page, "Uncertainty cap").selectOption("3");
  await expect(layer).toHaveValue("surface_c");
  await expect(page.getByTestId("environment-stats")).toContainText("10.2%");
  await select(page, "Landsat date").selectOption("2024");
  await select(page, "Tract area").selectOption("Brooklyn");
  await page.getByRole("slider", { name: "Uniform shift" }).fill("-1.5");
  await layer.selectOption("after");
  await expect(heading).toContainText("Scenario count");
  await expect(summary).toContainText("-1.5°C");
  await expect(page.getByTestId("environment-tract")).toHaveCount(0);
  const data = await download(page);
  expect(data.request).toEqual({
    layer: "heat",
    borough: "Brooklyn",
    year: 2024,
    offset_c: -1.5,
    qa: 3,
    cutoff_c: 35,
  });
  expect(data.context_year).toEqual(2023);
  expect(data.map.field).toEqual("after");
  const counterpart = await (
    await request.post("/api/v1/environment/study", { data: data.request })
  ).json();
  expect(data.summary).toEqual(counterpart.summary);
  expect(data.fields.after).toEqual(counterpart.fields.after);
  expect(data.summary.after).toBeLessThanOrEqual(data.summary.before);
  expect(errors).toEqual([]);
});

test("site and gauge charts preserve missing days and separate historical forecasts", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  await button(page, "Environment").click();
  await button(page, "Air").click();
  const panel = page.locator(".env-panel");
  const chart = page.getByRole("img", { name: "Station history" });
  await expect(chart).toBeVisible();
  await button(page, "Jun 7, 2023").click();
  await expect(panel).toContainText("Observations only");
  await expect(panel).toContainText("146.8");
  await select(page, "Estimation method").selectOption("ordinary_kriging");
  await expect(panel).toContainText("Experimental covariance");
  await select(page, "Monitor").selectOption({ index: 2 });
  await expect(chart).toBeVisible();
  const box = (await chart.boundingBox())!;
  await chart.click({ position: { x: box.width / 2, y: box.height / 2 } });
  await expect(page.getByLabel("Observation day")).toHaveValue("2023-05-23");
  await chart.press("End");
  await chart.press("ArrowLeft");
  await chart.press("Enter");
  await expect(page.getByLabel("Observation day")).toHaveValue("2023-05-22");
  await button(page, "Rain").click();
  await expect(panel).toContainText("Archived IFS");
  await expect(page.locator(".domain-pin")).toHaveCount(4);
  await select(page, "Map layer").selectOption("probability");
  await expect(page.locator(".domain-heading")).toContainText("Chance");
  await page.locator(".domain-pin").nth(1).click();
  await expect(chart).toBeVisible();
  const d = await download(page);
  expect(d.history.station.id).toEqual(d.station);
  expect(d.history.last).toEqual("2025-10-30");
  expect(d.history.series.ifs).toHaveLength(31);
  await button(page, "Aug 6, 2024").click();
  await expect(panel).toContainText("52.8");
  await expect(page.locator(".domain-pin")).toHaveCount(5);
  await button(page, "Previous measurement day").click();
  await expect(page.getByLabel("Observation day")).toHaveValue("2024-08-05");
  await page.getByLabel("Observation day").fill("2022-12-31");
  await expect(panel).toContainText("Choose a day between");
  await expect(button(page, "Export analysis")).toBeDisabled();
  expect(errors).toEqual([]);
});

test("mobile terrain validation, episode filter, sensitivity and park proximity", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await button(page, "Environment").click();
  await button(page, "Flood").click();
  const panel = page.locator(".env-panel"),
    stats = page.getByTestId("environment-stats");
  await expect(stats).toContainText("580");
  await expect(panel).toContainText("2.91 points");
  await select(page, "Site type").selectOption("non_tidal");
  await expect(stats).toContainText("11 / 51");
  await panel.getByText("How well does terrain rank sites?").click();
  await expect(panel).toContainText("0.536");
  await select(page, "Map layer").selectOption("seam_change");
  await expect(page.locator(".domain-heading")).toContainText("Tile sensitivity");
  await panel.getByText("Recorded episodes · GMT").click();
  await expect(panel.locator(".env-table tbody tr").first()).toBeVisible();
  await page.getByRole("slider", { name: "Terrain threshold" }).fill("100");
  await expect(stats.locator("strong").first()).toHaveText("0");
  await button(page, "Parks").click();
  await expect(page.locator(".domain-key")).toContainText("Park area");
  await expect(stats).toContainText("90.4%");
  await page.getByLabel("Exclude parks").check();
  await expect(stats).toContainText("90.3%");
  await page.getByLabel("Show park polygons").uncheck();
  await expect(page.locator(".domain-key")).not.toContainText("Park area");
  await select(page, "Distance from a park").selectOption("300");
  await expect(panel).toContainText("Within 300 m");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  ).toBeTruthy();
});
