import { test, expect, type Page } from "@playwright/test";

const click = (p: Page, name: string) => p.getByRole("button", { name, exact: true }).click();
async function save(page: Page, label: string) {
  const download = page.waitForEvent("download");
  await click(page, label);
  const file = await download;
  expect(await file.failure()).toBeNull();
  return Buffer.concat(await (await file.createReadStream()).toArray()).toString();
}

test("service mix shares the Yellow calendar and exports only matching origins", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  await click(page, "Mobility");
  await click(page, "Services");
  const totals = page.getByTestId("service-totals");
  for (const text of [
    "141,453,622",
    "182 dates",
    "4,367 h",
    "338,839",
    "120,859,823",
    "20,254,960",
  ]) {
    await expect(totals).toContainText(text);
  }
  await expect(page.getByText("HVFHV · pickup share", { exact: true })).toBeVisible();
  const green = totals.getByRole("button", { name: /Green Taxi/ });
  await green.click();
  await expect(green).toHaveAttribute("aria-pressed", "true");
  await click(page, "Pickup count");
  await expect(page.getByText("Green Taxi · pickups", { exact: true })).toBeVisible();
  const chart = page.getByRole("img", { name: "Selected service history" });
  await expect(chart).toBeVisible();
  await chart.press("Home");
  await expect(page.locator(".service-comparison .profile")).toContainText("00:00");
  await click(page, "Each date");
  await chart.press("End");
  await expect(page.locator(".service-comparison .profile")).toContainText("2024-06-30");
  await click(page, "Filter Mar 2024");
  await page.getByLabel("Day type").selectOption("weekend");
  await page.getByLabel("New York time").selectOption("overnight");
  await expect(totals).toContainText("10 dates · 59 h");
  await click(page, "Use NYC airports");
  await expect(page.locator(".mob-scope")).toContainText("2 selected zones");
  const json = JSON.parse(await save(page, "Export analysis"));
  expect(json.metric).toBe("count");
  expect(json.service).toBe("green");
  expect(json.analysis.filters).toMatchObject({
    month: "2024-03",
    days: "weekend",
    period: "overnight",
    ids: [132, 138],
  });
  const rows = (await save(page, "Download origins · CSV"))
    .trim()
    .split(/\r?\n/)
    .map((line) => line.split(","));
  expect(rows.shift()?.slice(-5)).toEqual(["zone_id", "yellow", "green", "fhvhv", "total"]);
  expect(rows.map((r) => Number(r[6]))).toEqual([132, 138]);
  expect(rows.reduce((n, r) => n + Number(r[8]), 0)).toEqual(json.analysis.totals.green);
  const manifest = JSON.parse(await save(page, "Source receipts · JSON"));
  expect(manifest.release).toEqual(json.analysis.release);
  expect(manifest.totals.fhvhv.excluded.unresolved_pickup_clock).toBe(79);
  await click(page, "Patterns");
  await expect(page.getByLabel("Pickup month")).toHaveValue("2024-03");
  await expect(page.getByLabel("Day type")).toHaveValue("weekend");
  await expect(page.getByLabel("New York time")).toHaveValue("overnight");
  await expect(page.getByTestId("mob-totals")).toContainText(
    json.analysis.totals.yellow.toLocaleString("en-US"),
  );
  await click(page, "Services");
  await click(page, "Reset service filters");
  await expect(totals).toContainText("141,453,622");
  await click(page, "Narrow to Brooklyn");
  await expect(page.locator(".mob-scope")).toContainText("selected zones");
  await expect(
    page.getByRole("table", { name: "Service pickups and shares by area" }).locator("tbody tr"),
  ).toHaveCount(1);
  await page.locator(".service-comparison .journey-list button").first().click();
  await expect(page.locator(".mob-scope")).not.toContainText("selected zones");
  await click(page, "All origins");
  await expect(totals).toContainText("141,453,622");
  expect(errors).toEqual([]);
});

test("phone layout retries an unavailable service bundle and reports CSV failure", async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.route(
    "**/mobility/services?*",
    (route) => route.fulfill({ status: 503, json: { detail: "Verify the service archive" } }),
    { times: 1 },
  );
  await page.goto("/");
  await click(page, "Mobility");
  await click(page, "Services");
  await expect(page.locator(".service-comparison").getByRole("alert")).toContainText(
    "Verify the service archive",
  );
  await click(page, "Retry services");
  await expect(page.getByTestId("service-totals")).toContainText("141,453,622");
  for (const el of [
    page.locator(".insights"),
    page.locator(".service-comparison"),
    page.locator(".mix-metrics"),
    page.getByRole("group", { name: "Mobility analysis" }),
  ]) {
    expect(await el.evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThanOrEqual(1);
  }
  await page.route(
    "**/mobility/services.csv?*",
    (route) => route.fulfill({ status: 503, json: { detail: "Archive unavailable" } }),
    { times: 1 },
  );
  await click(page, "Download origins · CSV");
  await expect(page.locator(".service-comparison").getByRole("alert")).toContainText(
    "Archive unavailable",
  );
  await expect(page.getByRole("button", { name: "Download origins · CSV" })).toBeEnabled();
});
