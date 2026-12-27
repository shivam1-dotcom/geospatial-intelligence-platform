// Run the live historical demo and export its matching report. See docs/DEMO.md.
import { chromium } from "@playwright/test";
import assert from "node:assert/strict";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { parseArgs } from "node:util";
import { recordPage } from "./recording.mjs";

const opts = parseArgs({
  options: {
    out: { type: "string", default: "runs/tour" },
    check: { type: "boolean", default: false },
    stills: { type: "boolean", default: false },
  },
}).values;
const out = resolve(import.meta.dirname, "../..", opts.out);
const url = new URL(process.env.GEOMIND_URL || "http://127.0.0.1:8317");
if (
  !["127.0.0.1", "localhost", "[::1]"].includes(url.hostname) ||
  !["http:", "https:"].includes(url.protocol) ||
  url.username ||
  url.password
)
  throw Error("Use an unauthenticated local demo.");
const stage = new URL("/__tour.html", url);
const test = opts.check;
const fmt = (x, n = 0) => x.toLocaleString("en-US", { maximumFractionDigits: n });
const file = (s) => resolve(out, s);
await mkdir(resolve(out, ".."), { recursive: true });
await mkdir(out); // Never overwrite an earlier demonstration.
const browser = await chromium.launch({ channel: process.env.GEOMIND_BROWSER || undefined });
let stop;
try {
  const page = await browser.newPage({
    viewport: { width: 1600, height: 900 },
    locale: "en-US",
    acceptDownloads: true,
  });
  const problems = [];
  page.on("pageerror", (e) => problems.push(e.message));
  page.on("response", (r) => {
    if (r.status() >= 400) problems.push(r.status() + " " + new URL(r.url()).pathname);
  });
  const html = await readFile(new URL("./stage.html", import.meta.url), "utf8");
  await page.route(stage.href, (r) => r.fulfill({ contentType: "text/html", body: html }));
  const capture = (suffix) =>
    page
      .waitForResponse((r) => new URL(r.url()).pathname.endsWith("/api/v1/" + suffix) && r.ok())
      .then((r) => r.json());
  const context = capture("context"),
    observed = capture("mobility/statistics");
  await page.goto(stage.href);
  const app = page.frameLocator("iframe");
  const button = (name) => app.getByRole("button", { name, exact: true });
  const heading = (name) => app.getByRole("heading", { name, exact: true });
  const idle = () => app.locator('.insights[aria-busy="false"]').waitFor();
  const pause = (ms) => page.waitForTimeout(test ? Math.min(ms, 250) : ms);
  const chapters = [];
  async function state(name, ms) {
    await pause(400);
    if (opts.stills) await page.screenshot({ path: file(name + ".png") });
    await pause(ms - 400);
  }
  async function caption(step, description) {
    chapters.push({ step, description });
    console.log(step, description);
    await page.evaluate(
      ([step, description]) => {
        document.querySelector("#step").textContent = step;
        const s = document.querySelector("#caption");
        s.textContent = description;
        if (s.scrollHeight > 78) throw Error("Caption exceeds the stage");
        s.animate(
          [
            { opacity: 0, transform: "translateY(6px)" },
            { opacity: 1, transform: "translateY(0)" },
          ],
          { duration: 240 },
        );
      },
      [step, description],
    );
  }
  async function click(target) {
    await target.scrollIntoViewIfNeeded();
    const rect = await target.boundingBox();
    assert(rect, "Target missing");
    await page.evaluate(({ x, y, width, height }) => {
      const el = document.querySelector("#pointer");
      el.style.left = x + width / 2 + "px";
      el.style.top = y + height / 2 + "px";
      el.style.opacity = 1;
    }, rect);
    await target.hover();
    await pause(580);
    await page.locator("#pointer").evaluate((el) => el.classList.add("hit"));
    await pause(150);
    await target.click();
    await pause(130);
    await page.locator("#pointer").evaluate((el) => {
      el.style.opacity = 0;
      el.classList.remove("hit");
    });
    await page.mouse.move(2, 2);
  }
  const [meta, frame] = await Promise.all([context, observed]);
  const key = meta.zone_ids.indexOf(230);
  assert(key >= 0 && frame.model === "lightgbm" && frame.horizon === 60);
  assert.equal(frame.index, meta.default_index);
  assert.match(frame.issue, /^2024-06-01T18:00/);
  await app.locator(".map-bubble").first().waitFor();
  await app.locator(".summary .hero-count").waitFor();
  await idle();
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(test ? 500 : 1500);
  if (!test) stop = await recordPage(page, file("GeoMind-Walkthrough.mp4"));
  await state("00-start", 3400);
  await caption(
    "01 / Citywide",
    "At 6 pm in New York, the following hour has " +
      fmt(frame.actual.reduce((a, b) => a + b, 0)) +
      " recorded pickups across " +
      meta.zone_ids.length +
      " taxi zones.",
  );
  await page.locator("aside").evaluate((el) => {
    el.hidden = true;
  });
  await state("01-city", 3400);
  const search = app.getByLabel("Search zones");
  await caption(
    "02 / Zoom in",
    "Search for Times Square. The timeline, map and local counts follow the selection.",
  );
  await click(search);
  await search.pressSequentially("Times Sq", { delay: test ? 5 : 85 });
  await pause(700);
  await click(app.locator(".results button").first());
  await app.locator(".summary h2").filter({ hasText: "Times Sq" }).waitFor();
  await idle();
  await state("02-zone", 2500);
  await caption(
    "03 / Forecast",
    "The model can use pickups reported by 5:45 pm. Compare its next-hour estimate with what happened.",
  );
  await click(button("Forecast"));
  await heading("Actual vs. forecast").waitFor();
  await idle();
  await state("03-forecast", 2600);
  await caption(
    "03 / Forecast",
    "LightGBM predicted " +
      fmt(frame.forecast[key], 1) +
      " pickups. The actual count of " +
      fmt(frame.actual[key]) +
      " lies inside its 90% interval of " +
      fmt(frame.lower[key], 1) +
      " to " +
      fmt(frame.upper[key], 1) +
      ".",
  );
  await state("04-interval", 4300);
  await click(button("Clear selected zones"));
  await click(button("Reset map"));
  await caption(
    "04 / Dispatch",
    "Return to the whole city. The starting stock of 1,500 available cars is simulated from earlier arrivals.",
  );
  await click(button("Fleet"));
  const stock = app.getByLabel("Available vehicles");
  await stock.fill("1500");
  await state("05-input", 2500);
  const plan = capture("fleet/allocate");
  await click(button("Plan allocation"));
  const solution = await plan;
  const allocation = solution.allocation;
  assert.equal(
    allocation.allocated.reduce((a, b) => a + b, 0),
    1500,
  );
  await heading("1,500 cars allocated").waitFor();
  await caption(
    "04 / Dispatch",
    fmt(allocation.moved) +
      " cars move between zones. The amber links show transfers. The plan accounts for all " +
      fmt(allocation.vehicles) +
      " cars.",
  );
  await state("06-allocation", 4300);
  await caption(
    "05 / Stress test",
    "What happens with 20% fewer available drivers? Keep the observed pickup volume fixed.",
  );
  await click(button("Compare in simulator"));
  await click(button("Fleet −20%"));
  await state("07-scenario", 2700);
  const comparing = capture("simulation/compare");
  await click(button("Compare policies"));
  const scenario = await comparing;
  const sim = scenario.comparison;
  await app.locator(".policy-results tbody tr").last().waitFor();
  assert.equal(sim.results.length, 5);
  const result = sim.results.find((x) => x.policy === scenario.parameters.policy);
  assert.equal(result.vehicles, 1200);
  assert.equal(sim.reference.vehicles, 1500);
  assert.equal(result.requests, sim.reference.requests);
  await caption(
    "06 / Outcome",
    "With " +
      fmt(result.vehicles) +
      " cars the selected rule serves " +
      fmt(result.served) +
      " simulated trips, down from " +
      fmt(sim.reference.served) +
      " in the reference hour.",
  );
  await state("08-reference", 4600);
  await app
    .locator(".policy-results")
    .evaluate((el) => el.scrollIntoView({ block: "center", behavior: "smooth" }));
  await caption(
    "06 / Outcome",
    "Each strategy sees the same generated requests. Compare services, empty distance and modeled relocation cost.",
  );
  await state("09-policies", 4400);
  await caption(
    "07 / Evidence",
    "Save both the machine-readable scenario and its printable analytical brief. A shared report ID ties them together.",
  );
  await click(button("Open report"));
  const jsonButton = app.getByRole("button", { name: /reproducible report/ });
  await jsonButton.waitFor();
  await state("10-reports", 2000);
  const save = async (target, suffix) => {
    const downloaded = page.waitForEvent("download");
    await click(target);
    const path = file("GeoMind-Scenario." + suffix);
    await (await downloaded).saveAs(path);
    return readFile(path, "utf8");
  };
  const report = JSON.parse(await save(jsonButton, "json"));
  const brief = await save(app.getByRole("button", { name: /analytical brief/ }), "html");
  assert.equal(report.issue, frame.issue);
  assert.equal(report.citywide_fleet.id, scenario.id);
  assert.equal(report.citywide_fleet.comparison.reference.served, sim.reference.served);
  assert.deepEqual(
    report.citywide_fleet.comparison.results.map((row) => [row.policy, row.served]),
    sim.results.map((row) => [row.policy, row.served]),
  );
  assert.equal(report.citywide_fleet.allocation.vehicles, result.vehicles);
  assert.equal(report.request.scenario.reference_vehicles, sim.reference.vehicles);
  assert.equal(report.zones.length, meta.zone_ids.length);
  assert(brief.includes(report.id));
  await caption(
    "07 / Evidence",
    "Both files carry report ID " + report.id + ". Reopen the JSON to reproduce this comparison.",
  );
  await state("11-downloads", 3600);
  await page.locator("aside").evaluate(
    (el, loss) => {
      el.querySelector(".tag").textContent = "One simulated hour   /   20% fewer cars";
      el.querySelector("h1").textContent = loss + " fewer trips\nserved in replay";
      el.querySelector("#description").textContent =
        "Compare more dates and actual fleet availability before changing a shift. The simulation cannot measure real unmet demand.";
      el.hidden = false;
    },
    fmt(sim.reference.served - result.served),
  );
  await state("12-conclusion", 5200);
  assert.deepEqual(problems, []);
  const finish = stop;
  stop = null;
  const duration = finish ? await finish() : null;
  await writeFile(
    file("tour.json"),
    JSON.stringify(
      {
        report: report.id,
        scenario: scenario.id,
        issue: frame.issue,
        browser: browser.version(),
        seconds: duration,
        chapters,
      },
      null,
      2,
    ) + "\n",
  );
  console.log({ report: report.id, duration });
} finally {
  if (stop) await stop().catch(() => {});
  await browser.close();
}
