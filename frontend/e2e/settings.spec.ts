import { test, expect, type Page } from "@playwright/test";
const click = (p: Page, name: string) => p.getByRole("button", { name, exact: true }).click();

test("save map and replay defaults separately from bookmarks and access", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator(".map-area")).toHaveAttribute("data-renderer", /^(gl|canvas)$/);
  await click(page, "Geographic bookmarks");
  await click(page, "Save this view");
  await click(page, "Geographic bookmarks");
  // Use a dummy value to exercise local sign-out against the open demo server.
  await page.evaluate(() =>
    sessionStorage.setItem("geomind-token", "placeholder-for-the-local-test"),
  );
  await click(page, "Settings");
  await click(page, "30m");
  await page.getByLabel("Playback speed").selectOption("60");
  await page.getByLabel("Light map", { exact: true }).check();
  await page.getByLabel("Road network", { exact: true }).uncheck();
  await expect(page.locator(".map-area")).toHaveClass(/bright/);
  await expect(page.getByLabel("Replay speed", { exact: true })).toHaveValue("60");
  await click(page, "Save defaults");
  await expect(page.getByText("Defaults saved in this browser.")).toBeVisible();
  const prefs = await page.evaluate(() => localStorage.getItem("geomind-options-v1"));
  expect(prefs).not.toContain("placeholder");
  expect(await page.evaluate(() => localStorage.getItem("geomind-token"))).toBeNull();
  await click(page, "Clear bookmarks");
  await click(page, "Cancel");
  await expect(page.getByText("1 saved position", { exact: false }).first()).toBeVisible();
  await Promise.all([page.waitForEvent("load"), click(page, "Sign out")]);
  await expect(page.locator(".map-area")).toHaveClass(/bright/);
  await expect(page.getByLabel("Replay speed", { exact: true })).toHaveValue("60");
  await click(page, "Settings");
  await expect(page.getByRole("button", { name: "30m", exact: true })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(page.getByLabel("Road network", { exact: true })).not.toBeChecked();
  await expect(page.getByText("No access key in this tab.")).toBeVisible();
  expect(await page.evaluate(() => sessionStorage.getItem("geomind-token"))).toBeNull();
  await click(page, "Clear bookmarks");
  await click(page, "Remove all");
  await expect(page.getByText("0 saved positions", { exact: false })).toBeVisible();
  expect(await page.evaluate(() => localStorage.getItem("geomind-options-v1"))).toBe(prefs);
  await click(page, "Reset defaults");
  await expect(page.getByText("Original defaults restored.")).toBeVisible();
  expect(await page.evaluate(() => localStorage.getItem("geomind-options-v1"))).toBeNull();
  await expect(page.getByLabel("Road network", { exact: true })).toBeChecked();
  await expect(page.getByRole("button", { name: "60m", exact: true })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(page.locator(".map-area")).not.toHaveClass(/bright/);
  await expect(page.getByLabel("Replay speed", { exact: true })).toHaveValue("360");
  await click(page, "Geographic bookmarks");
  await expect(page.getByText("No saved positions yet.")).toBeVisible();
});

test("avoid persisting secret keys when storage is blocked and keep map usable", async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.addInitScript(() => {
    for (const k of ["localStorage", "sessionStorage"])
      Object.defineProperty(window, k, {
        get() {
          throw new DOMException("Blocked", "SecurityError");
        },
      });
  });
  await page.goto("/");
  await click(page, "Settings");
  await page.getByLabel("Light map", { exact: true }).check();
  await click(page, "Save defaults");
  await expect(page.getByText(/Browser storage unavailable/)).toBeVisible();
  await expect(page.locator(".map-area")).toHaveClass(/bright/);
  await expect(page.locator(".insights").getByRole("button", { name: "Sign out" })).toHaveCount(0);
  expect(
    await page.locator(".insights").evaluate((el) => el.scrollWidth - el.clientWidth),
  ).toBeLessThanOrEqual(1);
});

test("ignore invalid defaults and malicious or corrupt saved coordinates", async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem(
      "geomind-options-v1",
      JSON.stringify({ horizon: 13, speed: -10, map: { opacity: 7 } }),
    );
    localStorage.setItem(
      "geomind-places",
      JSON.stringify([
        null,
        { lon: 400, lat: 200, zoom: 50 },
        { lat: "40.1" },
        { lon: -74.01, lat: 40.72, zoom: 13 },
      ]),
    );
  });
  await page.goto("/");
  await expect(page.getByLabel("Replay speed", { exact: true })).toHaveValue("360");
  await click(page, "Geographic bookmarks");
  await expect(page.getByRole("button", { name: "Delete bookmark" })).toHaveCount(1);
  await click(page, "40.720, -74.010");
  await expect(page.locator(".map-area")).toBeVisible();
});
