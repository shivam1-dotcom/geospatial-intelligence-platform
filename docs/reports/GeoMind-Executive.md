# Where to position the fleet

GeoMind AI / Executive report / New York City / First half of 2024

A decision brief for New York mobility and infrastructure teams. What can a month of taxi replay tell us about moving idle vehicles and screening new service locations?

*Map in the PDF* · January to June yellow taxi pickups by TLC zone.

**76 more requests served per simulated hour**

The forecast beats holding position, but its advantage over a simple historical rule is uncertain. Run a shadow trial with both policies before committing drivers or capital. The study resets 1,500 simulated cars each hour.

Evidence | [panel-full.json](../../reports/panel-full.json) · [zones.geojson.gz](../../data/sample/nyc/zones.geojson.gz) · [forecast-run.json](../../reports/forecast-run.json) · [fleet-study.json](../../reports/fleet-study.json)

## Keep the simple rule in the trial

Across 360 matched scenarios the forecast served the most requests. History by zone, time and weekend status came close.

### Mean outcomes per one-hour scenario

| Relocation rule | Served | Empty km | Move cost |
| --- | ---: | ---: | ---: |
| Hold current positions | 4,598.5 | 0.0 | &#36;0.00 |
| Distribute uniformly | 4,240.2 | 1,318.7 | &#36;1,569.20 |
| Use time and day type | 4,667.9 | 397.2 | &#36;472.67 |
| Follow point forecast | 4,675.0 | 381.4 | &#36;453.88 |
| Adjust for uncertainty | 4,657.5 | 287.6 | &#36;342.25 |

The forecast gained 7.0 services per hour over history. A paired 95% interval runs from -4.3 to +18.3. These dates are compatible with either policy winning. The uniform rule spent the most and served the fewest.

### What an additional trip would need to contribute

Compared with holding position, the forecast spent about &#36;5.94 per additional service. That estimate assumes &#36;0.65 per empty kilometre plus &#36;0.18 per minute. Against the forecast, the uncertainty adjustment saved &#36;111.63 while serving 17.5 fewer trips.

> **Decision threshold**
>
> The two forecast policies break even near &#36;6.37 of contribution per served trip before repositioning. The 95% sensitivity interval spans &#36;5.28 to &#36;7.99. A higher contribution favors the forecast. Use locally measured margins and service targets.

Each policy saw the same requests within a scenario. The replay models trip durations and destinations. It does not observe idle cars, refused requests, wages or passenger waiting costs. The estimates cannot establish operating profit.

Evidence | [fleet-study.json](../../reports/fleet-study.json) · [fleet-economics.json](../../reports/fleet-economics.json) · [fleet-paired.csv](../../reports/fleet-paired.csv)

## When the road slows down

At 18:00 on June 1, raising volume by 20% produces 10,818 simulated requests. Stretching trips and travel by 40% at that volume removes 1,301 completions in the hour.

### Share served under the uncertainty-adjusted policy

- Reference  70.5%
- Pickup surge  65.8%
- Surge + slower trips  53.7%
- Times Square event  71.7%
- Smaller fleet  63.1%
- Relocation cap  70.6%

The reference uses 1,500 cars. The smaller fleet has 1,200. The event doubles pickups in one zone. The cap limits relocation spending to &#36;75. The same seed can generate different trip mixes when counts change.

### A test for dispatch supervisors

Before increasing supply, compare actual journey times and vehicle availability by shift. Check whether a lower-cost move plan retains service when trips take longer. Review airports and underserved zones separately.

> **Reading the exercise**
>
> These are stress assumptions for a single hour. The rain setting illustrates congestion. It cannot tell a dispatcher what a storm will cause. The repeated fleet comparison on the previous page carries more weight.

Evidence | [decision-cases.json](../../reports/decision-cases.json) · [decisions.json](../../examples/decisions.json) · [CASES.md](../../docs/CASES.md)

## Where field checks could pay off

Two proposed charging locations put an estimated 865,946 more residents within a ten-minute drive in the network model. Check existing equipment and power capacity first.

### Estimated residential reach within ten minutes

| Network | + Sites | Baseline* | Expanded | Slower* |
| --- | ---: | ---: | ---: | ---: |
| Delivery hub | 1 | 99.74% | 99.87% | 99.48% |
| Hospital | 3 | 94.91% | 97.25% | 91.83% |
| Charging | 2 | 76.32% | 86.37% | 67.96% |

* The baseline uses historical mapped facilities. The last column increases every modeled travel time by 25% after expansion. Delivery starts at the hub. Residents drive to the other facilities. Each resident counts once per network.

### Two charging anchors to inspect

Inspect East 76th Street & Flatlands Avenue in Brooklyn and Gleason Avenue & Taylor Avenue in Bronx. Verify working plugs, grid connections, queue times and local EV adoption. The optimizer searches named junctions. An attractive junction can lack a buildable parcel.

> **Limits of access estimates**
>
> Drive times use road classes. The screen omits queues, fares, capacity and walking access. The hospital example measures geographic proximity only. Never use it for emergency response or clinical decisions.

Population uses US Census Bureau estimates. Network and places are from © OpenStreetMap contributors under ODbL 1.0. Taxi geography and trips come from NYC TLC.

Evidence | [decision-cases.json](../../reports/decision-cases.json) · [SITES.md](../../docs/SITES.md) · [DATA_SOURCES.md](../../DATA_SOURCES.md)

## Authorize a measured shadow trial

Run recommendations beside normal dispatch without moving cars. Authorize an intervention only after an independent review of service, cost, geographic fairness and data availability.

### 01    Establish a real operating baseline

The fleet lead should collect timestamped available supply, dispatch attempts, accepted trips, cancellations, measured empty travel and completed journeys. Use approved retention and access controls. Confirm that each input arrives before its decision deadline.

### 02    Freeze the comparison before starting

The analytics lead should lock the historical, forecast and uncertainty-adjusted rules. Include normal dispatch as the control. Specify peak, weekend and airport strata, minimum detectable improvement, required trial length and acceptable cost per extra service.

### 03    Report service losses as well as gains

Next-hour bands targeted 90% coverage. The June replay reached 89.95% overall and 79.35% at airports. Check bias and intervals by operating area. Publish missed demand, empty distance, waiting times and changes in driver earnings alongside aggregate averages.

> **Decision gate**
>
> Pause if the feed is stale, a constraint fails or service falls below a locally agreed floor. Shadow forecasts can validate predictions. A causal service claim requires a controlled field comparison that accounts for vehicles crossing zones.

The local release supports analysis and replay. Cloud provisioning, live dispatch integration, operating approvals and an independent field trial remain outside the measured results.

Evidence | [forecast-run.json](../../reports/forecast-run.json) · [OPERATIONS.md](../../docs/OPERATIONS.md) · [KNOWN_LIMITATIONS.md](../../KNOWN_LIMITATIONS.md)
