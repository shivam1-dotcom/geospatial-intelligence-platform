import { test, expect } from "@playwright/test";

test("sensor models, delay response and distinct recorder counts follow the map", async ({
  page,
  request,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const meta = await (await request.get("/api/v1/traffic/context")).json();
  await page.goto("/");
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  await button("Traffic").click();
  const panel = page.getByRole("complementary", { name: "Traffic insights" });
  await expect(panel.getByRole("heading", { name: "Traffic intelligence" })).toBeVisible();
  await expect(page.locator(".domain-layer .hit-line")).toHaveCount(meta.sensors.length);
  await expect(panel).toContainText("test coverage");
  await expect(page.locator(".attribution")).toContainText("NYC DOT");
  const change = page.waitForResponse(
    (r) => r.url().includes("/traffic/snapshot?") && r.url().includes("model=gcn_lstm"),
  );
  await page.getByLabel("Travel-time model").selectOption("gcn_lstm");
  const before = await (await change).json();
  await expect(panel).toContainText("test coverage");
  await button("Next quarter").click();
  await expect(panel).toContainText(before.end.slice(11, 16));
  await page.getByLabel("Map layer").selectOption("groups");
  await expect(panel).toContainText("Profile group");
  await button("Locate").click();
  await button("Fit road study").click();
  await button("Delay test").click();
  await expect(panel).toContainText("Initial scenario");
  await page.getByLabel("Travel time increase").fill("100");
  await expect(panel).toContainText("Add 100%");
  await page.getByLabel("Delay horizon").fill("3");
  await expect(panel).toContainText("Response after 45 minutes");
  const saving = page.waitForEvent("download");
  await button("Export analysis").click();
  const saved = JSON.parse(
    Buffer.concat(await (await (await saving).createReadStream()).toArray()).toString(),
  );
  expect(saved.study).toBe(meta.id);
  expect(saved.shock.shocked_seconds).toBeCloseTo(saved.shock.observed_seconds * 2, 2);
  expect(saved.frame.t).toBe(before.t + 1);
  await button("Counters").click();
  await expect(panel).toContainText("Typical 15-minute count");
  await expect(page.locator(".domain-layer circle")).toHaveCount(meta.recorder_sites);
  await page.getByLabel("Recorder and direction").selectOption("1");
  await expect(page.locator(".domain-layer .hit-line")).toHaveCount(0);
  await button("Roads").click();
  await expect(panel).toContainText("Travel-time model");
  expect(errors).toEqual([]);
});
