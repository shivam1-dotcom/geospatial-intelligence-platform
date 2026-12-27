import { test, expect, type Page } from "@playwright/test";

const button = (p: Page, name: string) => p.getByRole("button", { name, exact: true });
const select = (p: Page, name: string) => p.getByRole("combobox", { name, exact: true });
async function evidence(p: Page) {
  const file = p.waitForEvent("download");
  await button(p, "Export analysis").click();
  return JSON.parse(
    Buffer.concat(await (await (await file).createReadStream()).toArray()).toString(),
  );
}

test("historical reviews retry, explain the same point, map a period and export its source values", async ({
  page,
  request,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route(
    "**/anomalies/detail?*",
    (r) => r.fulfill({ status: 503, json: { detail: "Review offline" } }),
    { times: 1 },
  );
  await page.goto("/");
  await button(page, "Anomalies").click();
  await button(page, "Retry review").click();
  const article = page.getByTestId("review-evidence");
  await expect(article).toContainText("1,440 prior comparisons");
  await expect(page.getByTestId("review-counts")).toContainText("2,274");
  await expect(page.locator(".domain-heading")).toContainText("2,390 reviews");
  const first = await evidence(page);
  expect(first.detail.selected).toMatchObject({
    observed: 156,
    site: "230",
    reference: 52.45,
    support: 1440,
  });
  expect(first.queue.by_site.reduce((s: number, v: { count: number }) => s + v.count, 0)).toBe(
    first.queue.total,
  );
  const r = await request.get("/api/v1/anomalies/detail?layer=june&site=230&index=1324");
  expect(first.detail).toEqual(await r.json());
  await button(page, "At reading").click();
  await expect(page.locator(".domain-heading")).toContainText("19:00 ET");
  await article.getByText("Evidence and uncertainty").click();
  await article.getByRole("button", { name: /Spatial contrast/ }).click();
  await expect(select(page, "Review rule")).toHaveValue("spatial");
  await expect(article).toContainText("1,536 prior comparisons");
  const chart = page.getByRole("img", { name: "Recorded and expected history" });
  await chart.focus();
  await chart.press("ArrowLeft");
  await chart.press("Enter");
  await expect(article.locator("time")).toContainText("18:45");
  await select(page, "Observation archive").selectOption("july");
  await expect(select(page, "Review rule")).toHaveValue("conditional");
  await expect(page.locator(".domain-heading")).toContainText("2,422 reviews");
  await button(page, "Next reviews").click();
  await expect(page.locator(".review-list")).toContainText("9–16");
  await select(page, "Queue").selectOption("down");
  await expect(page.locator(".domain-heading")).toContainText("917 declines");
  await page.getByText(/Filter dates and locations/).click();
  await page.getByLabel("From", { exact: true }).fill("2024-06-30");
  await expect(page.locator(".review-panel").getByRole("alert")).toContainText("Choose dates");
  await button(page, "Clear filters").click();
  await expect(article).toContainText("Decline");
  expect(errors).toEqual([]);
});

test("mobile sensor quality, empty directions and station evidence stay distinct", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  await button(page, "Anomalies").click();
  const layer = select(page, "Observation archive");
  await layer.selectOption("travel");
  await select(page, "Queue").selectOption("down");
  await expect(page.getByText(/No matches in this queue/)).toBeVisible();
  await select(page, "Queue").selectOption("quality");
  const article = page.getByTestId("review-evidence");
  await expect(article).toContainText("Missing observation");
  await expect(article).toContainText("No rarity score");
  const gap = await evidence(page);
  expect(gap.queue.total).toBe(1740);
  expect(gap.detail.selected).toMatchObject({
    observed: null,
    tail: null,
    severity: null,
    direction: 0,
  });
  await layer.selectOption("pm25");
  await expect(article).toContainText("µg/m³");
  await article.getByText("Evidence and uncertainty").click();
  await expect(article).toContainText("Reported hours");
  await layer.selectOption("precip_mm");
  await expect(article).toContainText("95.3 mm");
  await expect(page.locator(".domain-layer circle")).toHaveCount(5);
  await button(page, "At reading").click();
  await page.locator(".domain-layer circle").first().dispatchEvent("click");
  await expect(article).toContainText("LAGUARDIA");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  expect(errors).toEqual([]);
});

test("overview passes the delayed historical review into the same interval", async ({
  page,
  request,
}) => {
  const context = await (await request.get("/api/v1/context")).json();
  const recent = await (
    await request.get("/api/v1/anomalies/recent?issue=" + context.default_index)
  ).json();
  expect(recent.items.length).toBeGreaterThan(0);
  await page.goto("/");
  const live = page.getByTestId("overview-signals");
  await expect(live).toContainText(recent.items.length + " candidates");
  await live
    .getByRole("button", { name: /\/ 100/ })
    .first()
    .click();
  await expect(button(page, "At reading")).toHaveAttribute("aria-pressed", "true");
  const file = await evidence(page);
  expect(file.detail.selected).toMatchObject(recent.items[0]);
  expect(file.map).toBe("interval");
  expect(file.detail.selected.time < recent.through).toBeTruthy();
});
