import { test, expect, type Page } from "@playwright/test";

const click = (page: Page, name: string) => page.getByRole("button", { name, exact: true }).click();
async function enter(page: Page, tab: string) {
  await page.goto("/");
  await click(page, "Map explorer");
  await click(page, tab);
}
async function read(page: Page, label = "Export analysis") {
  const end = page.waitForEvent("download");
  await click(page, label);
  return Buffer.concat(await (await (await end).createReadStream()).toArray());
}
async function fit(page: Page) {
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth),
  ).toBeLessThanOrEqual(1);
  expect(
    await page.locator(".insights").evaluate((el) => el.scrollWidth - el.clientWidth),
  ).toBeLessThanOrEqual(1);
}

test("range is offset aware, validates gaps, preserves zones and exports raw counts", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await enter(page, "Range");
  const start = page.getByLabel("Start · New York");
  const end = page.getByLabel("End · Exclusive");
  await start.fill("2024-03-10T00:00");
  await end.fill("2024-03-11T00:00");
  const totals = page.getByTestId("range-totals");
  await expect(totals).toContainText("104,152");
  await expect(totals).toContainText("104,758");
  await expect(page.getByText(/92 intervals · 23 elapsed hours/)).toBeVisible();
  const value = JSON.parse((await read(page)).toString());
  expect(value.start).toBe("2024-03-10T00:00:00-05:00");
  expect(value.end).toBe("2024-03-11T00:00:00-04:00");
  expect(value.zones).toHaveLength(263);
  expect(value.pickups).toBe(104152);
  await start.fill("2024-03-10T02:15");
  await expect(page.getByText(/spring clock skips/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Export analysis" })).toBeDisabled();
  await start.fill("2024-03-11T00:00");
  await expect(page.getByText(/later than start/)).toBeVisible();
  await click(page, "All dates");
  await expect(totals).toContainText("20,254,960");
  await click(page, "Arrivals");
  await page.getByLabel("Per km² per hour").uncheck();
  await page.getByLabel("Layer opacity").fill("55");
  await expect(page.getByText("55%")).toBeVisible();
  await page.getByLabel("Search zones").fill("Times Sq");
  await page.locator(".results button").first().click();
  await expect(page.locator(".explore-panel .journey-list button")).toHaveCount(1);
  const one = JSON.parse((await read(page)).toString());
  expect(one.filters.ids).toEqual([230]);
  expect(one.zones).toHaveLength(1);
  expect(one.layer).toContain("Arrivals");
  await click(page, "Zones");
  await expect(page.getByRole("button", { name: "Clear selection", exact: true })).toBeVisible();
  await click(page, "Clear selection");
  await page.getByLabel("Filter zone names").fill("not a real zone");
  await expect(page.getByText(/No zones match/)).toBeVisible();
  await page.getByText("Explore other layers").click();
  await click(page, "Origin and destination arcs");
  await expect(page.locator(".arc-hit")).toHaveCount(24);
  expect(errors).toEqual([]);
});

test("hexagons preserve place identities, clusters drill down and PNG uses the selected set", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await enter(page, "Places");
  const totals = page.getByTestId("place-totals");
  await expect(totals).toContainText("12,497");
  await expect(totals).toContainText("789");
  await expect(page.locator(".region-field")).toBeVisible();
  await page.locator(".place-ranking button").first().click();
  await expect(page.locator(".place-pages")).toContainText("1–20 of 216");
  await click(page, "Next places");
  await expect(page.locator(".place-pages")).toContainText("21–40 of 216");
  await click(page, "Previous places");
  await page.locator(".mapped-elements button").first().click();
  await expect(page.getByTestId("chosen-place")).toContainText("The Musket Room");
  await expect(page.getByRole("link", { name: /Open node/ })).toHaveAttribute(
    "href",
    "https://www.openstreetmap.org/node/419362699",
  );
  const json = JSON.parse((await read(page)).toString());
  expect(json.highlighted).toBe("node/419362699");
  expect(json.page.total).toBe(216);
  expect(json.page.places).toHaveLength(20);
  await page.getByLabel("H3 resolution").selectOption("7");
  await expect(page.locator(".cell-panel")).toHaveCount(0);
  await page.getByRole("combobox", { name: "Category", exact: true }).selectOption("hospital");
  await expect(totals).toContainText("104");
  await click(page, "Clusters");
  await expect(page.locator(".place-clusters button").first()).toBeAttached();
  const bubbles = page.locator(".place-clusters button");
  const points = await bubbles.evaluateAll((nodes) =>
    nodes.map((node) => {
      const { left, top, width, height } = node.getBoundingClientRect();
      const x = left + width / 2,
        y = top + height / 2;
      return {
        x,
        y,
        r: width / 2,
        selectable:
          document.elementFromPoint(x, y) === node &&
          node.getAttribute("title")?.endsWith("1 cell"),
      };
    }),
  );
  for (let i = 0; i < points.length; i++) {
    const a = points[i];
    for (const b of points.slice(0, i))
      expect(Math.hypot(a.x - b.x, a.y - b.y)).toBeGreaterThanOrEqual(a.r + b.r);
  }
  const single = points.findIndex((p) => p.selectable);
  expect(single).toBeGreaterThanOrEqual(0);
  await bubbles.nth(single).click();
  await expect(page.locator(".place-pages")).toBeVisible();
  await click(page, "All cells");
  await expect(page.locator(".cell-panel")).toHaveCount(0);
  await page.getByLabel("Name contains").fill("xyznotaplace6543221");
  await expect(page.getByText("No mapped elements match these filters.")).toBeVisible();
  await expect(page.locator(".place-clusters")).toHaveCount(0);
  await page.getByLabel("Name contains").fill("");
  await expect(totals).toContainText("104");
  await click(page, "Heatmap");
  const preview = page.getByRole("img", { name: "Estimated mapped elements per km²" });
  await expect(preview).toBeVisible();
  await page.getByLabel(/Smoothing distance/).selectOption("250");
  await expect(totals).toContainText("7.6");
  const img = await preview.evaluate((el) => {
    if (!(el instanceof HTMLImageElement)) throw Error("Expected an image");
    return [el.naturalWidth, el.naturalHeight];
  });
  expect(img).toEqual([512, 512]);
  const png = page.waitForEvent("download");
  await page.getByRole("link", { name: /Save heatmap/ }).click();
  const bytes = Buffer.concat(await (await (await png).createReadStream()).toArray());
  expect(bytes.subarray(0, 8).toString("hex")).toBe("89504e470d0a1a0a");
  expect(bytes.includes(Buffer.from("OpenStreetMap"))).toBe(true);
  const surface = JSON.parse((await read(page)).toString());
  expect(surface.filters.sigma_m).toBe(250);
  expect(surface.volume).toBe(104);
  expect(surface.png).toBeUndefined();
  expect(errors).toEqual([]);
});

test("ACS tract estimates, borough scope and uncertainty remain readable on a phone", async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await enter(page, "People");
  const total = page.getByTestId("census-totals");
  await expect(total).toContainText("8,622,467");
  await expect(total).toContainText("2,324");
  await page.getByLabel("Borough coverage").selectOption("Bronx");
  await expect(total).toContainText("1,443,229");
  await expect(total).toContainText("361");
  await page.getByLabel("Inspect a tract").selectOption("36005000100");
  await expect(page.getByTestId("census-detail")).toContainText("4,446 ± 616");
  await page.getByLabel("Tract measure").selectOption("income");
  await expect(page.locator(".domain-key")).toContainText("$30,000");
  const data = JSON.parse((await read(page)).toString());
  expect(data.tracts).toHaveLength(361);
  expect(data.selected).toBe("36005000100");
  expect(data.tracts[0].value).toBeNull();
  await fit(page);
});

test("mobile map retries a failed request and retains its geographic selection", async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 816 });
  await page.route(
    "**/map/places?*",
    (route) => route.fulfill({ status: 503, json: { detail: "Unavailable" } }),
    { times: 1 },
  );
  await enter(page, "Places");
  await click(page, "Retry layer");
  await expect(page.getByTestId("place-totals")).toContainText("12,497");
  await page.getByLabel("Search zones").fill("Times Sq");
  await page.locator(".results button").first().click();
  await expect(page.getByRole("button", { name: "Clear filter" })).toBeVisible();
  await page.getByRole("combobox", { name: "Category", exact: true }).selectOption("");
  await page.getByLabel("H3 resolution").selectOption("9");
  await expect(page.locator(".place-ranking button").first()).toBeVisible();
  const data = JSON.parse((await read(page)).toString());
  expect(data.filters.ids).toEqual([230]);
  expect(data.filters.resolution).toBe(9);
  expect(data.unassigned).toBe(0);
  expect(data.matched).toBeGreaterThan(0);
  await fit(page);
  await click(page, "Range");
  await expect(page.getByTestId("range-totals")).toBeVisible();
  await fit(page);
});
