import { test, expect, type Page } from "@playwright/test";
const click = (p: Page, name: string) => p.getByRole("button", { name, exact: true }).click();
async function evidence(page: Page) {
  const download = page.waitForEvent("download");
  await click(page, "Export analysis");
  return JSON.parse(
    Buffer.concat(await (await (await download).createReadStream()).toArray()).toString(),
  );
}

test("replay both activated models, and inspect the actual rollback journal", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (err) => errors.push(err.message));
  await page.goto("/");
  await click(page, "Models");
  await click(page, "Registry");
  const row = page.getByTestId("native-served");
  await expect(row).toContainText("Forecast pickups", { timeout: 60000 });
  await expect(page.getByText("v1 · Rolled back")).toBeVisible();
  const zone = page.getByRole("combobox", { name: "Inspect a taxi zone" });
  await zone.selectOption("132");
  await expect(row).toContainText("90% interval");
  const a = await evidence(page);
  expect(a.issuance.active).toBeTruthy();
  expect(a.issuance.frames[0].actual).toBeUndefined();
  expect(a.issuance.frames[0].forecast).toHaveLength(263);
  await page.getByRole("combobox", { name: "Model version" }).selectOption({ index: 1 });
  await expect(page.locator(".domain-heading")).toContainText("v1");
  const b = await evidence(page);
  expect(b.issuance.active).toBeFalsy();
  expect(b.issuance.frames[0].index).toEqual(a.issuance.frames[0].index);
  expect(b.issuance.frames[0].forecast).not.toEqual(a.issuance.frames[0].forecast);
  await click(page, "Next forecast issue");
  await expect(row).toContainText("Forecast pickups");
  expect((await evidence(page)).issuance.frames[0].index).toEqual(b.issuance.frames[0].index + 1);
  await click(page, "Benchmarks");
  await expect(page.getByText("Model comparison", { exact: true })).toBeVisible();
  expect(errors).toEqual([]);
});

test("monitor coverage, map bias, and check short windows on a phone", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await click(page, "Models");
  await click(page, "Monitoring");
  await expect(page.getByTestId("operational-kpis")).toContainText("88.27%");
  await expect(page.locator(".op-rank button").first()).toContainText("LaGuardia");
  await page.locator(".op-rank button").first().click();
  await expect(page.getByTestId("zone-health")).toContainText("66.96%");
  await click(page, "Jun 8 – Jun 14");
  await expect(page.getByTestId("operational-kpis")).toContainText("91.09%");
  await page.getByRole("combobox", { name: "Zone metric" }).selectOption("bias");
  await expect(page.locator(".domain-heading")).toContainText("Forecast bias");
  await click(page, "Jun 29 – Jun 30");
  await expect(page.getByText(/Too few dates to estimate/)).toBeVisible();
  await expect(page.getByRole("img", { name: "Daily mean absolute error" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(392);
  const payload = await evidence(page);
  expect(payload.monitoring.periods).toHaveLength(5);
  expect(payload.metric).toEqual("bias");
  expect(payload.selected).toBe(138);
  expect(payload.window).toBe("2024-06-29");
});
