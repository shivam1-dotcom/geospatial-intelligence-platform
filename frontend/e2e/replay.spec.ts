import { test, expect, type Page } from "@playwright/test";
const button = (p: Page, name: string) => p.getByRole("button", { name, exact: true });
const issue = (p: Page) => p.getByTestId("replay-issue");
const quarter = (p: Page) => p.getByRole("combobox", { name: "Quarter", exact: true });
async function exported(page: Page) {
  const download = page.waitForEvent("download");
  await button(page, "Export analysis").click();
  const file = await download;
  return JSON.parse(Buffer.concat(await (await file.createReadStream()).toArray()).toString());
}

test("replay a delayed TLC release, stream a clock change and export only issue-time information", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  await button(page, "Replay").click();
  await expect(issue(page)).toContainText("18:00");
  await expect(page.getByRole("img", { name: "Simulated shuttle position" })).toHaveCount(1);
  await page.getByLabel("Replay date").fill("2024-06-18");
  await expect(page.locator(".rp-when")).toContainText("Jun 18, 2024");
  await quarter(page).selectOption({ label: "00:30" });
  await expect(issue(page)).toContainText("00:30");
  const evidence = page.getByTestId("released-evidence");
  await expect(evidence.locator(".rp-evidence strong").first()).toHaveText("587");
  await expect(evidence).toContainText("00:00 – 00:15");
  await page.getByRole("combobox", { name: "Forecast model", exact: true }).selectOption("xgboost");
  await page.getByRole("combobox", { name: "Horizon", exact: true }).selectOption("60");
  await expect(evidence).toContainText("XGBoost");
  await expect(evidence).toContainText("00:30 + 60 min");
  const item = await exported(page);
  expect(item.frame.historical).toBe(true);
  expect(item.frame.released.pickups.reduce((x: number, y: number) => x + y, 0)).toBe(587);
  expect(item.frame.actual).toBeUndefined();
  expect(Date.parse(item.frame.forecast.observed_through)).toBe(
    Date.parse(item.frame.released.end),
  );
  expect(item.frame.forecast.model).toBe("xgboost");
  expect(item.frame.vehicle.simulated).toBe(true);
  await button(page, "Forward one quarter").click();
  await expect(evidence.locator(".rp-evidence strong").first()).toHaveText("435");
  await button(page, "Back one quarter").click();
  await expect(issue(page)).toContainText("00:30");
  for (const speed of ["1", "10", "60", "360"]) {
    await button(page, speed + "×").click();
    await expect(button(page, speed + "×")).toHaveAttribute("aria-pressed", "true");
  }
  await button(page, "Play replay").click();
  await expect(button(page, "Pause replay")).toBeVisible();
  await expect(issue(page)).toContainText("00:45");
  await button(page, "Pause replay").click();
  await expect(button(page, "Play replay")).toBeVisible();
  await page.getByRole("combobox", { name: "Map layer", exact: true }).selectOption("expected");
  await expect(page.locator(".domain-heading")).toContainText("Issued forecast");
  await page.locator(".rp-ranking button").first().click();
  await expect(evidence).toContainText("Nominal 90% interval");
  await button(page, "Clear zone").click();
  await page.getByRole("combobox", { name: "Map layer", exact: true }).selectOption("traffic");
  await expect(page.locator(".domain-key")).toContainText("30 mph and up");
  await page.getByLabel("Simulated GPS").uncheck();
  await expect(page.locator(".rp-marker")).toHaveCount(0);
  await page.getByLabel("Simulated GPS").check();
  await button(page, "Fit route").click();
  expect(errors).toEqual([]);
});

test("mobile civil date selection respects the spring clock gap and unavailable layers", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await button(page, "Replay").click();
  await page.getByLabel("Replay date").fill("2024-03-10");
  await expect(quarter(page).locator("option")).toHaveCount(92);
  await quarter(page).selectOption({ label: "01:45" });
  await expect(issue(page)).toContainText("01:45 EST");
  await button(page, "Forward one quarter").click();
  await expect(issue(page)).toContainText("03:00 EDT");
  await page.getByRole("combobox", { name: "Map layer", exact: true }).selectOption("expected");
  await expect(page.locator(".domain-heading")).toContainText("Unavailable");
  await expect(page.getByTestId("released-evidence")).toContainText("Archived forecasts start");
  expect(
    await page.locator(".rp-panel").evaluate((e) => e.scrollWidth - e.clientWidth),
  ).toBeLessThan(2);
  await button(page, "Overview").click();
  await expect(page.getByLabel("Historical playback")).toBeVisible();
});
