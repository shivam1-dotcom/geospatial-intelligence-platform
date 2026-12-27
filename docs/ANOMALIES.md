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
