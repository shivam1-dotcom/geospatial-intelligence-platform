import { test, expect } from "@playwright/test";

test("street routing, restrictions, nearest facility, travel-time area and assignments", async ({
  page,
}) => {
  test.setTimeout(120000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  await button("Routes").click();
  await expect(page.getByRole("heading", { name: "Route planner" })).toBeVisible();
  await expect(page.locator(".attribution")).toContainText("OpenStreetMap");
  await expect(button("Find routes")).toBeEnabled();
  const response = page.waitForResponse((r) => r.url().endsWith("/routes/directions"));
  await button("Find routes").click();
  const first = await (await response).json();
  expect(first.routes[0].seconds).toBeGreaterThan(0);
  await expect(page.locator(".results-area")).toContainText("Best path");
  await expect(page.locator(".domain-layer polyline").first()).toBeVisible();
  await expect(page.locator(".street-name").first()).toBeVisible();
  await page.getByText("Test a closure or delay").click();
  await page
    .getByRole("button", { name: /^Delay / })
    .first()
    .click();
  await expect(button("Clear disruption")).toBeVisible();
  await button("Find routes").click();
  await expect(page.locator(".results-area")).toContainText("Best path change");
  const saving = page.waitForEvent("download");
  await button("Export analysis").click();
  const file = await saving;
  const saved = JSON.parse(
    Buffer.concat(await (await file.createReadStream()).toArray()).toString(),
  );
  expect(saved.result.network).toBe(first.network);
  expect(saved.result.routes[0].seconds).toBeGreaterThanOrEqual(first.routes[0].seconds);
  expect(Object.keys(saved.request.scenario.delays)).toHaveLength(1);
  await button("Clear disruption").click();
  await button("Nearest").click();
  await button("Find facilities").click();
  await expect(page.locator(".results-area")).toContainText("mapped features eligible");
  await button("Reach").click();
  await button("Map reach").click();
  await expect(page.locator(".results-area")).toContainText("H3 cells");
  await expect(page.locator(".domain-layer path").first()).toBeVisible();
  await button("Tour").click();
  await button("Optimize tour").click();
  await expect(page.locator(".results-area")).toContainText("selected");
  await expect(page.locator(".results-area")).toContainText("Greedy");
  await page.getByLabel("Units per vehicle").fill("1");
  await button("Optimize tour").click();
  await expect(page.locator(".results-area")).toContainText("No feasible plan");
  await button("Overview").click();
  await expect(page.locator(".legend")).toContainText("Recorded pickups");
  expect(errors).toEqual([]);
});

test("phone can pick a destination and preserve the result when expanding the map", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("button", { name: "Routes", exact: true }).click();
  const map = page.locator(".map-host");
  await page.getByRole("button", { name: "Pick B on map" }).click();
  await map.click({ position: { x: 152, y: 210 } });
  await expect(page.locator(".route-form")).toContainText("Map point B");
  await page.getByRole("button", { name: "Find routes" }).click();
  await expect(page.locator(".results-area")).toContainText("Best path");
  await page.getByLabel("Expand map").click();
  await expect(page.locator(".insights")).toBeHidden();
  await page.getByLabel("Expand map").click();
  await expect(page.locator(".results-area")).toContainText("Best path");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  ).toBeTruthy();
});
