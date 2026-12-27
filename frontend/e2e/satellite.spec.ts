import { test, expect } from "@playwright/test";

test("historical swipe, inspect, compare held-out scores and review a change signal", async ({
  page,
  request,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const ctx = await (await request.get("/api/v1/satellite/context")).json();
  await page.route("**/satellite/layer/natural-2018.webp", (r) => r.fulfill({ status: 503 }), {
    times: 1,
  });
  await page.goto("/");
  const btn = (name: string) => page.getByRole("button", { name, exact: true });
  const layer = page.getByRole("combobox", { name: "Image layer" });
  const panel = page.locator(".satellite-panel");
  await btn("Satellite").click();
  await btn("Retry images").click();
  const divider = page.getByRole("slider", { name: "Image divider" });
  await expect(divider).toBeVisible();
  const after = (await page.locator(".raster-label.after").boundingBox())!;
  const zoom = (await page
    .getByRole("button", { name: /Zoom in/i })
    .first()
    .boundingBox())!;
  expect(after.x + after.width).toBeLessThan(zoom.x);
  await expect(page.locator(".map-image")).toHaveCount(2);
  await divider.press("ArrowRight");
  await expect(divider).toHaveAttribute("aria-valuenow", "52");
  const rect = (await divider.boundingBox())!;
  await page.mouse.move(rect.x + 10, rect.y + 10);
  await page.mouse.down();
  await page.mouse.move(rect.x + 120, rect.y + 50, { steps: 5 });
  await page.mouse.up();
  await expect
    .poll(async () => Number(await divider.getAttribute("aria-valuenow")))
    .toBeGreaterThan(56);
  const map = page.locator(".map-host");
  const box = (await map.boundingBox())!;
  await map.click({ position: { x: box.width * 0.44, y: box.height * 0.49 } });
  const read = page.getByTestId("sampled-pixel");
  await expect(read).toContainText("NDVI");
  await btn("Indices").click();
  await expect(layer).toHaveValue("ndvi");
  await expect(page.locator(".image-ramp")).toContainText("Step 0.025");
  await layer.selectOption("evi");
  await btn("2023").click();
  await expect(divider).toHaveCount(0);
  await expect(page.locator(".map-image")).toHaveCount(1);
  await btn("Cover").click();
  await expect(page.locator(".domain-key")).toContainText("Vegetation");
  await expect(panel).toContainText("SegFormer");
  await layer.selectOption("split");
  await expect(page.locator(".domain-key")).toContainText(/Test/i);
  await btn("Change").click();
  await expect(page.getByTestId("review-summary")).toContainText(
    "direction of change is unresolved",
  );
  await expect(panel).toContainText(ctx.region.review_clusters + " areas for review");
  await expect(page.locator(".domain-key")).toContainText("Review cluster");
  await page.getByRole("combobox", { name: "Largest review areas" }).selectOption("1");
  await btn("Compare original scenes").click();
  await expect(layer).toHaveValue("natural");
  await expect(divider).toHaveAttribute("aria-valuenow", "43");
  await expect(read).toBeVisible();
  const output = page.waitForEvent("download");
  await btn("Export analysis").click();
  const data = JSON.parse(
    Buffer.concat(await (await (await output).createReadStream()).toArray()).toString(),
  );
  const [lon, lat] = ctx.region.largest_clusters[1].point;
  const match = await (
    await request.get("/api/v1/satellite/inspect?lon=" + lon + "&lat=" + lat)
  ).json();
  expect(data.atlas).toEqual(ctx.id);
  expect(data.inspection).toEqual(match);
  expect(data.region).toEqual(ctx.region);
  expect(errors).toEqual([]);
});

test("phone compares thermal product dates, field quality and optical layers", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  const btn = (name: string) => page.getByRole("button", { name, exact: true });
  await btn("Satellite").click();
  const layer = page.getByRole("combobox", { name: "Image layer" });
  await layer.selectOption("surface");
  await expect(page.locator(".raster-label.after")).toContainText("2024");
  await btn("2024").click();
  await layer.selectOption("uncertainty");
  await expect(page.locator(".image-ramp")).toContainText("0.1 K");
  await expect(page.locator(".domain-heading")).toContainText("2024");
  await layer.selectOption("infrared");
  await expect(page.locator(".raster-label.after")).toContainText("2023");
  await btn("Fit imagery").click();
  await btn("Change").click();
  await layer.selectOption("delta");
  await expect(page.locator(".map-image")).toHaveCount(1);
  await expect(page.locator(".image-ramp")).toContainText("0.02");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  ).toBeTruthy();
});
