# Model card · retrospective pickup changes

**Purpose** · Prioritize completed 15-minute pickup observations for human review in the 263 Yellow Taxi reporting zones. Counts reflect trips, including possible supply effects and reporting gaps. No rejected requests, individual riders or vehicle availability enter these models. Do not treat a flagged interval as a verified incident or a future dispatch forecast.

## Data and time

Use the January–June 2024 [reconciled TLC panel](../../DATA_QUALITY_REPORT.md). Operate on quarter-hours in chronological UTC order. The seasonal key uses local weekday and time with the March spring gap preserved. January and February form the reference. Sample 49,152 zone-time cells uniformly without replacement in March–April, with seed 42. Rank component scores on May 1–16, aggregate and calibrate on May 17–31, then report on June. Each score requires completed observations from the target quarter and contemporaneous neighbours. Historical playback assumes reporting after the quarter closes.

## Inputs

For each of 672 weekly slots, use reference counts at the same weekday and quarter ±30 minutes. Wrap around the end of the week. Standardize by the mean and sample standard deviation, or median and 1.4826 times median absolute deviation. Floor each scale at the larger of one and the square root of its location estimate. Compute a spatial contrast by subtracting the average standardized value at the five nearest zone interior points in UTM 18N. The graph ignores street access, water barriers and direction.

The five tabular features are the standardized and robust values, spatial contrast, standardized first difference and mean of the previous three standardized values. Each sequence has eight contiguous quarters of standardized counts and spatial contrast. Apply inverse hyperbolic sine to the tabular and neural inputs. CUSUM operates separately on the standardized signal.

## Nine detection scores

| Method | Training and direction |
|---|---|
| Z | Absolute standardized observation |
| MAD | Absolute robust standardized observation |
| Isolation Forest | 96 trees, 256 training cases per tree, negative sample score |
| LOF | Novelty mode, first 4,096 random rows, Euclidean 20-neighbour local outlier factor, negative sample score |
| One-class SVM | Same 4,096 rows, RBF gamma 0.2, nu 0.03, negative decision function |
| Dense autoencoder | Flatten 8 × 2, 12-unit hidden layers, four-dimensional compression, 524 trainable parameters |
| LSTM autoencoder | 12-unit encoder and decoder, four-dimensional compressed state repeated across decoder steps, 1,710 parameters |
| CUSUM | Two one-sided cumulative shifts, clip at ±4, allowance 0.5, floor accumulators at zero, take maximum |
| Spatial | Absolute spatial contrast |

Train the autoencoders for eight epochs with Adam at 0.003, batches of 256, gradient norm clipping at two and smooth L1 loss. Score each sequence using equal weight on squared reconstruction error in the latest quarter and across the entire sequence. The [training measurements](../../reports/anomaly-fit.json) include loss histories and timing. No incident labels were available for training or validation.

## Artifact format

Use the [manifest](manifest.json) to bind inputs, parameters, package versions, code hashes and ordering. Two SafeTensors files contain the weights. The NPZ file contains only numbers, namely the tabular sample and row indices. Recreate the three deterministic novelty estimators from that fixed sample with `Detectors.restore`. The reload check compares all nine scores exactly for 128 independent rows. Use the offline score archive for serving. Training and scoring require the `deep` extra. The dashboard does not import PyTorch to retrieve results.

## Limitations

Scores mix several correlated views of demand. The rarity transform uses short, dependent samples with conservative tie handling. The minimum absolute change reduces sensitivity in low-volume areas. Extrapolating the winter reference to June introduces seasonality and calendar shift. Reporting omissions can resemble abrupt changes. A persistent shift may deserve a new baseline. See the [evaluation protocol](../../EXPERIMENTS.md#anomaly-review-protocol) before interpreting any estimate.
