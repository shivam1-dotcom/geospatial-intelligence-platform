# Graph pickup forecaster

This is the prespecified seed-42, no-weather graph challenger. It uses 10,744 parameters to estimate 15-, 30- and 60-minute pickup totals jointly for 263 zones. The [run manifest](run.json) contains the exact configuration, losses, interval calibration, artifact checksums and hardware. [Graph receipt](graph.json) and [support matrices](relations.npz) describe how messages are formed. Model weights are stored as [Safetensors](weights.safetensors).

## Sources and timing

The input is the same [January–June 2024 Yellow Taxi study](../../../DATA_SOURCES.md) as the reference. All directed graph edges derive from trips ending before May 1 at 03:45 UTC. The newest count at an issue is the quarter-hour ending 15 minutes earlier. Eight recent bins and previous day and week signals feed a temporal convolution. Zone embeddings and static and calendar features feed the same residual state. Weighted PyG aggregation combines shared boundary, inverse distance, outgoing traffic, incoming traffic and an incoming matrix chosen by the current six-hour local time band and weekend. Softmax weights sum to one across supports. The learned shares describe the fit and cannot establish the causal relevance of particular trips.

The residual head multiplies a recent and seasonal prior plus a small recovery floor by a bounded positive adjustment. This ensures nonnegative predictions. The three horizons are estimated jointly without enforcing monotonicity. Do not subtract heads to build a new interval forecast. The regularized count objective includes an absolute error term.

## Evaluation

Sample 1,536 training times and all 263 zones per time. Six training epochs, width 16, dropout 0.1, batch 16, AdamW with learning rate 0.004. Select by validation loss on an hourly subset of May 1–16, with a 15-minute embargo at boundaries. Epoch 6 won for this fit. Separate May 17–31 calibration sets marginal widths. The June holdout ends at 23:00 Eastern on June 30 for every head, so shorter heads have fewer rows than single-horizon baselines.

| Minutes | Zone windows | Validation MAE | June MAE | Marginal 90% coverage |
|---:|---:|---:|---:|---:|
| 15 | 756,651 | 1.143 | 1.156 | 90.06% |
| 30 | 756,651 | 1.881 | 1.921 | 90.03% |
| 60 | 756,651 | 3.262 | 3.356 | 89.98% |

Runtime for this CPU training, selection and scoring run was 300.578 seconds with two threads. This single fit's 60-minute MAE is below the reference by about 0.092 pickup per zone. It also underpredicts by an average of 1.005 pickups per zone. The graph model uses different histories, a seasonal skip and different sampling from LightGBM. The headline difference does not isolate the value of graph connectivity. Review [paired study methods](../../../EXPERIMENTS.md) and the [reference model card](../../../MODEL_CARD.md). The published model remains a research comparison. A new untouched period and segment-level coverage review would be needed for a deployment decision.

## Reproduce

From the repository root, build the full panel, then use the CPU deep extra.

```shell
uv run geomind spatial build-graph --profile full
uv run --extra deep geomind train --profile full --model stgcn
uv run python scripts/publish_graph.py b2b46ffe21dd557b
```

Use your resulting run ID in the last command if dependencies or source files changed. The native local training folder also holds predictions for analysis. The dashboard copy is [repacked by horizon](../../../data/sample/nyc/challenger.json). Verified trained weights can be loaded after a matching graph and panel build with `geomind.research.train.restore(Settings(profile="full"), Path("models/nyc/stgcn"))`. The input and graph order must agree exactly. The default offline dashboard needs neither the training data nor a PyTorch installation.
