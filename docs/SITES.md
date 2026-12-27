# Site screening and service access

**Decision** · Which neighbourhoods merit field investigation, and which additions to a service network would improve modeled access? Candidate sites are public map junctions. A high score does not establish parcel availability, permits, profitability or feasibility.

## Build from the study sources

Use the full NYC demo, its zone layer and the [street build](ROUTING.md). Install the streets extra for OSM extraction. From the repository root run the following in the active environment.

```bash
geomind data census
geomind data land-use
geomind spatial build-zones
geomind spatial population
geomind spatial place-types
geomind spatial build-sites
python -m scripts.check_access
```

[Acquisition and licenses](../DATA_SOURCES.md) · [population audit](../reports/population.json) · [build benchmark](../reports/site-build.json) · [path verification](../reports/access-check.json).

## Candidate and population support

1. Intersect populated Census land with a 400 m grid. One point on each tract-grid fragment represents its share of that tract's estimated residents. Weight by projected area and reconcile within each tract. A sensitivity to grid size remains. These numerical support points cannot establish the location of any particular person.
2. Fit eight population-weighted K-means centres per borough. In increasing easting and northing order, locate the nearest eligible named intersection in the borough at least 750 m from all earlier candidates. Require at least three physical neighbours, two named streets, a unique tract and a unique zone. This balances geographic search effort and favours settled locations. It does not search all properties or focus on industrial land.
3. Measure surrounding land density by exact polygon overlap with an 800 m disk approximated with 192 sides. Count same-category features, complementary uses, commercial features and qualifying named junctions in that radius. Transit distance is the projected distance to the nearest mapped bus stop, rail feature, ferry or public-transport feature. Entrances and platforms can repeat. Stops can be inactive. January–June 2024 completed Yellow Taxi pickups per day per km² use the **containing TLC zone**. There are no assigned pickup points or verified pedestrian counts.
4. Snap integration points and existing services to core driving junctions within 500 m. The [archive](../data/sample/osm-nyc/sites) excludes about 6,611 estimated residents from routing. The remaining 8,615,856 form a common evaluation set for every candidate. Omitting access to and from a snapped junction can understate travel. The 95th-percentile snap was 134 m across all integration points.
5. For customer-facing services, run directed multi-source Dijkstra on the transpose of the turn-aware edge-state graph. All incoming road states at each facility are sinks. Read the resulting costs at virtual departure states. Warehouses and delivery hubs use forward distances from service to resident. The same algorithm measures minimum cost to the relevant existing service set. Nearby inventory includes observed features even if a point fails the network snap. Missing or duplicate map tags, private access, class speeds, rivers and the study boundary can change results.

## Scope of business labels

For warehouses, require at least one mapped industrial or manufacturing lot with positive reported storage or loft area within 800 m. Use that total floor area in place of the pickup criterion. The [PLUTO release](../reports/land-use.json) removes 12 of the shared 40 junctions from the warehouse search. Lot locations are approximate. Zero and absent observations can hide eligible space, and a positive value can reflect a fully occupied or unsuitable building. Check zoning, freight access and lease terms independently. The tract housing rent and margin of error provide residential context only. They never substitute for a commercial lease estimate.

The underlying © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) extract includes nodes and vertices averaged over eligible ways. OSM IDs distinguish objects even when a venue appears twice. Cafés have their own tag. Restaurants include fast food and food courts. General retail includes shops and grocery features. Warehouse buildings and industrial warehouse tags suggest land use. Logistics offices, postal locations and parcel lockers approximate delivery infrastructure. EV plugs, opening hours, catchment capacity and clinical services are unverified. Do not use the hospital screen for emergency decisions.

## Weight and allocation scenarios

The [screening example](../examples/restaurant.json) and [network example](../examples/hospital.json) run against the offline archive.

```bash
geomind sites screen examples/restaurant.json --output runs/shortlist.json
geomind sites allocate examples/hospital.json --output runs/network.json
python -m scripts.site_study
```

The same JSON goes to `POST /api/v1/sites/screen` or `/sites/allocate` under the same API prefix. The [contracts](../geomind/sites/contracts.py) define all controls. Fetch `/api/v1/sites/context` for ordered criteria, profiles and junction IDs. A borough or shortlist filter limits **candidates**. Access continues to use the full supported population. Costs in `monthly_costs` must cover every eligible junction. They are explicit user scenarios. A monthly budget limits the total cost of all selected facilities. The default screen has no commercial rent data.

- Default pairwise comparisons are ratios of the profile weights. They imply a consistent ordering by construction. Supply reciprocal pairwise values from 1/9 to 9 for a custom analytic hierarchy process. Take the principal eigenvector and normalize to sum one. Reject a consistency ratio over 0.10, using [Saaty's random indices](https://rosap.ntl.bts.gov/view/dot/23402/dot_23402_DS1.pdf#page=81). Direct weight overrides also support zero priorities.
- The weighted sum maps each benefit and cost to a favourable 0–1 scale, using 0.5 for constants. TOPSIS normalizes each column to unit vector length, applies the criterion weights and returns distance from the least favourable point divided by the sum of distances to both ideals. Higher scores are better within the same scenario. Changing the comparison set can change ranks. A criterion's exclusion delta compares the site score with the score after omitting that criterion and renormalizing. These effects need not sum to the score.
- Independently perturb each weight by a uniform factor from 0.7 to 1.3, renormalize and repeat 512 times with seed 42. Return top-five and first-place frequencies and 5th–95th percentile ranks. These describe sensitivity to specified preferences. They have no interpretation as a probability of commercial success.
- The network decision checks every allowed set of one to three sites among at most 40 candidates. Maximal coverage first maximizes population within the travel threshold. The p-median objective first minimizes population-weighted mean drive time. Break ties by the other objective, then total cost and ascending node IDs. Require the specified locations and budget. Sum population once per unit according to its nearest service. With existing services included, improved coverage is the change from the existing network. The standalone scenario ignores existing services. Verify the chosen objective independently and compare it with taking the same number of individually highest-ranked sites, indicating whether that alternative fits the budget.

## In the console

![Restaurant screening in New York](screens/locations.png)

Open **Locations** and choose a service and borough. Select a ranked junction or map marker. Follow the leader to keep the best-scoring site selected while varying the cutoff, priorities or scoring method. The citywide map colours each tract by the **share of supported residents** who meet the travel threshold. Toggle the map layer to view the incremental share relative to mapped facilities, existing drive times, local businesses, or the ACS demographic context. Click a tract for its 90% margins and modeled access. Zoom to inspect map features and keep the age of each input in mind.

![Inspecting nearby venues and comparing criteria](screens/compare.png)

**Compare** places the current selection against a second junction. Radar spokes show within-set favourability, including reversal of cost directions. The table retains original units. **Network** chooses up to three additions and contrasts these with individual ranks. Lock a site to see what is lost by requiring it. Enter your own base rent and overrides in *Weights and costs* to enable the budget constraint. **Export** saves inputs, rankings, weights, sensitivity, network choices when active, the tract ID order and mapped observations. Re-run the request against the matching archive before relying on a saved comparison.

## Comparing facilities with the mapped network

From the checkout run `geomind sites expand examples/extra-hospitals.json --output runs/expansion.json`. The equivalent HTTP request is `POST /api/v1/simulation/facilities` with that [JSON body](../examples/extra-hospitals.json). The result includes study versions, per-site gains, overlapping catchments, all five boroughs, travel direction and baseline and scenario access. An infeasible request returns `feasible=false`, a reason and no fabricated outcome. The [observed run](../reports/hospital-expansion.json) uses hypothetical additions.

Choose `hospital` or `charging` to measure travel to a site. Choose `hub` to model travel from a depot. Use `areas` to limit candidate boroughs and `fixed` to require junction IDs from `/api/v1/sites/context`. The optimization adds exactly `p` sites while retaining the existing mapped peers. Set `unit_cost` for a uniform monthly assumption in USD. Optional `monthly_costs` overrides specific sites, or must cover every eligible site if no uniform value is supplied. A `monthly_budget` requires explicit costs. Without cost assumptions the cost field is null. The solver never substitutes residential rent for a commercial price.

The denominator stays at approximately 8.616 million supported residents. The candidate filter changes where additions can be made, leaving the region of evaluation unchanged. A newly reached resident can appear in exactly one site's unique gain or in the overlap total. Each calculation uses the fastest journey within the expanded network. The delay stress multiplies both networks' travel times by `delay_factor` while keeping the chosen sites and cutoff fixed. An increase in incremental reach under delay can coexist with a decline in absolute coverage.

The 10-minute, three-site hospital illustration raises modeled reach from 94.91% to 97.25% of supported residents. Multiplying road times by 1.25 lowers the respective shares to 89.23% and 91.83%. Coverage uses a historical road network and a generalized resident distribution. It omits clinical capacity, specialties, access to vehicles, dispatch and wait times. Do not use it for emergency or treatment decisions.
