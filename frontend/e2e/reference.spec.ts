import { test, expect, type Page } from "@playwright/test";

async function offline(page: Page, baseURL: string | undefined) {
  const external: string[] = [];
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const origin = new URL(baseURL!).origin;
  await page.route("**/*", async (r) => {
    const url = new URL(r.request().url());
    if (url.protocol === "blob:" || url.origin === origin) await r.continue();
    else {
      external.push(url.origin);
      await r.abort();
    }
  });
  return { external, errors };
}

test("offline API operations, repeated query keys and response download", async ({
  page,
  baseURL,
}) => {
  const health = await offline(page, baseURL);
  await page.goto("/docs");
  await expect(page.getByRole("heading", { name: "Forecast pickups by taxi zone" })).toBeVisible();
  await expect(page.locator("#count")).toHaveText("84 / 84");
  await page.locator("#param-horizon").fill("30");
  await page.getByRole("button", { name: "Send request" }).click();
  await expect(page.locator("#output")).toContainText('"horizon": 30');
  const data = JSON.parse((await page.locator("#output").textContent())!);
  expect(data.forecast).toHaveLength(263);
  const download = page.waitForEvent("download");
  await page.locator("#save").click();
  expect((await download).suggestedFilename()).toBe("response.json");
  await page.getByRole("searchbox").fill("map/window");
  await page.locator("#paths a").click();
  await expect(page.locator("#param-ids")).toHaveValue("132, 138");
  const response = page.waitForResponse((r) => r.url().includes("/api/v1/map/window"));
  await page.getByRole("button", { name: "Send request" }).click();
  expect(new URL((await response).url()).searchParams.getAll("ids")).toEqual(["132", "138"]);
  await expect(page.locator("#status")).toHaveText(/^200/);
  await page.locator("#definition summary").click();
  await expect(page.locator("#schema")).toContainText("Parameters");
  expect(health).toEqual({ external: [], errors: [] });
});

test("invalid JSON, queue consent and in-memory authorization", async ({ page, baseURL }) => {
  const health = await offline(page, baseURL);
  await page.goto("/docs#post/spatial/query");
  await expect(page.locator("h1")).toContainText("Intersect a polygon");
  await page.locator("#body").fill("{]");
  await page.getByRole("button", { name: "Send request" }).click();
  await expect(page.getByRole("alert")).toContainText("valid JSON");
  await page.getByRole("button", { name: "Reset example" }).click();
  const key = "temporary-reference-example-only";
  await page.getByRole("button", { name: "Access key" }).click();
  await page.getByLabel("Bearer key").fill(key);
  await page.getByRole("button", { name: "Use key" }).click();
  const response = page.waitForResponse((r) => r.url().includes("/api/v1/spatial/query"));
  await page.getByRole("button", { name: "Send request" }).click();
  const req = (await response).request();
  expect(await req.headerValue("authorization")).toBe("Bearer " + key);
  expect(req.url()).not.toContain(key);
  await expect(page.locator("#status")).toHaveText(/^200/);
  await page.locator("#command summary").click();
  await expect(page.locator("#curl")).toContainText("$GEOMIND_KEY");
  await expect(page.locator("#curl")).not.toContainText(key);
  expect(
    await page.evaluate(() =>
      [JSON.stringify(localStorage), JSON.stringify(sessionStorage)].join(),
    ),
  ).not.toContain(key);
  await page.reload();
  await expect(page.getByRole("button", { name: "Access key" })).toBeVisible();
  await page.getByRole("button", { name: "POST", exact: true }).click();
  await page.getByRole("searchbox").fill("/jobs");
  await page.locator('#paths a[href="#post/jobs"]').click();
  await expect(page.locator("#role")).toContainText("Operator");
  await expect(page.locator("#ack")).not.toBeChecked();
  expect(await page.locator("#request").evaluate((f: HTMLFormElement) => f.checkValidity())).toBe(
    false,
  );
  expect(health).toEqual({ external: [], errors: [] });
});

test("phone navigation, path binding and offline image previews", async ({ page, baseURL }) => {
  const health = await offline(page, baseURL);
  await page.setViewportSize({ width: 390, height: 875 });
  await page.goto("/redoc");
  await expect(page.locator("h1")).toBeVisible();
  await page.getByRole("button", { name: "Browse operations" }).click();
  await page.getByRole("searchbox").fill("satellite/layer");
  await page.locator("#paths a").click();
  await expect(page.locator("#param-name")).toHaveValue("change.png");
  await page.getByRole("button", { name: "Send request" }).click();
  await expect(page.locator("#preview")).toBeVisible();
  await expect
    .poll(() => page.locator("#preview").evaluate((el: HTMLImageElement) => el.naturalWidth))
    .toBeGreaterThan(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  expect(health).toEqual({ external: [], errors: [] });
});
