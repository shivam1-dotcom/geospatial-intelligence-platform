import { test, expect } from "@playwright/test";

test("map, selection, scrubber, playback and export use the same study", async ({
  page,
  request,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const meta = await (await request.get("/api/v1/context")).json();
  const state = await (
    await request.get("/api/v1/mobility/statistics?index=" + meta.default_index + "&horizon=60")
  ).json();
  await page.goto("/");
  await expect(page.locator(".map-area")).toHaveAttribute("data-renderer", /^(canvas|gl)$/, {
    timeout: 35000,
  });
  await expect(page.locator(".hero-count")).toContainText(
    state.actual.reduce((a: number, b: number) => a + b, 0).toLocaleString("en-US"),
  );
  await page.getByRole("button", { name: "Zoom in" }).click();
  await page.getByRole("button", { name: "Reset map" }).click();
  await page.locator(".map-bubble").first().click();
  await expect(page.getByRole("button", { name: "Clear selected zones" })).toBeVisible();
  await page.getByRole("button", { name: "Clear selected zones" }).click();
  await page.locator(".layer-pick").click();
  await page.getByRole("button", { name: "Net arrivals" }).click();
  await expect(page.locator(".legend")).toContainText("Net arrivals");
  await page.getByRole("searchbox").or(page.getByLabel("Search zones")).first().fill("Times Sq");
  await page.locator(".results button").first().click();
  await expect(page.locator(".summary h2")).toContainText("Times Sq");
  await page.getByRole("button", { name: "30m", exact: true }).click();
  await expect(page.getByRole("button", { name: "30m", exact: true })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  const start = await page.locator(".stepper span").innerText();
  await page.getByRole("button", { name: "Next interval" }).click();
  await expect(page.locator(".stepper span")).not.toHaveText(start);
  await page.getByLabel("Replay speed").selectOption("900");
  const initial = await page.locator(".stepper span").innerText();
  await page.getByRole("button", { name: "Play replay" }).click();
  await expect(page.locator(".stepper span")).not.toHaveText(initial);
  await page.getByRole("button", { name: "Pause replay" }).click();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export zone data", exact: true }).click();
  const file = await download;
  const content = await (await file.createReadStream()).toArray();
  expect(Buffer.concat(content).toString()).toContain(",230,Times Sq");
  expect(errors).toEqual([]);
});

test("phone layout keeps time and insights reachable", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.locator(".summary h2")).toHaveText("New York City");
  await expect(page.getByLabel("Time of day")).toBeAttached();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.getByRole("button", { name: "Data", exact: true }).click();
  await expect(page.locator(".insights")).toContainText("Monthly quality");
});

test("all primary pages fit a laptop rail and the last item stays accessible on shorter screens", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 812 });
  await page.goto("/");
  const rail = page.locator(".sidebar");
  await expect(rail.getByRole("button", { name: "Settings", exact: true })).toBeInViewport();
  await expect(rail.getByRole("link", { name: "Source catalog" })).toBeInViewport();
  expect(await rail.evaluate((x) => x.scrollHeight - x.clientHeight)).toBeLessThanOrEqual(1);
  await page.setViewportSize({ width: 1200, height: 650 });
  await rail.getByRole("button", { name: "Settings", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
  await rail.getByRole("button", { name: "Overview", exact: true }).click();
  await expect(page.locator(".summary h2")).toHaveText("New York City");
});
