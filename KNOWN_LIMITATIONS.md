# Limits of interpretation

Completed taxi records omit unserved requests and vehicle availability. Monthly files cannot support live dispatch. Travel between zone representatives is an approximation. Modelled service is a scenario result. Zone-level inference is sensitive to boundaries and cannot establish individual behaviour or pedestrian footfall.

- [Historical corridor routing](docs/ROUTING.md#historical-corridor-scenarios) has selective sensor coverage, an assumed street-speed baseline and no independent lane ground truth. A shortcut can switch to streets with no observations. Compare coverage and the reported sensitivity before drawing conclusions.

The imagery study covers a regional square crossing administrative boundaries. The annual reference is model-derived from related imagery. Seasonal and radiometric differences, mixed pixels, shadows, clouds and imperfect reference maps can all produce apparent changes. Never infer construction permits, turnover or individual objects below image support. Surface temperature and ambient air temperature are different quantities.

- The [cover models](models/satellite) agree reasonably well with related annual maps on homogeneous classes. The change detectors miss most reference transitions. Predicted and reference net built area move in opposite directions on identical support. Treat the review clusters as hypotheses only.

- Prior-day environmental records assume source availability. Test PM2.5 MAE did not improve on persistence and only 64% of wet days were inside the station-only precipitation intervals. [Results and assumptions](docs/ENVIRONMENT.md#one-published-day-ahead).

- [Terrain screening](docs/ENVIRONMENT.md#topography-and-recorded-flooding) performed poorly in the non-tidal FloodNet cohort. Dates of deployment cannot verify uptime. Elevation tiles use different acquisition periods. No output predicts storms, water depth, casualties or safety.

- The [pickup anomaly benchmark](docs/ANOMALIES.md) demonstrates ranking, workload and reaction to artificial changes. There is no ground-truth incident registry. Winter comparisons favor increases in June. A volume gate can leave geographically sparse areas unreviewed. A different temporal, spatial or traffic reference can change the alert count materially.

### Copilot

The analyst supports specific English intents, a bounded set of places and time windows, and archived studies. A valid SQL result may still answer a misunderstood question. Check the interpreted scope, period and measures. The [first evaluation](BENCHMARKS.md#geomind-copilot) includes a serious example involving refused trips. Corrections passed the reused prompts. Unseen user language still needs monitoring. Chat history is per tab. Canceled server computation can still finish. The local language model is optional and has low raw proposal accuracy. It never decides access or supplies numerical evidence. The configurable external provider was tested with transport doubles only.

### Operational scope

The [release rehearsal](docs/OPERATIONS.md) runs on one host. The tracker and deployment journal have separate commit boundaries. Check the mirrored generation and retry alias updates after an interruption. Operator attribution assumes restricted access to the deployment folder. Catalog digests do not authenticate a malicious replacement of every file. Use a trusted build, read-only distribution and external signing controls for deployment across trust boundaries.

Conditional error monitoring covers short weekly windows on one held-out month. A 95% interval here is exploratory and does not adjust for repeated checks. The last two dates have no conditional interval. Coverage of nominal 90% bounds fell to 66.96% at LaGuardia in June 1-7. Forecasts do not identify the cause, and alerting alone cannot establish retraining value.

The supplemental TLC service map covers only three recorded trip classes. Differences in service rules and coverage affect comparisons. Shares apply to observed records within this subset. They do not measure customer preference, unique riders, population or latent demand. The core prediction and dispatch workflow retains its original Yellow target. Ranged scans cannot restore the exact raw files after an upstream revision without an independent archive.

The civic layers summarize separately dated public records. Unassigned collisions may be geographically biased. Permit start times can represent setup and approved conditions can differ from actual street closures. Facility rows may be programs at the same address. Meter and block-face inventories do not measure spaces, availability, prices or current regulations. Reports and applications must never be interpreted as real-time safety guidance.

## Release boundaries

- A fresh browser context can still miss the three-second goal. The [startup measurements](BENCHMARKS.md#startup-variation-and-deferred-panels) include one 5.07-second observation before the client split and a 3.13-second load afterwards. Smaller scripts did not establish faster navigation. The reported response times are local.
- The [accelerator protocol](pipelines/gpu/PROTOCOL.md) excluded one small XGBoost pair for excessive row-level differences. Passing a mean tolerance on another workload provides no per-zone safety guarantee.
- The [frozen language evaluation](BENCHMARKS.md#geomind-copilot) contains 64 English questions. The local language model satisfied every required check on 55 of those questions. Reusing those cases during development reduces their value for testing future versions.
- Rebuilding the historical study requires disk space, upstream archives and compatible dependencies. Rolling historical APIs can revise old values. The [receipts](DATA_SOURCES.md) expose observed versions and hashes. Future byte-for-byte availability is outside the project's control.
- The [hosted study](tests/fixtures/verification/README.md) reconstructs the full register from receipts and checks the bytes of 29 public inputs. Auditing all 226 retained files takes the complete local archive. Hosted verification also depends on three TLC downloads. A changed or unavailable source fails the job. A local restore can read the three matching files from an existing study.
- The [deployment check](docs/DELIVERY.md) uses local containers. The optional Kubernetes and Google Cloud templates have no production uptime, cost, live IAM or managed-service evidence. The release makes no public service guarantee.

[Next experiments](ROADMAP.md#next-experiments) describes what additional observations could resolve these limitations.
