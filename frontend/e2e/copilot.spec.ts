import { test, expect, type Page } from "@playwright/test";

const button = (p: Page, name: string) => p.getByRole("button", { name, exact: true });
const article = (p: Page) => p.getByTestId("copilot-response");
const ask = (p: Page) => p.getByLabel("Ask GeoMind");
async function submit(p: Page, question: string) {
  await ask(p).fill(question);
  await button(p, "Ask question").click();
}
async function download(p: Page, name: string) {
  const file = p.waitForEvent("download");
  await button(p, name).click();
  const item = await file;
  const content = Buffer.concat(await (await item.createReadStream()).toArray()).toString();
  return { name: item.suggestedFilename(), content };
}
test("locate a predicted zone, generate a report, change its dates and reopen a previous turn", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  await button(page, "Copilot").click();
  await expect(button(page, "Ask question")).toBeDisabled();
  await page.getByRole("button", { name: /Which zones have the highest predicted demand/ }).click();
  const a = article(page);
  await expect(a).toContainText("Highest predicted pickups");
  await expect(a).toContainText("18:00 – 19:00 ET");
  await expect(page.locator(".domain-heading")).toContainText("60-minute forecast");
  const answer = JSON.parse((await download(page, "JSON")).content);
  expect(answer.report_html).toBeUndefined();
  expect(answer.chart.bars[0].label).toBe("Upper East Side South");
  await button(page, "Locate Upper East Side South").click();
  await expect(a.getByRole("status")).toContainText("314.6");
  await page.locator(".cp-area button").first().click();
  await expect(ask(page)).toHaveValue("Generate a report for the selected area");
  await ask(page).press("Enter");
  await expect(a).toContainText("Neighbourhood mobility brief");
  await expect(a).toContainText("Upper East Side South");
  await a.getByText("Tool calls and SQL").click();
  await expect(a.locator(".cp-sources")).toContainText("geo.analytics_days");
  await a.getByText("Sources and scope").click();
  await expect(a.locator("details[open] a").first()).toHaveAttribute("href", /^https:\/\//);
  const brief = JSON.parse((await download(page, "JSON")).content);
  const report = await download(page, "Save brief");
  expect(report.name).toBe("GeoMind-" + brief.id + ".html");
  expect(report.content).toContain(brief.id);
  expect(report.content).toContain(brief.metrics[0].value.toLocaleString("en-US"));
  expect(report.content).toContain("<svg");
  expect(report.content).not.toContain("<script");
  await submit(page, "And for April?");
  await expect(a).toContainText("2024-04-30");
  const follow = JSON.parse((await download(page, "JSON")).content);
  expect(follow.context.area).toEqual(brief.context.area);
  expect(follow.metrics[0].value).toBeLessThan(brief.metrics[0].value);
  await button(page, "Overview").click();
  await button(page, "Copilot").click();
  await page.getByText("History · 3").click();
  await page.locator(".cp-history button").last().click();
  await expect(a).toContainText("Highest predicted pickups");
  await button(page, "Clear question history").click();
  await expect(a).toHaveCount(0);
  await expect(page.getByText("History · 0")).toBeVisible();
  expect(errors).toEqual([]);
});

test("retry, cancel an unfinished request and withhold numerical controls for unsupported requests", async ({
  page,
}) => {
  await page.route(
    "**/copilot/context",
    (r) => r.fulfill({ status: 503, json: { detail: "Study unavailable" } }),
    { times: 1 },
  );
  await page.route(
    "**/copilot/chat?*",
    (r) => r.fulfill({ status: 503, json: { detail: "Query interrupted" } }),
    { times: 1 },
  );
  await page.goto("/");
  await button(page, "Copilot").click();
  await page.locator(".copilot").getByRole("button", { name: "Retry", exact: true }).click();
  await submit(page, "Compare transportation patterns in Brooklyn and Queens.");
  await expect(page.locator(".cp-error")).toContainText("Query interrupted");
  await button(page, "Retry question").click();
  await expect(article(page)).toContainText("2,084,798");
  let unblock = () => {};
  const paused = new Promise<void>((resolve) => {
    unblock = resolve;
  });
  await page.route(
    "**/copilot/chat?*",
    async (r) => {
      await paused;
      await r.abort();
    },
    { times: 1 },
  );
  const started = page.waitForRequest("**/copilot/chat?*");
  await submit(page, "Pickups in May");
  await started;
  await button(page, "Cancel question").click();
  unblock();
  await expect(article(page)).toContainText("2,084,798");
  await submit(page, "Show trips tomorrow");
  await expect(article(page)).toContainText("Outside this study");
  await expect(button(page, "Save brief")).toHaveCount(0);
  await expect(page.locator(".cp-metrics")).toHaveCount(0);
  await submit(page, "Pickups in Corona");
  await expect(article(page)).toContainText("A little more detail");
  await page.locator(".cp-query").click();
  await expect(ask(page)).toHaveValue("Pickups in Corona");
  await submit(page, "What is NDVI?");
  await expect(article(page)).toContainText("Spectral greenness");
  await expect(article(page).locator(".cp-chart")).toHaveCount(0);
});

test("mobile questions reveal a tract map and switch to imagery with no viewport spill", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  await button(page, "Copilot").click();
  await button(page, "Show all 15 questions").click();
  await page.getByRole("button", { name: /Which areas have insufficient hospital/ }).click();
  const a = article(page);
  await expect(a).toContainText("Hospital access gaps");
  await expect(page.locator(".region-field")).toBeVisible();
  await expect(page.locator(".domain-heading")).toContainText("Outside 10 min");
  await expect
    .poll(() =>
      page.locator(".cp-query").evaluate((el) => Math.round(el.getBoundingClientRect().top)),
    )
    .toBeGreaterThan(108);
  await button(page, "Fit map").click();
  await expect(page.locator(".region-field")).toBeInViewport();
  await submit(page, "Explain how vegetation coverage changed over time.");
  await expect(page.getByRole("slider", { name: "Image divider" })).toBeVisible();
  await expect(a).toContainText("2018");
  await expect(a).toContainText("2023");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect(errors).toEqual([]);
});
