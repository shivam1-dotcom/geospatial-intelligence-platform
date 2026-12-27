# Site screening and service access

**Decision** · Which neighbourhoods merit field investigation, and which additions to a service network would improve modeled access? Candidate sites are public map junctions. A high score does not establish parcel availability, permits, profitability or feasibility.

## Build from the study sources

Use the full NYC demo, its zone layer and the [street build](ROUTING.md). Install the streets extra for OSM extraction. From the repository root run the following in the active environment.

```bash
geomind data census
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

The underlying © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) extract includes nodes and vertices averaged over eligible ways. OSM IDs distinguish objects even when a venue appears twice. Cafés have their own tag. Restaurants include fast food and food courts. General retail includes shops and grocery features. Warehouse buildings and industrial warehouse tags suggest land use. Logistics offices, postal locations and parcel lockers approximate delivery infrastructure. EV plugs, opening hours, catchment capacity and clinical services are unverified. Do not use the hospital screen for emergency decisions.
