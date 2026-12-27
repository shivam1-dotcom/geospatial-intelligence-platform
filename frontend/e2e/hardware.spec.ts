import { test, expect, type Page } from "@playwright/test";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";

const click = (page: Page, name: string) => page.getByRole("button", { name, exact: true }).click();
const open = async (page: Page) => {
  await page.goto("/");
  await click(page, "Models");
  await click(page, "Hardware");
};
const grid = (page: Page) => page.getByRole("table", { name: "Median timing ratios" });

test("inspect measured ratios and timings and verify the archived download", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await open(page);
  await expect(grid(page).getByRole("button")).toHaveCount(24);
  await expect(page.getByTestId("hw-selection")).toContainText("104,035 junctions");
  await expect(page.getByText(/0 different site choices/)).toBeVisible();
  await expect(page.locator(".hw-plot .scatterlayer .trace")).toHaveCount(2, { timeout: 45000 });
  await click(page, "Output");
  await page.getByLabel("Include first call").check();
  await expect(page.locator(".hw-plot .scatterlayer .point")).toHaveCount(12);
  await page.getByText(/Recorded values/).click();
  await expect(
    page.getByRole("table", { name: "Measured milliseconds" }).locator("tbody tr"),
  ).toHaveCount(2);
  await click(page, "CPU vs CPU");
  await expect(grid(page).getByRole("button")).toHaveCount(6);
  await expect(page.getByTestId("hw-selection")).toContainText("BallTree faster");
  await click(page, "CPU vs CUDA");
  await page.getByRole("button", { name: /Ridge.*262,144/ }).click();
  await expect(page.getByTestId("hw-selection")).toContainText("sklearn faster");
  await expect(page.getByRole("table", { name: "Runtime and resources" })).toContainText("814.38");
  await click(page, "Review excluded XGBoost run");
  await expect(page.getByText("Prediction check failed")).toBeVisible();
  await expect(page.getByText("Excluded from speed claims")).toBeVisible();
  await expect(page.locator(".hw-plot")).toHaveCount(0);
  const file = page.waitForEvent("download");
  await click(page, "Export analysis");
  const bytes = Buffer.concat(await (await (await file).createReadStream()).toArray());
  const report = JSON.parse(bytes.toString());
  const audit = JSON.parse(readFileSync("../reports/acceleration-audit.json", "utf8"));
  expect(createHash("sha256").update(bytes).digest("hex")).toBe(audit.receipt);
  expect(report.comparisons.find((x: { eligible: boolean }) => !x.eligible)).not.toHaveProperty(
    "median_ratio",
  );
  await click(page, "Benchmarks");
  await expect(page.getByText("Model comparison", { exact: true })).toBeVisible();
  await expect(page.locator(".map-host")).toBeVisible();
  expect(errors).toEqual([]);
});

test("retry a failed study on mobile and withhold a damaged receipt", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.route(
    "**/api/v1/experiments/acceleration",
    (r) => r.fulfill({ status: 503, json: { detail: "Trial unavailable" } }),
    { times: 1 },
  );
  await open(page);
  await expect(page.locator(".hw-visible").getByRole("alert")).toContainText("Trial unavailable");
  await expect(page.getByRole("button", { name: "Export analysis" })).toBeDisabled();
  await click(page, "Retry study");
  await expect(grid(page)).toBeVisible();
  await grid(page)
    .getByRole("button", { name: /Rolling demand.*17,468/ })
    .click();
  await expect(page.getByTestId("hw-selection")).toContainText("17,468 city frames");
  await expect(page.locator(".hw-plot .scatterlayer .trace")).toHaveCount(2);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(376);
  expect(
    await page.locator(".insights").evaluate((el) => el.scrollWidth - el.clientWidth),
  ).toBeLessThanOrEqual(1);
  let downloaded = false;
  page.on("download", () => {
    downloaded = true;
  });
  await page.route("**/api/v1/experiments/acceleration/receipt", (r) =>
    r.fulfill({ status: 200, json: { valid: false } }),
  );
  await click(page, "Download original JSON");
  await expect(page.locator(".hw-aside").getByRole("alert")).toContainText(
    "did not match its receipt",
  );
  expect(downloaded).toBe(false);
});
