# Exploring space and time

GeoMind keeps the reporting unit of each source. The time range uses observed counts for entire taxi zones. Place layers use [OpenStreetMap elements](../data/sample/osm-nyc/README.md). The people layer uses [Census land polygons](../data/sample/census/README.md). Their dates differ. A map comparison is descriptive and cannot measure an effect on travel.

## Time range

`GET /api/v1/map/window?start=0&end=96&ids=132&ids=138` gives the first local day for JFK and LaGuardia. The 15-minute index starts at `/context` → `start_utc`. Start is included and end is excluded. The last possible end index equals `bins`. Count elapsed quarters in UTC and use the returned offset-bearing timestamps for display. March 10, 2024 has 92 observed quarters in New York.

A pickup is attributed to its start zone and time. An arrival uses the usable drop-off zone and end time. The same vehicle can cross the time boundary. An incomplete zone series returns a null count, the number of missing intervals and a null total for that variable. A valid zero remains zero. Repeated `ids` parameters select zones, with duplicate or unknown IDs rejected.

## Mapped places

`GET /api/v1/map/places?category=hospital&resolution=8` returns occupied cells with WGS84 boundaries, counts and the mean coordinates of the contributing elements. Optional `q` performs case-insensitive, literal name matching. The source lists all 21 categories and counts before filtering. Repeat `ids` to restrict to taxi polygons. Omit them for the full extract. Select a returned cell using `GET /api/v1/map/places/{cell}` with the **same filters**, plus `offset` and `limit` for paging. The default is 20 and the maximum is 100. Element references identify OSM nodes or ways. Names can be missing.

The [index](../geomind/geospatial/places.py) verifies the source digest and category counts before use. Each OSM node has an original coordinate. The extract represents each tagged way by the mean of its stored vertices, which can lie outside a concave footprint. Elements can represent the same real facility more than once. Mapped features do not establish business capacity, working hours or current operation. All place data remain subject to [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright). January 1, 2024 is the snapshot date.

The service joins element coordinates to the active snapshot's analytical polygons before grouping. It reports unassigned and multiply covered elements. The smallest covering zone ID breaks a boundary tie for additive counts. The full release has 66,481 assigned elements, 3,184 outside the taxi polygons and zero ties. A compact release with fewer polygons has different coverage. An older bundle missing analytical geometry is labeled `display`.

## H3 comparison

The [measurement script](../scripts/place_scales.py) directly indexes the same 69,665 coordinates at each resolution. [H3 hierarchy](https://h3geo.org/docs/library/containment/) uses approximate geographic containment. A roll-up from level 9 to level 8 would disagree with direct indexing on 4,966 elements. A roll-up from 8 to 7 would disagree on 4,615. The API caches each resolution separately.

| H3 | Occupied cells | Mean distance to center | P95 distance | Changed zone labels | Median grid + JSON |
|---|---:|---:|---:|---:|---:|
| 7 | 247 | 854.84 m | 1,271.92 m | 41,854 | 6.647 ms |
| 8 | 1,322 | 324.56 m | 479.76 m | 21,427 | 20.072 ms |
| 9 | 5,966 | 122.27 m | 181.72 m | 9,898 | 76.028 ms |

Distance is the WGS84 ellipsoidal distance from each source element coordinate to its [H3 cell center](https://h3geo.org/docs/api/indexing/). Changed labels compare the two zone joins including changes to or from unassigned. These are diagnostics for a hypothetical replacement of coordinates by centers. The actual service retains the source coordinates and memberships.

The [receipt](../reports/place-scales.json) records versions, source and code hashes, one-time indexing, sizes and all five sequential samples for each level. Grid timing covers counting, coordinate means, ring generation, sorting and compact JSON encoding on a warm index. It excludes the initial source verification and point join, response model checks, transport and browser drawing. Reproduce from the repository root.

```sh
python -m scripts.place_scales --repeats 5
pytest -q tests/test_explorer.py
```

## Mapped place intensity

`GET /api/v1/map/intensity?category=hospital&sigma_m=500` returns the matching feature count, source, geographic bounds, raster metadata, color stops and a base64 PNG. It accepts the same zone, category and name filters as the place grid. Choose 250, 500 or 1,000 metres as the Gaussian standard deviation. H3 resolution has no effect and is rejected here.

The [density calculation](../geomind/geospatial/intensity.py) bins element coordinates on a 100 m grid in WGS84 UTM zone 18N, EPSG 32618. Each element contributes one unit. A normalized [Gaussian filter](https://docs.scipy.org/doc/scipy/reference/generated/scipy.ndimage.gaussian_filter.html) with four standard deviations of support operates on the padded grid. Dividing by cell area yields estimated mapped elements per square kilometre. The integral across the full padded grid equals the input count. This is an approximation with 100 m binning. Data outside the extract are unknown, so interpret edges cautiously. Smoothing may extend over water, across selected zone borders or outside the visible frame. Filters apply before smoothing.

The 512 by 512 Web Mercator preview uses bilinear interpolation of this density. The color gradient uses the square root of density divided by the square root of the displayed maximum, with explicit rate labels. Compare values using the legend in each view. The PNG embeds source and licensing notes. The raster represents the intensity of mapped elements, which may differ from service availability or rates per resident.

## In the console

- **Zones** uses the current replay interval. Use Shift + click, a circle, a rectangle or a polygon to select zones. The live selection carries into Range and Places. The related layers menu opens flow arcs, road planning, forecast intervals, imagery and site access.
- **[Range](screens/range.png)** compares pickups and arrivals over custom New York dates and times. The rate divides each value by the zone's projected area in km² and the elapsed hours. For March 10, 2024, midnight to the next midnight yields 104,152 pickups and 104,758 logged arrivals in 23 hours. Export records the offset-bearing boundaries and zone-level counts. The shading represents whole zones.
- **Places** shows the [H3 grid](screens/hexagons.png), [count clusters](screens/clusters.png) or a [heatmap](screens/place-heat.png). Cluster labels group nearby cell means for the displayed zoom, coalescing overlapping bubbles. Click a group to zoom, or choose a cell in the ranked list. [Inspect a cell](screens/cell.png) to page through its elements and highlight an OSM reference. A feature may have been edited since the archived observation. JSON records the full filtered grid and the selected page. Heatmap exports provide the numerical scale and a separate credited PNG.
- **[People](screens/people.png)** uses whole ACS tracts within the chosen borough. The taxi outline is a locator only. Switch between population density, median household income, median rent and public transit share. The 2,324 displayed land tracts exclude three water-only geometries. Sampling margins in the export refer to the source variables.

For place counts and range rates, upper colors start at empirical quantile thresholds. Read the legend for each selection. The area, time and category filters change the reference population.

## Workspace settings and privacy

[Settings](screens/settings.png) changes the forecast window, playback speed, map style, roads, place names and zone opacity immediately. Choose **Save defaults** to persist them in this browser. **Reset defaults** restores the original appearance and timing and removes the stored preference. Specialized layers have their own controls.

The bookmark icon saves the position and zoom on this device. Remove one from the bookmark menu or clear the list in Settings with confirmation. Signing out clears the session credential and reloads the study while preserving settings and bookmarks. On a shared device, clear positions separately. A local open demo has no credential to sign out. When storage is blocked, map controls still work and the app reports that it could not save settings.
