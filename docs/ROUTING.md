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

This snapshot is clipped to a study box and to the New York extract, which excludes cross-state alternatives. Clip out entire ways that leave the box. Snap input locations to a junction of the largest strongly connected component within 2 km and report every offset. The greatest-circle metric uses a spherical Earth. Road-class assumptions are capped by 85% of supported tagged maximum speeds. There is no signal delay, parking cost, live incident feed or direct estimate of demand at a facility. The algorithm supports static driving access, one-ways, selected barriers and simple via-node restrictions. Conditional, complex via-way, vehicle-specific and lane-level rules are incomplete. Do not rely on the study for field navigation, emergency response or current legal access.
