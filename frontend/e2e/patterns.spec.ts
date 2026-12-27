import { test, expect, type Page } from "@playwright/test";

const click = (p: Page, name: string) => p.getByRole("button", { name, exact: true }).click();

async function enter(page: Page, tab = "Patterns") {
  await page.goto("/");
  await click(page, "Mobility");
  await click(page, tab);
}
async function save(page: Page, label: string) {
  const download = page.waitForEvent("download");
  await click(page, label);
  return Buffer.concat(await (await (await download).createReadStream()).toArray()).toString();
}

test("airport corridor reconciles public zone counts, matrix CSV and JSON export", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await enter(page);
  const totals = page.getByTestId("mob-totals");
  await expect(totals).toContainText("20,254,960");
  await page.getByLabel("Day type").selectOption("weekend");
  await page.getByLabel("New York time").selectOption("evening");
  await page.getByLabel("Pickup month").selectOption("2024-03");
  await expect(totals).toContainText("364,186");
  await expect(page.getByText(/10 local dates ·/).first()).toBeVisible();
  await page.getByLabel("Pickup month").selectOption("");
  await click(page, "Use NYC airports");
  await expect(totals).toContainText("172,219");
  await expect(totals).toContainText("166,446");
  await click(page, "Destinations");
  await expect(page.getByText("TOP DESTINATIONS")).toBeVisible();
  await click(page, "Flows");
  const matrix = page.getByRole("table", { name: "Trips by origin and destination area" });
  await expect(matrix.getByRole("button")).toHaveCount(36);
  await matrix.getByRole("button", { name: /Queens to Manhattan · 98,065 trips/ }).click();
  const focus = page.getByTestId("flow-scope");
  await expect(focus).toContainText("98,065");
  await page.getByLabel("Map links").selectOption("8");
  await expect(page.locator(".arc-hit")).toHaveCount(8);
  await page.locator(".journey-list button").first().click();
  await expect(page.locator(".journey-list [aria-pressed=true]")).toHaveCount(1);
  const json = JSON.parse(await save(page, "Export analysis"));
  expect(json.analysis.corridor.paired).toEqual(98065);
  expect(json.highlighted).toMatchObject(json.analysis.corridor.links[0]);
  const csv = (await save(page, "Download matrix · CSV"))
    .trim()
    .split(/\r?\n/)
    .map((line) => line.split(","));
  expect(csv.shift()).toEqual([
    "archive",
    "pickup_month",
    "days",
    "period",
    "origin",
    "destination",
    "trips",
  ]);
  expect(csv).toHaveLength(138);
  expect(
    csv.every(
      (row) => row[0] === json.analysis.archive && row[2] === "weekend" && row[3] === "evening",
    ),
  ).toBe(true);
  expect(new Set(csv.map((r) => r[4]))).toEqual(new Set(["132", "138"]));
  expect(new Set(csv.map((r) => r[5])).size).toBe(69);
  expect(csv.reduce((s, r) => s + Number(r[6]), 0)).toEqual(98065);
  await page.getByLabel("Search zones").fill("Times Sq");
  await page.locator(".results button").first().click();
  await expect(focus).toContainText("All matched trips");
  await expect(matrix.locator("[aria-pressed=true]")).toHaveCount(0);
  await click(page, "Reset study filters");
  await expect(totals).toContainText("20,254,960");
  await expect(matrix.locator("[aria-pressed=true]")).toHaveCount(0);
  await expect(page.locator(".arc-hit")).toHaveCount(24);
  expect(errors).toEqual([]);
});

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
  await page.locator(".journey-list button").first().click();
  await expect(page.locator(".journey-list [aria-pressed=true]")).toHaveCount(1);
  await toggle.uncheck();
  await expect(page.locator(".journeys")).toHaveAttribute("data-engine", "flat");
  await expect(page.locator(".arc-hit")).toHaveCount(24);
  await expect(page.locator(".journey-list [aria-pressed=true]")).toHaveCount(1);
  await click(page, "Interval");
  await expect(page.locator(".journeys")).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("mobile users can retry and keep exploring without WebGL", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.addInitScript(() => {
    const get = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (
      this: HTMLCanvasElement,
      kind: string,
      ...args: unknown[]
    ) {
      return /webgl/.test(kind) ? null : Reflect.apply(get, this, [kind, ...args]);
    } as typeof get;
  });
  await page.route(
    "**/mobility/patterns?*",
    (route) => route.fulfill({ status: 503, json: { detail: "Unavailable" } }),
    { times: 1 },
  );
  await enter(page, "Flows");
  await click(page, "Retry patterns");
  await expect(page.getByTestId("mob-totals")).toContainText("20,254,960");
  await page.getByLabel("3D arcs").check();
  await expect(page.locator(".journeys")).toHaveAttribute("data-engine", "fallback");
  await expect(page.locator(".arc-hit")).toHaveCount(24);
  await page.getByRole("button", { name: /Queens to Manhattan/ }).click();
  await expect(page.getByTestId("flow-scope")).toContainText("Queens → Manhattan");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  expect(
    await page.locator(".insights").evaluate((el) => el.scrollWidth - el.clientWidth),
  ).toBeLessThanOrEqual(1);
});
