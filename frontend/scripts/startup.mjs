// Time the first useful map, separating browser startup from dashboard navigation.
import { chromium } from "@playwright/test";
import { parseArgs } from "node:util";
import { writeFile, mkdir } from "node:fs/promises";
import { dirname, resolve } from "node:path";

const options = parseArgs({
  options: {
    processes: { type: "string", default: "3" },
    contexts: { type: "string", default: "10" },
    out: { type: "string", default: "runs/browser-startup.json" },
  },
}).values;
const root = resolve(import.meta.dirname, "../..");
const url = new URL(process.env.GEOMIND_URL || "http://127.0.0.1:8317/");
if (
  !["localhost", "127.0.0.1", "[::1]"].includes(url.hostname) ||
  !["http:", "https:"].includes(url.protocol) ||
  url.username ||
  url.password
)
  throw Error("Benchmark an unauthenticated loopback demo.");
const processes = Number(options.processes),
  contexts = Number(options.contexts);
if (
  ![processes, contexts].every((n) => Number.isInteger(n) && n > 0) ||
  processes > 10 ||
  processes * contexts > 100
)
  throw Error("Choose 1 to 10 browser processes and at most 100 total contexts.");
const viewport = { width: 1440, height: 930 };
const samples = [];
const started = new Date().toISOString();
let version;
for (let i = 0; i < processes; i++) {
  const init = performance.now();
  const browser = await chromium.launch({ channel: process.env.GEOMIND_BROWSER || undefined });
  const launch = Math.round(performance.now() - init);
  try {
    version = browser.version();
    for (let j = 0; j < contexts; j++) {
      const page = await browser.newPage({ viewport, locale: "en-US", reducedMotion: "reduce" });
      const errors = [];
      page.on("pageerror", (e) => errors.push(e.message));
      page.on("response", (r) => {
        if (r.status() >= 400) errors.push(r.status() + " " + new URL(r.url()).pathname);
      });
      const before = performance.now();
      await page.goto(url.href, { waitUntil: "domcontentloaded", timeout: 60000 });
      await page.locator('.map-area[data-renderer="canvas"]').waitFor();
      await page.locator(".map-bubble").first().waitFor();
      await page.locator(".summary .hero-count").waitFor();
      await page.evaluate(
        () =>
          new Promise((resolve) =>
            requestAnimationFrame(() => requestAnimationFrame(() => resolve())),
          ),
      );
      const ready_ms = Math.round(performance.now() - before);
      const timings = await page.evaluate(() => {
        const nav = performance.getEntriesByType("navigation")[0];
        const resources = performance
          .getEntriesByType("resource")
          .filter((x) => x.name.startsWith(location.origin + "/"));
        const scripts = resources.filter(
          (e) => e.initiatorType === "script" || new URL(e.name).pathname.endsWith(".js"),
        );
        const api = resources.filter((e) => new URL(e.name).pathname.startsWith("/api/"));
        return {
          document_ttfb_ms: Math.round(nav.responseStart),
          dom_content_ms: Math.round(nav.domContentLoadedEventEnd),
          script_bytes: scripts.reduce((s, r) => s + r.decodedBodySize, 0),
          api: api.map((x) => ({
            path: new URL(x.name).pathname,
            start_ms: Math.round(x.startTime),
            end_ms: Math.round(x.responseEnd),
            bytes: x.encodedBodySize,
          })),
        };
      });
      if (errors.length || !timings.api.some((x) => x.path.endsWith("/mobility/statistics")))
        throw Error(errors.join("\n") || "Missing statistics");
      samples.push({
        browser_index: i + 1,
        context_index: j + 1,
        launch_ms: j === 0 ? launch : null,
        ready_ms,
        ...timings,
      });
      console.log(i + 1, j + 1, ready_ms, timings.script_bytes);
      await page.close();
    }
  } finally {
    await browser.close();
  }
}
function summary(data) {
  const v = data.map((x) => x.ready_ms).sort((a, b) => a - b);
  return {
    n: v.length,
    median_ms: (v[Math.floor(v.length / 2)] + v[Math.ceil(v.length / 2) - 1]) / 2,
    p95_ms: v[Math.ceil(v.length * 0.95) - 1],
    max_ms: v.at(-1),
    under_3s: v.filter((x) => x < 3000).length,
  };
}
const report = {
  started,
  version,
  viewport,
  processes,
  contexts_per_process: contexts,
  method:
    "Local production build. New context each navigation. Clock starts before page.goto and ends after visible canvas, bubble, total and two frames. Browser launch and context creation excluded. Timings within a page are relative to navigation start. Script bytes are decoded sizes at measurement, excluding inline scripts. P95 by nearest rank.",
  navigation: summary(samples),
  first_in_process: summary(samples.filter((x) => x.context_index === 1)),
  samples,
};
const output = resolve(root, options.out);
await mkdir(dirname(output), { recursive: true });
await writeFile(output, JSON.stringify(report, null, 2) + "\n", { flag: "wx" });
console.log(report.navigation);
