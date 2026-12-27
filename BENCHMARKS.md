# Benchmark protocol

Measure warm API p95, selection latency, cold dashboard load, pipeline wall time and memory on documented hardware. Targets are 300 ms, 1 s and 3 s respectively for the first three. No performance claims before measurement.

### Dispatch

On the 30-day [paired study](reports/fleet-study.json), mean solver time per point policy allocation was 10.02 ms over 120 unique windows. This excludes event generation, input preparation and HTTP. Allocation is reused across three seeds. The optional budget solver takes a different path and is not timed here.
