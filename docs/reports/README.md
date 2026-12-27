# GeoMind AI research and decision briefs

| Reader | Report | Web version |
| --- | --- | --- |
| Operations and planning teams | [Where to position the fleet · PDF, 5 pages](GeoMind-Executive.pdf) | [Read on GitHub](GeoMind-Executive.md) |
| Data science and engineering teams | [Forecasting urban mobility · PDF, 12 pages](GeoMind-Technical.pdf) | [Read on GitHub](GeoMind-Technical.md) |

Both papers draw on frozen [study outputs](../../reports). The June 2024 mobility analysis uses a simulated reporting lag. Repositioning costs, services and access changes are model scenarios. They are unsuitable for inferring realized profit, dispatch performance or clinical access. See the [assumptions](../../KNOWN_LIMITATIONS.md), [model card](../../MODEL_CARD.md), [experimental protocols](../../EXPERIMENTS.md) and [provider terms](../../DATA_SOURCES.md).

## Rebuild the papers offline from checked-in results

Run at the repository root. Only the first installation of the print dependencies needs a network connection. A separate environment keeps report tooling out of serving images.

```sh
uv run --no-project --with-requirements scripts/briefs/requirements.txt python -m scripts.briefs --verify
uv run --no-project --with-requirements scripts/briefs/requirements.txt python -m scripts.briefs --folder runs/papers
```

Without `--folder` or `--verify` the command rewrites the four files in this directory. The generator draws the map from the simplified taxi polygons, checks the total against the training panel and reads the numerical tables from the JSON archives. Verification compares the text, links, drawing commands and Markdown. Compressed PDF streams can differ across platforms.

Human interpretation is specific to this study. On a new data release, rerun the relevant studies, review each inference against the new output and inspect the rendered pages before committing. The PDF evidence links open this repository's main branch. To audit a historical revision use its Markdown edition so relative paths stay in that revision.
