# Pickup review archive

NYC TLC Yellow Taxi, January through June 2024. See the [source conditions](../../../../DATA_SOURCES.md), [card](../../../../models/anomalies) and [review protocol](../../../../docs/ANOMALIES.md). Use only with the matching [NYC history](../../nyc).

- `signals.npz` contains seasonal means, floored scales, medians, scaled MADs and support by local weekly slot, June slot keys, five neighbour column indices, absolute cumulative shifts and signed review flags. Flags are −1 for decline, +1 for spike and zero where the default rule does not apply.
- `ranks.npz` stores one time-by-zone integer matrix per method. Divide each by the corresponding manifest denominator to recover an upper-tail fraction. Use the listed order for dates, zones and method denominators.
- `manifest.json` binds versions and hashes and records activity summaries. There are no perturbed counts in this release.

These are historical review candidates. No incident labels or probabilities are implied.
