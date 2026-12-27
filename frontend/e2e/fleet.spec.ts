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

for (const [device, width, height] of [
  ["desktop", 1600, 900],
  ["tablet", 760, 920],
  ["phone", 390, 844],
] as const) {
  test(`paired replay clears the sticky controls on ${device}`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await page.goto("/");
    await page.getByRole("button", { name: "Simulator", exact: true }).click();
    await page.getByRole("button", { name: "Fleet −20%" }).click();
    await page.getByRole("button", { name: "Compare policies" }).click();
    const results = page.locator(".results-area");
    await expect(results.getByRole("heading", { name: /served/ })).toBeVisible();
    // Wait for the application-initiated smooth scroll. Visibility alone cannot
    // detect that the sticky navigation is painted on top of the heading.
    await expect
      .poll(
        () =>
          results.evaluate(async (el) => {
            const tabs = document.querySelector(".insights .op-nav")!;
            const group = tabs.getBoundingClientRect();
            const panel = el.getBoundingClientRect();
            const exportButton = el.querySelector("button")!;
            const icon = exportButton.getBoundingClientRect();
            const hit = document.elementFromPoint(
              icon.left + icon.width / 2,
              icon.top + icon.height / 2,
            );
            const title = el.querySelector("h2")!.getBoundingClientRect();
            const bar = document.querySelector(".sidebar")!.getBoundingClientRect();
            await new Promise<void>((resolve) =>
              requestAnimationFrame(() => requestAnimationFrame(() => resolve())),
            );
            return (
              Math.abs(el.getBoundingClientRect().top - panel.top) < 1 &&
              group.top >= 0 &&
              (innerWidth > 880 || group.top >= bar.bottom - 1) &&
              panel.top >= group.bottom - 1 &&
              title.bottom < innerHeight &&
              exportButton.contains(hit)
            );
          }),
        { timeout: 5000 },
      )
      .toBe(true);
  });
}
