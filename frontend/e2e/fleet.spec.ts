import { test, expect } from "@playwright/test";

test("dispatch conserves stock and stale allocations disappear", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Fleet", exact: true }).click();
  await page.getByLabel("Available vehicles").fill("850");
  await page.getByRole("button", { name: "Plan allocation" }).click();
  await expect(page.getByRole("heading", { name: "850 cars allocated" })).toBeVisible();
  await expect(page.locator(".legend")).toContainText("Allocated vehicles");
  await page.getByRole("button", { name: "Compare in simulator" }).click();
  await page.getByRole("button", { name: "Rain scenario" }).click();
  await expect(page.getByLabel("Time multiplier")).toHaveValue("1.4");
  await expect(page.locator(".legend")).toContainText("Forecast pickups");
  const response = page.waitForResponse((r) => r.url().endsWith("/simulation/compare"));
  await page.getByRole("button", { name: "Compare policies" }).click();
  const outcome = await (await response).json();
  await expect(page.locator(".policy-results tbody tr")).toHaveCount(5);
  expect(outcome.allocation.allocated.reduce((a: number, b: number) => a + b, 0)).toBe(850);
  expect(outcome.parameters.volume_multiplier).toBe(1.2);
  await page.getByRole("button", { name: "Next interval" }).click();
  await expect(page.locator(".legend")).toContainText("Forecast pickups");
  await expect(page.locator(".policy-results")).toHaveCount(0);
  await page.getByText("Coverage, travel and costs").click();
  await page.getByLabel("Min cars per zone").fill("50");
  await page.getByRole("button", { name: "Compare policies" }).click();
  await expect(page.locator(".insights").getByRole("alert")).toContainText("Infeasible");
});

test("scenario and reference are exported with the model and request", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Simulator", exact: true }).click();
  await page.getByRole("button", { name: "Fleet −20%" }).click();
  await page.getByRole("button", { name: "Compare policies" }).click();
  await expect(page.locator(".reference tbody tr").first()).toContainText("1,500");
  await expect(page.locator(".reference tbody tr").first()).toContainText("1,200");
  await page.getByRole("button", { name: "Open report" }).click();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: /reproducible report/ }).click();
  const file = await download;
  const data = JSON.parse(
    Buffer.concat(await (await file.createReadStream()).toArray()).toString(),
  );
  expect(data.citywide_fleet.allocation.vehicles).toBe(1200);
  expect(data.request.scenario.reference_vehicles).toBe(1500);
  expect(data.zones).toHaveLength(263);
  const brief = page.waitForEvent("download");
  await page.getByRole("button", { name: /analytical brief/ }).click();
  const content = Buffer.concat(
    await (await (await brief).createReadStream()).toArray(),
  ).toString();
  expect(content).toContain(data.id);
});
