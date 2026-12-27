# July review archive

Recorded NYC TLC Yellow Taxi pickups for July 2024 and [four historical comparison rules](../../../../docs/ANOMALIES.md). See the [receipt and cleaning audit](../../../../reports/anomaly-conditional.json) and [source conditions](../../../../DATA_SOURCES.md).

`july.npz` stores 2,976 rows in time order starting at local midnight July 1. Columns follow the zone identifiers in the manifest. Counts are recorded aggregates, with winter, rolling and conditional references. Conditional values use observations elsewhere in the same quarter. Each method includes the empirical tail (single precision for display) and signed review flag (computed before rounding). Use the stored flags for decisions. The ensemble and spatial comparison both use the winter reference for direction. Perturbed cases appear only as aggregated evaluation statistics in the study reports.
