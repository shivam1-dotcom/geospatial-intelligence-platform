# Nine decisions with the NYC release

These cases run against the historical files in the repository. Try an input in the [interactive API](API.md), use the [dashboard walkthrough](DEMO.md), or rerun every example below from the repository root. An installation of the base locked environment is sufficient. The script calls the same forecasting, dispatch, routing and site engines as the service. No external API key is needed.

```sh
python -m scripts.decisions --verify
python -m scripts.decisions --out runs/my-cases.json
```

Read the [editable requests](../examples/decisions.json), [reproduction script](../scripts/decisions.py) and [full outputs](../reports/decision-cases.json) together. Verification is an exact comparison to the reference run. Differences in MILP search limits, library versions or travel calculations can affect a result. If it differs, compare IDs, scenario parameters, routes, moves and solver gaps in a separate output.

## A dispatcher has one hour to plan

At **18:00 New York time on Saturday, June 1, 2024**, the last available quarter ends at 17:45. LightGBM estimates the following hour. In Times Sq/Theatre District (230) it predicts 212.16 pickups with a 140.56–283.76 empirical interval. The held-out count is 163. This one result falls inside its band despite a substantial point error. Airport coverage in the [full-month study](../MODEL_CARD.md) gives a different safety margin.

Use the **Simulator** on issue 14,660, select LightGBM and use a 60-minute horizon. Start with 1,500 assumed available vehicles distributed using lagged arrivals. The risk-adjusted target adds 35% of the gap between the point and upper bound. The planner uses two pickups of modeled capacity per vehicle, a 1.3 detour factor, 20 km/h, movement limits of 8 km and 15 minutes, $0.65/km, $0.18/minute and a $12 shortage penalty. The request stream uses seed 42. The same 9,016 recorded pickups anchor all six rows.

| Decision | Assumption that changes | Simulated requests | Served | Served share | Empty km | Movement USD |
|---|---|---:|---:|---:|---:|---:|
| Reference | No shock | 9,016 | 6,360 | 70.54% | 116.98 | 139.20 |
| 1. Pickup surge | Volume ×1.20 | 10,818 | 7,114 | 65.76% | 69.61 | 82.83 |
| 2. Heavy rain | Volume ×1.20 and times ×1.40 | 10,818 | 5,813 | 53.73% | 59.67 | 83.89 |
| 3. Large local event | Double volume in zone 230 only | 9,179 | 6,578 | 71.66% | 116.98 | 139.20 |
| 4. Fewer drivers | Only 1,200 vehicles | 9,016 | 5,687 | 63.08% | 67.02 | 79.75 |
| 5. Spending limit | $75 relocation cap | 9,016 | 6,364 | 70.59% | 62.83 | 74.77 |

**What warrants a test?** Compare the surge with the rain row. They have the same generated volume. A 40% increase in travel and service time removes 1,301 modeled completions. The rain preset is an assumed stress. It is independent of the [weather forecasting experiment](../EXPERIMENTS.md#citywide-results-on-june-2024). Review shift overlap and actual journey-time data before changing staffing.

The event case illustrates a limitation of a seeded experiment. Changing volume can change the synthetic trips, destinations and service times drawn from the same seed. Comparisons within a row reuse the same request stream for each policy. Across rows, the event's increase in served volume can exceed the change in request count. It cannot be attributed to a real event intervention.

The budget run moved 26 cars instead of 39. The mixed-integer solver reported a relative gap of about 0.0097%. The four additional simulated completions in that one run provide little evidence for the cap. It limits a planning cost while the replay measures realized simulated service. Repeat the exercise across dates, supply assumptions and seeds. The [paired monthly study](../EXPERIMENTS.md#service-and-movement-trade-off) shows how to compare movement and service under several margins.

## 6. A street segment closes

In **Simulator → Road closure**, compare the [sample route](../examples/route.json) from West 34th Street to the Grand Central area using the time objective. The shortest-time reference uses OSM way 44165030 on Park Avenue. Close that way and rerun. Only the modeled directed road network changes. A taxi-zone closure is a different experiment.

| Fastest modeled option | Distance | Time |
|---|---:|---:|
| Unrestricted | 1,190.28 m | 136.413 s |
| Park Avenue segment closed | 1,185.29 m | 157.447 s |

The alternate route is 4.99 m shorter and 21.034 s slower. The script checks that the closed way occurs on the reference and never appears in the selected detour. The [historical network](ROUTING.md) uses assumed road speeds and turn restrictions. It cannot establish the status of that street today.

## Where should a network expand?

Use **Simulator** to choose a facility type, set the number of additions below, select maximum coverage, and retain a ten-minute threshold and a 1.25 time multiplier. The 40 junctions are candidate anchors. The solver evaluates the proposed sites together with mapped existing services. A supported population of about 8.616 million is held fixed. About 6,611 residents fall outside the routing support. Each person-equivalent is counted once using the fastest reachable service.

| Decision | Additions | Existing reach | Expanded reach | Newly reached residents | Expanded reach at 1.25× time |
|---|---:|---:|---:|---:|---:|
| 7. Delivery hub | 1 | 99.74% | 99.87% | 11,496 | 99.48% |
| 8. Hospital | 3 | 94.91% | 97.25% | 201,943 | 91.83% |
| 9. EV charging | 2 | 76.32% | 86.37% | 865,946 | 67.96% |

- **Logistics.** East 76th Street and Flatlands Avenue in Brooklyn is the selected outbound hub anchor. Mapped comparisons include post offices and parcel lockers. Check parcel volumes, truck access and operational service times before using the very high baseline reach.
- **Hospitals.** The inbound solution includes 120th Street and 94th Avenue in Queens and two Staten Island anchors at Abingdon Avenue and Katan Avenue, and Renfrew Place and Richmond Avenue. Coverage omits clinical capability, queues and emergency response. It is unsuitable for care decisions.
- **Charging.** The selected inbound pair is East 76th Street and Flatlands Avenue in Brooklyn and Gleason Avenue and Taylor Avenue in the Bronx. The large increase warrants an inventory audit. Validate working connectors, electrical capacity, EV ownership, utilization and rights to use each site.

No proposal establishes a vacancy, buildability or project return. Review [location methodology and sensitivity](SITES.md) before screening individual parcels. Population is derived from [US Census Bureau estimates](../data/sample/census/README.md). Road and facility observations are © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). [Trip data and processing](../data/sample/nyc/README.md) are credited to NYC TLC.
