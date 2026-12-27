import { test, expect, type Page } from "@playwright/test";

const click = (page: Page, name: string) => page.getByRole("button", { name, exact: true }).click();

test("open a monthly digest and export the matching files across pages", async ({
  page,
  request,
}) => {
  const study = await (await request.get("/api/v1/datasets")).json();
  const month = study.sources.find((m: { month: string }) => m.month === "2024-03");
  await page.goto("/");
  await click(page, "Data");
  await expect(page.locator(".source-total")).toContainText("77,133");
  await click(page, "Source for 2024-03");
  await expect(page.getByLabel("Search sources")).toHaveValue(month.input);
  await expect(page.locator(".source-file")).toHaveCount(1);
  await page.locator(".source-file>summary").click();
  await expect(page.locator(".source-digest code")).toHaveText(month.input);
  await expect(page.locator(".source-file")).toContainText("yellow_tripdata_2024-03.parquet");
  await expect(page.locator(".source-file")).toContainText(month.raw.toLocaleString("en-US"));
  await expect(page.locator(".source-file a")).toHaveAttribute(
    "href",
    /^https:\/\/.*yellow_tripdata_2024-03\.parquet$/,
  );
  await click(page, "Clear filters");
  await page.getByLabel("Study area", { exact: true }).selectOption("Mobility");
  await expect(page.locator(".source-match")).toContainText("21 matches");
  const first = await page.locator(".source-filename").first().textContent();
  await click(page, "Next sources");
  await expect(page.locator(".source-pages")).toContainText("2 / 4");
  const second = await page.locator(".source-filename").first().textContent();
  expect(first).not.toEqual(second);
  const downloaded = page.waitForEvent("download");
  await click(page, "Export matching receipts");
  const file = await downloaded;
  const result = JSON.parse(
    Buffer.concat(await (await file.createReadStream()).toArray()).toString(),
  );
  expect(file.suggestedFilename()).toEqual("GeoMind-sources-" + result.selection_id + ".json");
  expect(result.assets).toHaveLength(21);
  expect(result.assets.every((i: { category: string }) => i.category === "Mobility")).toBe(true);
  expect(result.assets[0].name).toBe(first);
  expect(result.assets[6].name).toBe(second);
  const ids = result.assets.map((a: { sha256: string }) => a.sha256);
  expect(ids).toContain(month.input);
  expect(new Set(ids).size).toBe(21);
  await page.getByLabel("Checksum scope").selectOption("stream");
  await expect(page.locator(".source-match")).toContainText("6 matches");
  await page.getByLabel("Search sources").fill("no_such_receipt");
  await expect(page.locator(".source-match")).toContainText("0 matches");
  await expect(page.getByRole("button", { name: "Export matching receipts" })).toBeDisabled();
});

test("phone users can retry a register load and inspect imagery without overflowing", async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.route(
    "**/api/v1/datasets/registry?*",
    (r) => r.fulfill({ status: 503, json: { detail: "Source register unavailable" } }),
    { times: 1 },
  );
  await page.goto("/");
  await click(page, "Data");
  await click(page, "All sources");
  await expect(page.locator(".source-browser [role=alert]")).toContainText(
    "Source register unavailable",
  );
  await click(page, "Retry");
  await expect(page.locator(".source-count")).toContainText("232");
  const spacing = await page.locator(".source-search").evaluate((field) => {
    const input = field.querySelector("input")!;
    const left =
      input.getBoundingClientRect().left + parseFloat(getComputedStyle(input).paddingLeft);
    return left - field.querySelector("svg")!.getBoundingClientRect().right;
  });
  expect(spacing).toBeGreaterThanOrEqual(5);
  await page.getByLabel("Checksum scope").selectOption("window");
  await expect(page.locator(".source-match")).toContainText("42 matches");
  await page.locator(".source-file>summary").first().click();
  const active = page.locator(".source-file[open]");
  await expect(active.locator("a")).toHaveAttribute("href", /^https:\/\/.*\/items\//);
  await expect(active).toContainText("Extracted GeoTIFF window");
  await expect(active.locator("code")).toHaveText(/^[0-9a-f]{64}$/);
  await expect(active.locator("a")).toBeVisible();
  expect(
    await page.locator(".insights").evaluate((p) => p.scrollWidth - p.clientWidth),
  ).toBeLessThanOrEqual(1);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.route("**/api/v1/datasets/registry.json?*", (r) =>
    r.fulfill({ status: 503, json: { detail: "Download unavailable" } }),
  );
  await click(page, "Export matching receipts");
  await expect(page.locator(".source-browser [role=alert]")).toContainText("Download unavailable");
  await click(page, "Pickup audit");
  await expect(page.getByRole("heading", { name: "Monthly quality" })).toBeVisible();
});
