import { test, expect } from "@playwright/test";

test("screen, reweight, compare, inspect mapped observations and export", async ({
  page,
  request,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const ctx = await (await request.get("/api/v1/sites/context")).json();
  const initial = await (
    await request.post("/api/v1/sites/screen", { data: { business: "restaurant" } })
  ).json();
  await page.goto("/");
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  await button("Locations").click();
  const lead = page.getByTestId("site-lead");
  const list = page.locator(".site-list");
  await expect(lead).toContainText(initial.sites[0].name);
  await expect(page.locator(".region-field")).toBeVisible();
  await expect(page.locator(".domain-pin")).toHaveCount(5);
  await list.getByRole("button").nth(1).click();
  await expect(lead).toContainText(initial.sites[1].name);
  await button("Follow leader").click();
  await expect(lead).toContainText(initial.sites[0].name);
  const order = await list.getAttribute("data-order");
  await page.getByText("Weights and costs", { exact: true }).click();
  await page.getByLabel("Same category weight").fill("0");
  await expect(list).toBeVisible();
  await expect(list).not.toHaveAttribute("data-order", order!);
  await button("Reset weights").click();
  await expect(list).toHaveAttribute("data-order", order!);
  await page.getByLabel("Scoring method").selectOption("weighted");
  await page.getByText("Weights and costs", { exact: true }).click();
  await page.getByRole("combobox", { name: "Service", exact: true }).selectOption("warehouse");
  await expect(page.locator(".site-status")).toContainText(ctx.pluto.eligible + " scored");
  await expect(lead).toContainText("storage or loft");
  await button("Compare").click();
  await expect(page.getByRole("img", { name: "Relative site comparison" })).toBeVisible();
  await page.getByRole("combobox", { name: "Site B", exact: true }).selectOption({ index: 2 });
  await page.getByLabel("Map layer").selectOption("nearby");
  await expect(page.locator(".domain-key")).toContainText("Same category");
  await expect(page.locator(".domain-layer path").first()).toBeVisible();
  await page.getByLabel("Map layer").selectOption("density");
  await expect(page.locator(".region-field")).toBeVisible();
  const save = page.waitForEvent("download");
  await button("Export analysis").click();
  const data = JSON.parse(
    Buffer.concat(await (await (await save).createReadStream()).toArray()).toString(),
  );
  expect(data.study).toEqual(ctx.id);
  expect(data.layer).toEqual("density");
  expect(data.comparison).toEqual(data.rankings.sites[3].id);
  expect(data.coverage.coverage).toHaveLength(data.tracts.length);
  expect(
    data.rankings.sites.every((s: { values: { storage: number } }) => s.values.storage > 0),
  ).toBeTruthy();
  expect(errors).toEqual([]);
});

test("facility plan responds to hard budget and existing services on a phone", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  await button("Locations").click();
  await page.getByRole("combobox", { name: "Service", exact: true }).selectOption("hospital");
  await page.getByRole("combobox", { name: "Candidates", exact: true }).selectOption("Brooklyn");
  await button("Network").click();
  const panel = page.locator(".site-panel");
  await expect(panel).toContainText("Selected network");
  await expect(panel).toContainText("additional residents");
  await page.getByLabel("Objective").selectOption("p_median");
  await page.getByLabel("New sites").selectOption("3");
  await page.getByLabel("Keep existing services").uncheck();
  await expect(panel).toContainText("Checked 56 sets");
  await expect(panel).not.toContainText("additional residents");
  await page.getByText("Weights and costs", { exact: true }).click();
  await page.getByText("Lease assumptions", { exact: true }).click();
  await page.getByLabel("Default rent ($/month)").fill("1000");
  await page.getByLabel("Total monthly budget ($)").fill("2999");
  await expect(panel).toContainText("No set of the requested size");
  await expect(button("Export analysis")).toBeDisabled();
  await page.getByLabel("Total monthly budget ($)").fill("3000");
  await expect(panel).toContainText("Assumed cost $3,000");
  await expect(page.locator(".domain-pin")).toHaveCount(3);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  ).toBeTruthy();
});
