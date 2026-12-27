# Reviewing historical changes

A change worth checking is different from a confirmed incident. The first experiment asks which closed 15-minute periods in June look unusual relative to older observations for the same zone. No provider supplied incident labels. Review the [training card](../models/anomalies), [predeclared design](../EXPERIMENTS.md#anomaly-review-protocol), [fit](../reports/anomaly-fit.json) and [full evaluation](../reports/anomaly-evaluation.json).

## Run the study

```sh
uv sync --locked --extra deep
geomind data download --profile full
geomind data process --profile full
geomind anomalies fit
geomind anomalies publish
```

The first analysis command stores the model artifacts and May–June raw detector scores. The second checks versions, tests reproducibility, computes ranks and publishes only historical results to the [offline sample](../data/sample/anomalies/demand).

## How rare was a reading?

For each score, compare with that same zone's 1,536 May 1–16 quarters. Count every earlier score at least as extreme, add one and divide by 1,537. A tie at a common value conveys little evidence. Convert tail shares to negative log values. Average first within each of five families and then across families. This reduces the influence of closely related methods. Compare the resulting composite to that zone's 1,440 May 17–31 quarters with the same rule. The smallest composite tail share is 1/1,441.

Severity is capped at 100. A 10% upper tail corresponds to 33.3, 1% to 66.7 and 0.1% to 100. Use the full-precision rank for decisions. By default require the 1% tail **and** an absolute pickup difference of at least four and 1.5 seasonal scales. A positive deviation indicates a spike, a negative deviation a decline. Seasonality alone, including a busy expected rush hour, does not justify an incident claim.

The first test covered 757,440 June zone-quarters. The ensemble marked 8,776 unusual tails, 2,390 of which passed the size gate. There were 2,274 increases and 116 declines, in 119 zones. Joining consecutive same-sign reviews within a zone gave 1,712 episodes. At the busiest quarter, 34 zones met the review rule. These values quantify workload. They are not confirmed errors or accuracy estimates.

## Are changes detectable?

Use a separate copy of 2,048 points from 49 zones, drawn from 50,026 eligible June observations. All had a reference mean and realized count of at least eight and a standardized residual within ±1. At one location and quarter at a time, increase or reduce the count, leaving all past data and other locations unchanged. Round half up. The table shows the share passing both the 1% tail and size gates. There were no reviews on these selected unmodified cases because of the residual restriction. This is not evidence of a zero false-positive rate.

| Detector | Natural June reviews | +50% | Double | Half | Zero |
|---|---:|---:|---:|---:|---:|
| Z | 2,730 | 1.9% | 38.1% | 0.1% | 28.8% |
| MAD | 2,564 | 2.0% | 33.3% | 0% | 20.5% |
| Isolation Forest | 2,961 | 1.3% | 27.6% | 36.3% | 87.8% |
| Local outlier factor | 47 | 0% | 0% | 0% | 0.2% |
| One-class SVM | 2,781 | 2.1% | 19.4% | 20.8% | 83.0% |
| Dense autoencoder | 874 | 1.2% | 2.7% | 15.9% | 65.4% |
| LSTM autoencoder | 625 | 1.1% | 4.2% | 6.4% | 38.5% |
| CUSUM | 17,841 | 28.0% | 39.5% | 21.3% | 40.8% |
| Spatial contrast | 2,411 | 5.8% | 48.1% | 11.0% | 66.3% |
| Ensemble | 2,390 | 1.8% | 28.6% | 11.7% | 69.2% |

**Implication** · No universal winner. Spatial contrast was more sensitive to isolated doublings at a similar workload. Isolation Forest caught more complete losses. The two reconstruction models were weak on increases. The CUSUM raw tail flagged 42.5% of unchanged challenge points, indicating persistent shifts relative to the winter reference. Avoid using it in isolation. The stress tests do not cover correlated regional disruptions or intervention outcomes.

## External timing checks

Compare six preselected zones between 10 am and 5 pm on each designated date with the same hours on the other four June Sundays. Each row represents 168 zone-quarters and a fixed set of broad neighbourhoods.

| Study window | Recorded pickups | Other Sunday mean | Reviews | Other Sunday mean reviews |
|---|---:|---:|---:|---:|
| [June 9, Fifth Avenue](https://ny1.com/nyc/all-boroughs/news/2024/06/09/new-yorkers-celebrate-at-annual-puerto-rican-day-parade) | 6,420 | 7,942.75 | 6 | 1.25 |
| [June 30, lower Fifth Avenue and Village](https://www.nyc.gov/assets/cecm/downloads/pdf/june-2024-pride-street-closures-info.pdf) | 1,740 | 3,647.75 | 23 | 0 |

Every event-window review was a decline. Road restrictions, service availability, weather, reporting and ordinary calendar variation are possible explanations. These comparisons establish temporal coincidence only. Neither a taxi zone nor a date identifies parade participants.

## Does conditioning on the rest of the city help?

The [follow-up design](../EXPERIMENTS.md#anomaly-follow-up-registered-before-scoring-july) preserves June as the first test and adds the independent July 2024 file. After running the June study, run the following.

```sh
geomind anomalies conditional
geomind anomalies july
python -m scripts.anomaly_workload
```

The [conditional expectation](../models/anomalies-conditional) is computed **after** the quarter closes. A busy city and unusually high demand at one location can carry different meanings. The model uses earlier pickups and activity at the same time elsewhere in NYC, excluding the focal count. The rolling alternative only uses the four previous occurrences of that weekday around that time.

For each alternative rank the absolute square-root Poisson deviance in four expected-activity bands using June 1–15. Freeze the largest June 16–30 review volume within the original ensemble budget (1,251), preserving ties. This gave 1,250 reviews for rolling and 1,248 for conditional. Keep the original ensemble and spatial rules unchanged. Differences still need to exceed both size gates. For these alternatives the second gate uses 1.5 times the square root of the expected count with a scale floor of one.

The [July test](../reports/anomaly-july.json) covers 782,688 recorded zone-quarters. The four rightmost columns are sensitivities to isolated artificial changes at the same 2,048 sampled points across 49 zones.

| Rule | Observed reviews | Declines | July 4 reviews | +50% | Double | Half | Zero |
|---|---:|---:|---:|---:|---:|---:|---:|
| Ensemble | 1,836 | 682 | 433 | 2.2% | 20.5% | 4.8% | 50.1% |
| Spatial | 1,636 | 50 | 122 | 8.9% | 47.8% | 5.8% | 53.0% |
| Rolling | 3,878 | 2,590 | 1,086 | 7.6% | 44.4% | 10.0% | 99.2% |
| Conditional | 2,422 | 917 | 179 | 18.8% | 66.7% | 22.6% | 100% |

The baseline changed the meaning of a decline. July 4 accounted for 28% of the rolling reviews. Even the best rule missed most 50% increases. On unchanged sampled cells the conditional rule marked 0.20% and rolling marked 0.44%. The winter rules marked none by design. Mean absolute differences from observed pickups were 1.310 for winter, 1.280 for rolling and 0.982 for conditional. Those are descriptive errors for expectations of a closed quarter.

### How much is due to higher review volume?

A [separate analysis](../reports/anomaly-workload.json) matched workloads using July scores **after observing July**, making it a retrospective comparison. At 1,636 reviews the conditional rule detected 59.8% of the injected doublings versus 47.8% with spatial contrast. Both reached this budget without splitting a tie. The difference was +12.0 percentage points (95% paired day bootstrap range +9.3 to +14.6). In a broader sample of 2,048 cells with at least eight pickups, the difference was +9.8 points (+8.1 to +11.7). Other budgets can require fractional weighting of tied cases. The script publishes both boundaries and the weighting. These ranges condition on the fitted models, July thresholds and available dates.

For a team looking for isolated changes with access to the entire closed panel, the conditional rule deserves a monitored trial. Keep a separate citywide and delivery check. A simultaneous shock can move the reference along with the observation. Verify alert value against an independently adjudicated queue before relying on either method for operations.

## Sensor reviews

After the [traffic study](ROUTING.md) and [environment release](ENVIRONMENT.md) run `geomind anomalies sensors`. Each site or link has its own historical reference and empirical rank. Both the 1% upper-tail rule and the minimum physical change must hold. At least 100 comparisons are required. [Protocol](../EXPERIMENTS.md#traffic-and-environment-review-protocol) · [Results](../reports/anomaly-sensors.json)

| Source | Review period in 2024 | Minimum change | Scored | Gaps | Above / below |
|---|---|---:|---:|---:|---:|
| DOT travel time | June 15–30 | 30 s | 114,996 | 1,740 | 1,389 / 0 |
| EPA PM2.5 | July–December | 5 µg/m³ | 2,372 | 20 | 4 / 4 |
| NOAA precipitation | July–December | 10 mm | 920 | 0 | 4 / 0 |

For traffic compare actual travel times with the typical May quarter for the link, distinguishing weekends. For daily monitors compare signed log-transformed readings to the station median. A zero rainfall day is common. Unusually low particle readings also warrant a review of instrument noise. A missing value in the analysis can result from earlier validation filters.

An unchanged speed and travel time pair over eight consecutive quarters raises a possible telemetry issue from the eighth reading. There were no such runs meeting that test in the evaluation period. A provider failure needs independent evidence. Measuring ingestion delay requires a receipt timestamp and a documented allowance. These archives supply neither. The [quality rules](../geomind/anomalies/quality.py) keep such cases separate from the physical measurement. No threshold here is a health, emergency or traffic safety guideline.

## Read the offline archives

Use the read-only endpoints below after starting `geomind serve`. The archives are historical releases. A missing study may be omitted. A mismatched checksum, zone order or sensor release blocks the response. Set `GEOMIND_ANOMALIES` to use an alternate release directory matched to the installed source bundles.

```sh
curl 'http://127.0.0.1:8000/api/v1/anomalies/context'
curl 'http://127.0.0.1:8000/api/v1/anomalies?layer=june&kind=down&start=2024-06-30'
curl 'http://127.0.0.1:8000/api/v1/anomalies/detail?layer=june&site=230&index=1324'
curl 'http://127.0.0.1:8000/api/v1/anomalies?layer=july&method=conditional&order=change'
curl 'http://127.0.0.1:8000/api/v1/anomalies?layer=travel&kind=quality'
```

- Context lists available methods and column identifiers by layer. Pass site identifiers as strings to preserve leading zeros.
- The queue accepts inclusive local dates, one site, kind, ordering, offset and limit (maximum 200). The per-day and per-location counts span **all** matching pages. The location index identifies its first match under that ordering. Totals for increases, declines and quality gaps respect the chosen dates and site before applying the kind filter.
- Detail returns every location in the same interval and every method at that location. It also gives the full local day for quarter-hour data or 31 surrounding daily measurements, clipped to the study. These timelines include later intervals for retrospective review. Inspect the flags calculated at each interval to avoid rounding effects.

### As of a replay time

`GET /api/v1/anomalies/recent?issue=14660` uses the mobility **index**, unlike the per-archive indices returned in each match. With a one-bin availability delay it excludes the current and immediately preceding 15-minute quarters. The window is the last four available quarters, shortened at the opening of June. It returns an explicit unavailable state before the first complete observation has cleared that delay. Each match links to a separate retrospective investigation. The extra history displayed during an investigation is never an input to an earlier forecast.
