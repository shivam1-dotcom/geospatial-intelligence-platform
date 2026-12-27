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
