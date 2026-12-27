import { copyFile } from "node:fs/promises";

// The Next static export does not preserve MapLibre's sibling module URL.
const worker = new URL("./maplibre-gl-worker.mjs", import.meta.resolve("maplibre-gl"));
await copyFile(worker, "public/maplibre-gl-worker.mjs");
