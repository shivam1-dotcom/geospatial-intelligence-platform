import { test, expect } from "@playwright/test";

test("model, interval and issue time stay linked", async ({ page, request }) => {
  const meta = await (await request.get("/api/v1/context")).json();
  await page.goto("/");
  await page.getByRole("button", { name: "Forecast", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Actual vs. forecast" })).toBeVisible();
  await page.getByLabel("Model", { exact: true }).selectOption("week");
  const res = await (
    await request.get("/api/v1/forecast/demand?index=" + meta.default_index + "&model=week")
  ).json();
  await expect(page.locator(".hero-count")).toHaveText(
    res.forecast.reduce((a: number, b: number) => a + b, 0).toLocaleString("en-US"),
  );
  await page.getByRole("button", { name: "Interval width" }).click();
  await expect(page.locator(".legend")).toContainText("Interval width");
  await page.getByLabel("Search zones").fill("Times Sq");
  await page.locator(".results button").first().click();
  await expect(page.locator(".insights")).toContainText("90% interval");
  await page.getByLabel("Replay date").fill("2024-04-01");
  await expect(page.locator(".insights")).toContainText("Earlier dates");
  await expect(page.locator(".legend")).toContainText("Recorded pickups");
  await page.getByText("Jump to test period").click();
  await page.getByRole("button", { name: "Models", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Model comparison" })).toBeVisible();
  await expect(page.locator(".comparison-table tbody tr")).toHaveCount(8);
  await expect(page.getByRole("heading", { name: "Matched model study" })).toBeVisible();
  await page.getByLabel("Model", { exact: true }).selectOption("xgboost");
  await expect(page.getByRole("heading", { name: "XGBoost contributions" })).toBeVisible();
  await expect(page.locator(".insights")).toContainText(meta.models.challengers.xgboost.id);
  await page.getByLabel("Model", { exact: true }).selectOption("stgcn");
  await expect(page.getByRole("heading", { name: "Graph support weights" })).toBeVisible();
  await expect(page.locator(".insights")).toContainText(meta.models.challengers.stgcn.id);
  await page.getByRole("button", { name: "Forecast", exact: true }).click();
  await expect(page.locator(".insights")).toContainText("Research model");
});

test("a selected zone exposes checked local drivers with an export", async ({ page, request }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Forecast", exact: true }).click();
  await page.getByLabel("Search zones").fill("Times Sq");
  await page.locator(".results button").first().click();
  await page.getByLabel("Model", { exact: true }).selectOption("lightgbm");
  await page.getByRole("button", { name: "Explain this estimate" }).click();
  const panel = page.getByTestId("local-drivers");
  await expect(panel).toContainText("Exact TreeSHAP", { timeout: 45000 });
  await expect(panel.locator("li")).toHaveCount(6);
  await panel.getByRole("button", { name: /All .* terms/ }).click();
  await expect(panel.locator("li")).toHaveCount(28);
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download explanation" }).click();
  const x = JSON.parse(
    Buffer.concat(await (await (await download).createReadStream()).toArray()).toString(),
  );
  const r = await request.get(
    "/api/v1/forecast/demand?index=" + x.index + "&model=lightgbm&horizon=60",
  );
  expect(x.zone_id).toBe(230);
  expect(x.estimate).toBeCloseTo((await r.json()).forecast[229], 2);
  const log =
    x.base_log_mean +
    x.terms.reduce((s: number, t: { log_contribution: number }) => s + t.log_contribution, 0);
  expect(Math.exp(log)).toBeCloseTo(x.estimate, 4);
  await page.getByLabel("Model", { exact: true }).selectOption("poisson");
  await expect(panel).toContainText("Standardized log-linear terms");
});
