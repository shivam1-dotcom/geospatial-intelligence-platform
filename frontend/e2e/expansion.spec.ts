import { expect, test, type Page } from "@playwright/test";
function actions(page: Page) {
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  const exportData = async () => {
    const download = page.waitForEvent("download");
    await button("Export analysis").click();
    return JSON.parse(
      Buffer.concat(await (await (await download).createReadStream()).toArray()).toString(),
    );
  };
  return { button, exportData };
}

test("coverage adds each resident once across proposed sites, boroughs and maps", async ({
  page,
}) => {
  test.setTimeout(120000);
  const issues: string[] = [];
  page.on("pageerror", (e) => issues.push(e.message));
  await page.goto("/");
  const { button, exportData } = actions(page);
  await button("Simulator").click();
  await button("Facilities").click();
  await expect(page.getByRole("heading", { name: "Facility access" })).toBeVisible();
  await expect(page.locator(".domain-pin")).toHaveCount(3);
  await expect(page.locator(".region-field")).toBeVisible();
  await expect(page.getByText("No gain", { exact: true })).toBeVisible();
  await expect(page.locator(".attribution")).toContainText("ACS 2018–22");
  const labels = page.locator(".map-label");
  await expect(labels.first()).toBeVisible();
  const overlaps = await labels.evaluateAll((nodes) => {
    const boxes = nodes.map((node) => node.getBoundingClientRect());
    return boxes.some((a, i) =>
      boxes
        .slice(i + 1)
        .some((b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom),
    );
  });
  expect(overlaps).toBe(false);
  const data = await exportData();
  const c = data.study.result;
  expect(c.sets_evaluated).toBe(9880);
  expect(c.city.scenario.within - c.city.baseline.within).toBeCloseTo(c.city.gained);
  expect(
    c.proposed.reduce((n: number, s: { unique_gain: number }) => n + s.unique_gain, 0) + c.overlap,
  ).toBeCloseTo(c.city.gained);
  expect(
    Math.abs(
      data.tracts.reduce(
        (n: number, t: { gain: number | null; supported_residents: number }) =>
          n + (t.gain ?? 0) * t.supported_residents,
        0,
      ) - c.city.gained,
    ),
  ).toBeLessThan(c.city.population * 0.000005 + 2);
  expect(c.delayed.scenario.within).toBeLessThanOrEqual(c.city.scenario.within);
  await expect(
    page.getByRole("table", { name: "Coverage by home borough" }).locator("tbody tr"),
  ).toHaveCount(5);
  await button("Before").click();
  await expect(page.getByText("None reached", { exact: true })).toBeVisible();
  await expect(page.locator(".domain-pin")).toHaveCount(0);
  await button("After").click();
  await expect(page.locator(".domain-pin")).toHaveCount(3);
  await button("Delivery hub").click();
  await expect(page.locator(".domain-pin")).toHaveCount(1);
  await page.getByLabel("Search area").selectOption("Queens");
  await page.getByLabel("Required junction").selectOption({ index: 1 });
  const fixed = Number(await page.getByLabel("Required junction").inputValue());
  await expect(button("Export analysis")).toBeDisabled();
  await button("Compare access").click();
  await expect(page.locator(".domain-pin")).toHaveCount(1);
  const hub = await exportData();
  expect(hub.study.direction).toBe("outbound");
  expect(hub.study.result.proposed[0].id).toBe(fixed);
  expect(hub.study.result.city.population).toEqual(c.city.population);
  await button("Fleet shocks").click();
  await expect(page.locator(".timeline")).toBeVisible();
  expect(issues).toEqual([]);
});

test("phone handles an infeasible EV budget and delayed access", async ({ page }) => {
  test.setTimeout(120000);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  const { button, exportData } = actions(page);
  await button("Simulator").click();
  await button("Facilities").click();
  await button("EV charging").click();
  await page.getByLabel("Add sites").selectOption("2");
  await page.getByText("Budget and travel delays", { exact: true }).click();
  await page.getByLabel("USD per site / mo").fill("400");
  await page.getByLabel("Budget (USD / mo)").fill("799");
  await button("Compare access").click();
  await expect(page.locator(".insights").getByRole("alert")).toContainText(
    "No set of the requested size",
  );
  await expect(page.getByRole("table", { name: "Citywide access comparison" })).toHaveCount(0);
  await page.getByLabel("Budget (USD / mo)").fill("800");
  await page.getByRole("slider", { name: /Delay test/ }).press("ArrowRight");
  await button("Compare access").click();
  await expect(page.getByRole("table", { name: "Delayed access comparison" })).toBeVisible();
  await expect(page.locator(".domain-pin")).toHaveCount(2);
  const data = await exportData();
  expect(data.study.request.business).toBe("charging");
  expect(data.study.request.delay_factor).toBeCloseTo(1.3);
  expect(data.study.result.monthly_cost).toBe(800);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  ).toBeTruthy();
});

test("road closure comparison retains endpoints and exports both path geometries", async ({
  page,
}) => {
  test.setTimeout(120000);
  await page.goto("/");
  const { button, exportData } = actions(page);
  await button("Simulator").click();
  await button("Road closure").click();
  await button("Find routes").click();
  await page.locator("summary").filter({ hasText: "Test a closure or delay" }).click();
  const close = page.locator(".road-step").getByRole("button", { name: /^Close / });
  const count = await close.count();
  expect(count).toBeGreaterThan(1);
  await close.nth(Math.floor(count / 2)).click();
  await button("Find routes").click();
  await expect(page.getByRole("table", { name: "Road disruption comparison" })).toBeVisible();
  const data = await exportData();
  const { baseline, request, result } = data;
  expect(baseline.request.start).toEqual(request.start);
  expect(baseline.request.end).toEqual(request.end);
  expect(baseline.request.scenario.closed).toEqual([]);
  expect(request.scenario.closed).toHaveLength(1);
  for (const r of [baseline.result, result])
    expect(r.routes[0].geometry.coordinates.length).toBeGreaterThan(1);
  expect(
    result.routes[0].steps.some((s: { way: number }) => s.way === request.scenario.closed[0]),
  ).toBeFalsy();
  expect(result.routes[0].seconds).toBeGreaterThanOrEqual(baseline.result.routes[0].seconds);
  await button("Clear disruption").click();
  await expect(page.getByRole("table", { name: "Road disruption comparison" })).toHaveCount(0);
});

test("a superseded solver retry never overwrites the current facility", async ({ page }) => {
  test.setTimeout(90000);
  const requests: string[] = [];
  let activeRetries = 0;
  await page.route("**/api/v1/simulation/facilities", async (intercepted) => {
    const business = intercepted.request().postDataJSON().business;
    requests.push(business);
    if (business === "hospital" || (business === "hub" && activeRetries++ === 0)) {
      await intercepted.fulfill({
        status: 429,
        headers: { "Retry-After": "1" },
        json: { detail: "Location solver busy. Retry shortly." },
      });
      return;
    }
    await intercepted.continue();
  });
  await page.goto("/");
  const { button, exportData } = actions(page);
  await button("Simulator").click();
  await button("Facilities").click();
  await expect.poll(() => requests.length, { intervals: [30] }).toBe(1);
  await button("Delivery hub").click();
  await expect(page.locator(".domain-pin")).toHaveCount(1);
  const data = await exportData();
  expect(data.study.request.business).toBe("hub");
  expect(requests).toEqual(["hospital", "hub", "hub"]);
  await expect(page.locator(".insights").getByRole("alert")).toHaveCount(0);
});
