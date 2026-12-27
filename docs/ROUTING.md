# Historical street routing

Use the included routing database from the January 2024 New York snapshot of [OpenStreetMap](https://www.openstreetmap.org/copyright). The OSM-derived database, including the separately distributed observations, is offered under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Reproduce the source and clipping process with the following commands.

```sh
uv sync --locked --extra streets
geomind data osm
geomind spatial extract-streets
geomind spatial build-streets
```

An existing verified copy can be imported with `geomind data osm --local PATH`. On Windows the PBF reader runs in a short-lived subprocess to release the file-backed location index before cleanup. Rerunning extraction reuses its four output checksums unless `--force` is passed. Inspect the bounds, vintage, source digest and category counts at `GET /api/v1/routes/context`.

## Reproduce a route

```sh
geomind route directions examples/route.json --output runs/journey.json
geomind route tour examples/tour.json --output runs/dispatch.json
```

Use the same JSON for `POST /api/v1/routes/directions` and `POST /api/v1/routes/tour`. Protected servers require an operator key. Start and end positions are [longitude, latitude] in WGS84. Distances use metres and times use seconds. A request ID identifies the input and network. Elapsed time and search results within a time budget may vary by machine.

- **Directions** accepts `astar`, `bidirectional` or `dijkstra`. Choose a `scenario.metric` of `time` or `distance`. Three controls support scenarios. Set `avoid_motorways`, pass OSM way IDs to `closed` and supply a map of way IDs to time factors in `delays`. Factors range from 1 to 20. An ID acts on the whole mapped way in either direction. Under a distance objective, delays change durations and leave distances unchanged. The `steps` group consecutive edges of a way. Request up to three paths. The first minimizes the requested modeled cost. Additional paths use a 45% cumulative search penalty on reused links and are evaluated at original costs. They can overlap, can be longer and need not be the second or third shortest path.
- **Nearest** uses the same cost scenarios. For example, submit `{"start":[-73.9857,40.7484],"category":"fuel","count":3}` to `/api/v1/routes/nearest`. Search all tagged facilities of that category, skipping junction offsets over 550 m or inaccessible routes. Keep only one place per snapped junction. A facility may have no name, multiple representations, an inaccurate centroid, changed access conditions or limited hours. The data cannot establish availability.
- **Isochrone** accepts `{"start":[-73.9857,40.7484],"minutes":10,"resolution":9}` at `/api/v1/routes/isochrone`. The result is the union of H3 cells containing a junction reachable within the driving-time budget. Interpret it as a discretized visual guide. Areas over water, separated carriageways and isolated entrances require caution. Resolutions 8–10 and cutoffs from 1 to 60 minutes are supported.

## Dispatch policy

One vehicle at one depot with visits and a return trip represents a TSP. Add vehicles to create a VRP. Each available vehicle can have its own start, optional end, start time, shift duration, capacity and travel budget. A start and distinct end require travel even for an empty itinerary. Vehicles start empty. A job collects nonnegative units. To unload a pickup, give a second job the same positive number of units and set `delivery_of` to the pickup's ID. The two jobs must be visited by the same vehicle in strict order. Unpaired loads return to the depot. Windows constrain the start of service. Waiting, driving and service count toward the shift.

The API bounds work to 24 visits, 8 vehicles and a solver budget of 20–5,000 ms. A directed edge-state Dijkstra tree per origin gives a cost matrix with legal transitions. Each leg minimizes only the requested cost. Round each leg up to the next integer second and metre. A parked stop resets incoming direction. The assignment is conditional on those chosen legs. Feasibility under a secondary constraint may require a different street path, which this formulation does not search. An infeasible response means that no checked plan was found under these settings.

The solver uses parallel cheapest insertion and guided local search in OR-Tools. Seeded random keeps pairs consecutive. Nearest prioritizes feasible append positions and then the nearest unvisited pickup. Greedy prioritizes feasible insertions with the least incremental cost. An independent replay checks every visit, precedence, load, clock, duty and distance. It rejects illegal solver results. The returned plan is the lowest-cost feasible assignment among all candidates, with the policy name disclosed. Empty solver results have null metrics. Comparisons include solver or heuristic time separately from shared matrix construction.

## Limits

This snapshot is clipped to a study box and to the New York extract, which excludes cross-state alternatives. Clip out entire ways that leave the box. Snap input locations to a junction of the largest strongly connected component within 2 km and report every offset. The great-circle metric uses a spherical Earth. Road-class assumptions are capped by 85% of supported tagged maximum speeds. There is no signal delay, parking cost, live incident feed or direct estimate of demand at a facility. The algorithm supports static driving access, one-ways, selected barriers and simple via-node restrictions. Conditional, complex via-way, vehicle-specific and lane-level rules are incomplete. Do not rely on the study for field navigation, emergency response or current legal access.

## Historical corridor scenarios

The [crosswalk](../data/sample/osm-nyc/corridors.json) is a separate ODbL database. © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), using [NYC DOT](https://data.cityofnewyork.us/d/i4gi-tjb9) sensor references. Use the bundled databases together or build both, then run the following commands.

```bash
geomind spatial link-traffic
python -m scripts.corridor_study
```

For a fastest path choose **Routes → Apply historical DOT delays → Load Brooklyn example → Find routes**. The corresponding directions body is shown below. Interval 357 spans 17:15–17:30 EDT on June 18, 2024. Departure follows its completion. Omitting the interval restores class speeds.

```json
{"start":[-73.94829,40.71773],"end":[-73.99929,40.69158],"traffic_interval":357,"algorithm":"bidirectional","count":3}
```

Freeze geometry, validate corridor labels against a reviewed abbreviation list and orient each line using the signed projection on its labeled cardinal axis. Require that projection to span at least 40% of line length. In EPSG:32618 compare exact-name motorway or trunk edges of at least 10 m, using seven interior probes from 3% to 97%. Require ≤25 m separation at every probe, monotone progress within 0.5 m and along-line progress of 80–130% of the probed arc. Reject all ten ambiguous arcs. This yielded 408 directed arcs covering 88.03 km across 37 of 76 sensor links. Similarity cannot verify exact detector position, lane or access.

Multiply eligible time costs by the May 85th-percentile speed divided by the last observed speed, clipped to 1–4. Use class speeds for missing and unmatched segments. Retain scenario closures, penalties and restrictions. Freeze the cost field for the whole trip. Each path exposes its covered distance, sensor IDs and time before and after the change. Compare the best adjusted path with the original optimum priced on those same adjusted costs.

[28 cases](../reports/corridor-study.json) cover six selected corridors and a Midtown control at four departure times. Both searches agreed. Original routes intersected observed links in 20 cases and reoptimization improved the modeled cost in six. This convenience sample deliberately includes known corridors. Alternatives can look favourable because they switch to unobserved streets.

In the Brooklyn example the original optimum increases from 507.9 to 1,531.7 modeled seconds with 80.7% of its distance covered. A route of 807.8 seconds has **zero** sensor coverage. If a common multiplier applies to all unmatched time on both fixed paths, they tie at 2.129. This is one plus the adjusted cost difference divided by the additional unmatched seconds. Report that threshold only for positive margins and positive denominators. It is a sensitivity check. No time savings were measured in the field.
