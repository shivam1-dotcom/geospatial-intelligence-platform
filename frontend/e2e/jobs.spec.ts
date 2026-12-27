import { test, expect, type Page } from "@playwright/test";
import { createHash } from "node:crypto";

const click = (p: Page, name: string) => p.getByRole("button", { name, exact: true }).click();
async function result(page: Page, kind: string) {
  const row = page.locator(".job-row.focused");
  await expect(row).toContainText("succeeded", { timeout: 90000 });
  const download = page.waitForEvent("download");
  const button = row.getByRole("button", { name: "Download " + kind + " result" });
  const label = await button.getAttribute("title");
  await button.click();
  const bytes = Buffer.concat(await (await (await download).createReadStream()).toArray());
  expect("SHA-256 " + createHash("sha256").update(bytes).digest("hex")).toEqual(label);
  return JSON.parse(bytes.toString());
}

test("queue an analytical brief and reuse the same artifact", async ({ page }) => {
  await page.goto("/");
  await click(page, "Reports");
  await click(page, "Background jobs");
  await click(page, "Queue report");
  const report = await result(page, "Report");
  expect(report.zones).toHaveLength(263);
  const count = await page.getByTestId("job-row").count();
  await click(page, "Queue report");
  expect((await result(page, "Report")).id).toEqual(report.id);
  expect(await page.getByTestId("job-row").count()).toEqual(count);
  await click(page, "Download now");
  await expect(page.getByRole("button", { name: /analytical brief/ })).toBeVisible();
});

test("monitor batch completion on a small screen", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await click(page, "Reports");
  await click(page, "Background jobs");
  await page.getByLabel("Analysis", { exact: true }).selectOption("forecast");
  await page.getByLabel("Issue times", { exact: true }).selectOption("12");
  await click(page, "Queue forecast batch");
  const data = await result(page, "Forecast batch");
  expect(data.frames).toHaveLength(12);
  expect(data.frames[11].forecast).toHaveLength(263);
  expect(data.frames[11].index).toBe(data.frames[0].index + 11);
  expect(data.frames[0].actual).toBeUndefined();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(392);
});

test("run a shared policy comparison with applied parameters", async ({ page }) => {
  await page.goto("/");
  await click(page, "Fleet");
  await page.getByLabel("Available vehicles").fill("945");
  await click(page, "Plan allocation");
  await expect(page.getByRole("heading", { name: "945 cars allocated" })).toBeVisible();
  await click(page, "Reports");
  await click(page, "Background jobs");
  await page.getByLabel("Analysis", { exact: true }).selectOption("simulation");
  await click(page, "Queue simulation");
  const run = await result(page, "Simulation");
  expect(run.parameters.vehicles).toEqual(945);
  expect(run.comparison.results).toHaveLength(5);
  expect(run.allocation.allocated.reduce((x: number, y: number) => x + y, 0)).toEqual(945);
});

test("withhold a download if the received bytes do not match the job", async ({ page }) => {
  await page.goto("/");
  await click(page, "Reports");
  await click(page, "Background jobs");
  await click(page, "Queue report");
  const row = page.locator(".job-row.focused");
  await expect(row).toContainText("succeeded", { timeout: 90000 });
  let saved = false;
  page.on("download", () => {
    saved = true;
  });
  await page.route("**/api/v1/jobs/*/result", (route) =>
    route.fulfill({ status: 200, json: { incomplete: true } }),
  );
  await row.getByRole("button", { name: "Download Report result" }).click();
  await expect(page.getByText(/did not match its receipt/)).toBeVisible();
  expect(saved).toBe(false);
});

test("keep an accepted job if history is throttled, retry only reads", async ({ page }) => {
  await page.goto("/");
  await click(page, "Reports");
  await click(page, "Background jobs");
  await expect(page.getByRole("button", { name: "Queue report" })).toBeEnabled();
  await expect(page.getByText("Checking jobs…")).toHaveCount(0);
  let submissions = 0;
  let throttledAt = 0;
  let refreshedAt = 0;
  await page.route("**/api/v1/jobs*", async (route) => {
    if (route.request().method() === "POST") submissions++;
    else if (submissions && !throttledAt) {
      throttledAt = Date.now();
      await route.fulfill({
        status: 429,
        headers: { "Retry-After": "2" },
        json: { detail: "Rate limit reached" },
      });
      return;
    } else if (throttledAt && !refreshedAt) refreshedAt = Date.now();
    await route.continue();
  });
  await click(page, "Queue report");
  const alert = page.getByRole("alert").filter({ hasText: "Refreshing job status" });
  await expect(alert).toContainText("in 2 seconds");
  await expect(page.locator(".job-row.focused")).toHaveCount(1);
  await expect(alert).toHaveCount(0);
  expect(refreshedAt - throttledAt).toBeGreaterThanOrEqual(1950);
  expect(submissions).toBe(1);
  await expect(page.locator(".job-row.focused")).toContainText("succeeded", { timeout: 90000 });
});
