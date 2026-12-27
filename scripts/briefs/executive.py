"""Decision brief for operations and planning leaders."""

from .layout import Paper, read

POLICIES = {
    "stay": "Hold current positions",
    "uniform": "Distribute uniformly",
    "historical": "Use time and day type",
    "forecast": "Follow point forecast",
    "robust": "Adjust for uncertainty",
}


def brief() -> Paper:
    paper = Paper("Where to position the fleet", "Executive")
    study = read("fleet-study")
    r = study["results"]
    econ = read("fleet-economics")["comparisons"]["robust_vs_forecast"]
    point = r["forecast"]
    stay = point["vs_stay"]["mean_served_delta"]
    past = r["historical"]["vs_forecast"]
    delta = -past["mean_served_delta"]
    lo, hi = (-v for v in reversed(past["paired_day_bootstrap_95"]))
    paper.cover(
        "A decision brief for New York mobility and infrastructure teams. What can a month of taxi replay tell us about moving idle vehicles and screening new service locations?",
        f"{stay:.0f} more requests served per simulated hour",
        f"The forecast beats holding position, but its advantage over a simple historical rule is uncertain. Run a shadow trial with both policies before committing drivers or capital. The study resets {study['template']['vehicles']:,} simulated cars each hour.",
    )
    paper.start(
        "Operating decision",
        "Keep the simple rule in the trial",
        f"Across {study['pairs']} matched scenarios the forecast served the most requests. History by zone, time and weekend status came close.",
    )
    paper.sub("Mean outcomes per one-hour scenario")
    paper.table(
        ["Relocation rule", "Served", "Empty km", "Move cost"],
        [
            (label, f"{r[k]['served']:,.1f}", f"{r[k]['empty_km']:,.1f}", f"${r[k]['cost']:,.2f}")
            for k, label in POLICIES.items()
        ],
        [211, 91, 102, 110],
        highlights=(3,),
    )
    paper.para(
        f"The forecast gained {delta:.1f} services per hour over history. A paired 95% interval runs from {lo:+.1f} to {hi:+.1f}. These dates are compatible with either policy winning. The uniform rule spent the most and served the fewest."
    )
    t = study["template"]
    paper.sub("What an additional trip would need to contribute")
    c = econ["crossover_usd"]
    paper.para(
        f"Compared with holding position, the forecast spent about ${point['cost'] / stay:.2f} per additional service. That estimate assumes ${t['km_cost']:.2f} per empty kilometre plus ${t['minute_cost']:.2f} per minute. Against the forecast, the uncertainty adjustment saved ${-econ['cost']['estimate']:.2f} while serving {-econ['served']['estimate']:.1f} fewer trips."
    )
    paper.note(
        "Decision threshold",
        f"The two forecast policies break even near ${c['estimate']:.2f} of contribution per served trip before repositioning. The 95% sensitivity interval spans ${c['low']:.2f} to ${c['high']:.2f}. A higher contribution favors the forecast. Use locally measured margins and service targets.",
    )
    paper.para(
        "Each policy saw the same requests within a scenario. The replay models trip durations and destinations. It does not observe idle cars, refused requests, wages or passenger waiting costs. The estimates cannot establish operating profit."
    )
    paper.close(["fleet-study", "fleet-economics", "reports/fleet-paired.csv"])
    cases = read("decision-cases")
    fleet = cases["fleet"]
    demand = fleet["demand"]["policies"]["robust"]["served"]
    rain = fleet["rain"]["policies"]["robust"]["served"]
    t = fleet["rain"]["parameters"]
    paper.start(
        "Readiness exercise",
        "When the road slows down",
        f"At 18:00 on June 1, raising volume by {t['volume_multiplier'] - 1:.0%} produces {fleet['rain']['simulated_requests']:,} simulated requests. Stretching trips and travel by {t['slowdown'] - 1:.0%} at that volume removes {demand - rain:,} completions in the hour.",
    )
    paper.sub("Share served under the uncertainty-adjusted policy")
    labels = {
        "reference": "Reference",
        "demand": "Pickup surge",
        "rain": "Surge + slower trips",
        "event": "Times Square event",
        "fewer_cars": "Smaller fleet",
        "budget": "Relocation cap",
    }
    paper.bars(
        [
            (label, 100 * fleet[k]["policies"]["robust"]["service_rate"], k == "rain")
            for k, label in labels.items()
        ],
        suffix="%",
        decimals=1,
    )
    paper.para(
        f"The reference uses {t['vehicles']:,} cars. The smaller fleet has {fleet['fewer_cars']['parameters']['vehicles']:,}. The event doubles pickups in one zone. The cap limits relocation spending to ${fleet['budget']['parameters']['budget']:.0f}. The same seed can generate different trip mixes when counts change."
    )
    paper.sub("A test for dispatch supervisors")
    paper.para(
        "Before increasing supply, compare actual journey times and vehicle availability by shift. Check whether a lower-cost move plan retains service when trips take longer. Review airports and underserved zones separately."
    )
    paper.note(
        "Reading the exercise",
        "These are stress assumptions for a single hour. The rain setting illustrates congestion. It cannot tell a dispatcher what a storm will cause. The repeated fleet comparison on the previous page carries more weight.",
    )
    paper.close(["decision-cases", "examples/decisions.json", "docs/CASES.md"])
    f = cases["facilities"]
    charge = f["charging"]["result"]
    paper.start(
        "Capital planning",
        "Where field checks could pay off",
        f"Two proposed charging locations put an estimated {charge['city']['gained']:,.0f} more residents within a ten-minute drive in the network model. Check existing equipment and power capacity first.",
    )
    paper.sub("Estimated residential reach within ten minutes")
    rows = []
    for key, label in (("hub", "Delivery hub"), ("hospital", "Hospital"), ("charging", "Charging")):
        site = f[key]
        v = site["result"]
        rows.append(
            [
                label,
                str(site["request"]["p"]),
                f"{v['city']['baseline']['share']:.2%}",
                f"{v['city']['scenario']['share']:.2%}",
                f"{v['delayed']['scenario']['share']:.2%}",
            ]
        )
    paper.table(
        ["Network", "+ Sites", "Baseline*", "Expanded", "Slower*"],
        rows,
        [152, 76, 88, 101, 97],
        (2,),
    )
    paper.para(
        "* The baseline uses historical mapped facilities. The last column increases every modeled travel time by 25% after expansion. Delivery starts at the hub. Residents drive to the other facilities. Each resident counts once per network."
    )
    paper.sub("Two charging anchors to inspect")
    names = " and ".join(f"{v['name']} in {v['area']}" for v in charge["proposed"])
    paper.para(
        f"Inspect {names}. Verify working plugs, grid connections, queue times and local EV adoption. The optimizer searches named junctions. An attractive junction can lack a buildable parcel."
    )
    paper.note(
        "Limits of access estimates",
        "Drive times use road classes. The screen omits queues, fares, capacity and walking access. The hospital example measures geographic proximity only. Never use it for emergency response or clinical decisions.",
    )
    paper.para(
        "Population uses US Census Bureau estimates. Network and places are from © OpenStreetMap contributors under ODbL 1.0. Taxi geography and trips come from NYC TLC."
    )
    paper.close(["decision-cases", "docs/SITES.md", "DATA_SOURCES.md"])
    m = read("forecast-run")["metrics"]["60"]
    overall = m["test"][m["champion"]]["coverage"]
    airport = m["slices"][m["champion"]]["airports"]["coverage"]
    paper.start(
        "Recommendation",
        "Authorize a measured shadow trial",
        "Run recommendations beside normal dispatch without moving cars. Authorize an intervention only after an independent review of service, cost, geographic fairness and data availability.",
    )
    paper.sub("01    Establish a real operating baseline")
    paper.para(
        "The fleet lead should collect timestamped available supply, dispatch attempts, accepted trips, cancellations, measured empty travel and completed journeys. Use approved retention and access controls. Confirm that each input arrives before its decision deadline."
    )
    paper.sub("02    Freeze the comparison before starting")
    paper.para(
        "The analytics lead should lock the historical, forecast and uncertainty-adjusted rules. Include normal dispatch as the control. Specify peak, weekend and airport strata, minimum detectable improvement, required trial length and acceptable cost per extra service."
    )
    paper.sub("03    Report service losses as well as gains")
    paper.para(
        f"Next-hour bands targeted 90% coverage. The June replay reached {overall:.2%} overall and {airport:.2%} at airports. Check bias and intervals by operating area. Publish missed demand, empty distance, waiting times and changes in driver earnings alongside aggregate averages."
    )
    paper.note(
        "Decision gate",
        "Pause if the feed is stale, a constraint fails or service falls below a locally agreed floor. Shadow forecasts can validate predictions. A causal service claim requires a controlled field comparison that accounts for vehicles crossing zones.",
    )
    paper.para(
        "The local release supports analysis and replay. Cloud provisioning, live dispatch integration, operating approvals and an independent field trial remain outside the measured results."
    )
    paper.close(["forecast-run", "docs/OPERATIONS.md", "KNOWN_LIMITATIONS.md"])
    return paper
