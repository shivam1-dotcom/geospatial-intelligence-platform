import { test, expect, type Page } from "@playwright/test";

const click = (p: Page, name: string) => p.getByRole("button", { name, exact: true }).click();

async function enter(page: Page, tab = "Patterns") {
  await page.goto("/");
  await click(page, "Mobility");
  await click(page, tab);
}

// Exercise WebGL2 deterministically without depending on a headless host's display driver.
// GEOMIND_GPU_BROWSER=1 uses the native driver for a separate hardware check.
if (process.env.GEOMIND_GPU_BROWSER !== "1")
  test.use({ launchOptions: { args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] } });

test("3D layer draws and tears down, retaining the link selection", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await enter(page, "Flows");
  await expect(page.locator(".arc-hit")).toHaveCount(24);
  const toggle = page.getByLabel("3D arcs");
  await toggle.check();
  await expect(page.locator(".journeys")).toHaveAttribute("data-engine", "webgl", {
    timeout: 60000,
  });
  const base = await page.locator(".renderer canvas.maplibregl-canvas").elementHandle();
  await expect(page.locator(".renderer canvas")).toHaveCount(2);
  await page.locator(".journey-list button").first().click();
  await expect(page.locator(".journey-list [aria-pressed=true]")).toHaveCount(1);
  await toggle.uncheck();
  await expect(page.locator(".journeys")).toHaveAttribute("data-engine", "flat");
  await expect(page.locator(".map-area")).toHaveAttribute("data-renderer", "gl");
  expect(await base.evaluate((el) => el.isConnected)).toBe(true);
  await expect(page.locator(".renderer canvas")).toHaveCount(1);
  await expect(page.locator(".arc-hit")).toHaveCount(24);
  await expect(page.locator(".journey-list [aria-pressed=true]")).toHaveCount(1);
  await click(page, "Interval");
  await expect(page.locator(".journeys")).toHaveCount(0);
  expect(errors).toEqual([]);
});
