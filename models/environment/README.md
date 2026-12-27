# Environmental model cards

**Purpose** · Historical comparison, urban studies and evaluation of archived inputs. Use official services for present conditions or public warnings. Inputs have limited geography and can be revised. Each JSON record contains numerical arrays, parameters or LightGBM model text and original analysis identifiers. Verify the relevant report's hash before restoring a downloaded artifact.

| Artifact | Inputs, selection and scope | Limitations |
|---|---|---|
| [Station interpolation](pm25-spatial.json) | 2023 spatial holdouts selected IDW with power 1. Estimates a missing site's daily mean from surrounding sites. | Thirteen sites across two years. No demonstrated address-level precision. The exploratory covariance failed the spatial association gate. [Study](../../reports/interpolation.json) |
| [PM2.5](pm25-day.json) | New York and New Jersey, 13 sites. Prior daily readings, coordinates and calendar terms. Selected L1 LightGBM. | July–December 2024 MAE 2.76 µg/m³. Little evidence of improvement over persistence. [Results](../../reports/environment-forecast.json) |
| [Daily precipitation](precip_mm-day.json) | Five gauges, preceding readings, calendar and location. Daily L1 LightGBM and a binary model at 1 mm. | Pooled 90% intervals covered only 64% of wet days. Availability of prior summaries is assumed. [Results](../../reports/environment-forecast.json) |
| [Archived outlook](precip-outlook.json) | Four gauges with a reported observation time. Archived ECMWF IFS and NOAA GFS at a nominal 48-hour lead. L1 LightGBM median and logistic wet-day probability. | The forecasts can combine several runs. On 2025 the median improved on the equal average. Midrange probabilities underestimated occurrence. Wet-day interval coverage was 79%. [Results](../../reports/precip-outlook.json) |

Refer to the [environment methods](../../docs/ENVIRONMENT.md) and [sources](../../DATA_SOURCES.md). Keep the separate study periods and station sets when comparing results. The intervals are historical residual diagnostics. Future distribution shifts, reporting delays and localized extremes can reduce coverage.
