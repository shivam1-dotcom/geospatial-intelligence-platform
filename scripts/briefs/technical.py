"""Research synthesis. Selection and inference are fixed in the original study archives."""

from .executive import POLICIES
from .layout import Paper, read


def design(p: Paper) -> None:
    panel = read("panel-full")
    f = read("forecast-run")
    m = f["metrics"]["60"]
    ref = m["test"]["lightgbm"]
    gain = 1 - ref["mae"] / m["test"]["week"]["mae"]
    n = sum(
        x["schema"]["rows"] for x in read("tlc-receipts") if x["name"].startswith("yellow_tripdata")
    )
    p.cover(
        "Eight experiments on spatial prediction, model transfer, vehicle allocation and site selection. Evidence from New York City, with a chronological holdout in June 2024.",
        f"{gain:.1%} lower hourly error than the prior week",
        f"LightGBM reached a mean absolute error of {ref['mae']:.3f} pickups per zone. Connectivity helped a neural model. Neither result alone justifies dispatch changes. Paired simulations show the practical value depends on the comparison policy.",
    )
    p.start(
        "Study design",
        "What the archive can establish",
        f"Of {n:,} NYC TLC yellow taxi records, {panel['pickups']:,} met the pickup inclusion rules. We estimate future recorded pickups. Supply constraints and rejected requests remain unobserved.",
    )
    p.sub("A clock shared by every zone")
    p.para(
        f"The {len(panel['zone_ids'])} TLC polygons define a fixed panel of {panel['bins']:,} quarter hours. We preserve {panel['zero_cells']:,} zeros among {panel['cells']:,} cells. We use UTC for elapsed time and New York local time for calendar effects. A 15-minute delay approximates an internal stream. Public TLC files arrive much later."
    )
    p.table(
        ["Period in 2024", "Role", "Decision"],
        [
            ["Jan 1 to Apr 30", "Fit", "Train only on eligible windows"],
            ["May 1 to 16", "Select", "Lowest validation MAE"],
            ["May 17 to 31", "Calibrate", "Freeze residual bands"],
            ["Jun 1 to 30", "Evaluate", "Score all eligible issues"],
        ],
        [145, 110, 259],
        (3,),
    )
    t = m["parameters"]
    p.para(
        f"The reference samples {m['training_examples']:,} training rows per horizon at seed {m['seed']}. It fits a Poisson LightGBM model with {t['n_estimators']} rounds, {t['num_leaves']} leaves and learning rate {t['learning_rate']}. No target crosses a split. A week of history precedes the first training example."
    )
    p.sub("Inference across dates")
    p.para(
        "For the feature and graph contrasts we pair absolute errors on the same rows, average over available fits, and resample circular three-day blocks 5,000 times. Percentile limits preserve within-date dependence. Negative changes favor the first model."
    )
    p.note(
        "Scope of inference",
        "Intervals condition on trained models and one month. They omit refitting uncertainty and multiple-testing adjustments. Later use of June for exploratory studies cannot independently confirm the best challenger.",
    )
    p.close(["tlc-receipts", "panel-full", "DATA_QUALITY_REPORT.md", "EXPERIMENTS.md"])
    p.start(
        "Reference results",
        "Good averages can hide weak coverage",
        f"May selected LightGBM for all three horizons. At one hour, {ref['n']:,} held-out zone forecasts yield {ref['mae']:.3f} mean absolute error (MAE), {ref['rmse']:.2f} root mean square error and {ref['wape']:.2%} weighted absolute percentage error.",
    )
    p.sub("June MAE in pickups per forecast window")
    labels = {
        "previous": "Extrapolate last count",
        "day": "Prior day",
        "week": "Prior week",
        "average": "Zone and calendar mean",
        "poisson": "Poisson regression",
        "lightgbm": "LightGBM",
    }
    p.table(
        ["Method", "15 min", "30 min", "60 min"],
        [
            [label, *[f"{f['metrics'][h]['test'][k]['mae']:.3f}" for h in ("15", "30", "60")]]
            for k, label in labels.items()
        ],
        [229, 95, 95, 95],
        (5,),
    )
    p.para(
        "Within each of eight forecast-size groups we calibrate an absolute-error radius for 90% coverage. Small samples borrow the pooled radius. Lower bounds stop at zero. Dependence and drift make coverage an empirical quantity."
    )
    s = m["slices"]["lightgbm"]
    p.sub("One-hour prediction interval audit")
    p.table(
        ["Subset", "Rows", "Coverage", "Width", "Bias"],
        [
            [
                label,
                f"{x['n']:,}",
                f"{x['coverage']:.2%}",
                f"{x['mean_width']:.2f}",
                f"{x['bias']:+.2f}",
            ]
            for label, x in [
                ("All", ref),
                ("Airports", s["airports"]),
                ("Peak", s["peak"]),
                ("Off-peak", s["off_peak"]),
            ]
        ],
        [126, 94, 110, 92, 92],
        (1,),
    )
    p.para(
        "Bias equals prediction minus observation. Airports need local calibration. Summing zone endpoints cannot recover a valid city interval."
    )
    p.close(["forecast-run", "MODEL_CARD.md", "reports/hourly-forecast.csv"])


def spatial(p: Paper) -> None:
    raw = read("tabular-full")
    q = raw["contrasts"]
    a = q["with_minus_without_neighbor_lags"]
    v = raw["results"]
    fits = {
        (s["variant"], s["seed"]): x
        for x in v
        if (s := x["config"]["spec"])["method"] == "lightgbm"
        and s["minutes"] == 60
        and s["holdout"] is None
    }
    res = fits["standard", 42]["residual"]
    lo, hi = a["paired_block_95"]
    p.start(
        "01  /  Neighbour features",
        "A small gain from nearby pickups",
        f"Adding two neighbour features reduced next-hour MAE by {-a['delta_mae']:.4f} pickups. The 95% interval for the signed change is [{lo:+.4f}, {hi:+.4f}]. The gain reverses in one fit.",
    )
    p.sub("Paired LightGBM ablation")
    p.para(
        "Keep the training rows fixed within each seed. Hold local lags, coordinates and calendar inputs constant. Remove the five-nearest-zone lag and trend summaries together. Each fit has the same tree budget and uses the same June targets."
    )
    rows = []
    for seed in [42, 11, 97]:
        first = fits["standard", seed]["test"]["mae"]
        second = fits["without-neighbors", seed]["test"]["mae"]
        rows.append([str(seed), f"{first:.4f}", f"{second:.4f}", f"{first - second:+.4f}"])
    p.table(["Seed", "With neighbours", "Without", "Difference"], rows, [89, 161, 126, 138])
    p.para(
        f"The standard model improved on {a['better_dates']} of {a['dates']} dates after averaging errors across seeds. A single-seed decision would be fragile at this scale. The estimated benefit concerns a paired feature bundle. It cannot isolate the contribution of either summary."
    )
    p.sub("Spatial structure remains")
    p.para(
        f"Average each zone's signed residual over the test month, then compare neighbours linked by shared boundaries or vertices. For the standard seed-42 fit, global Moran's I is {res['moran_i']:.3f} with a two-sided permutation p of {res['p_two_sided']:.3f} over {res['permutations']:,} permutations."
    )
    p.note(
        "Interpretation",
        "Local reporting patterns, common shocks or omitted regional features could all produce clustered errors. The diagnostic supports checking residual maps and local calibration. It cannot distinguish these mechanisms.",
    )
    p.close(["tabular-full", "forecast-explanations", "MODEL_CARD.md"])
    nn = read("neural-full")
    h = nn["horizons"]["60"]
    graph = read("graph")
    p.start(
        "02  /  Graph forecasting",
        "Connectivity helps, XGBoost leads",
        f"The spatiotemporal graph convolutional network (STGCN) beats its self-edge control and the reference LightGBM. XGBoost has lower MAE on the same {nn['issues']:,} issue times and {nn['zones']} zones.",
    )
    p.sub("Matched errors in pickups")
    names = {
        "week": "Previous week",
        "lightgbm": "LightGBM",
        "stgcn_identity": "STGCN, self edges",
        "stgcn_graph": "STGCN, connected",
        "xgboost": "XGBoost",
        "tcn": "Temporal convolution",
        "gru": "Gated recurrent unit",
    }
    p.table(
        ["Model", "15 min", "30 min", "60 min"],
        [
            [label, *[f"{nn['horizons'][time]['mae'][key]:.3f}" for time in ("15", "30", "60")]]
            for key, label in names.items()
        ],
        [229, 95, 95, 95],
        (4,),
    )
    p.para(
        f"Construct graph relations from adjacency, distance and {graph['cross_zone_trips']:,} cross-zone training trips. Add time-dependent flows. Match graph and self-edge fits on three seeds, 1,536 issue times per seed, six epochs and validation-selected checkpoints."
    )
    p.sub("Connected STGCN minus comparison model at 60 minutes")
    p.y += 12
    contrasts = h["paired"]
    rows = []
    for key in ("stgcn_identity", "lightgbm", "xgboost"):
        contrast = contrasts[f"stgcn_graph minus {key}"]
        rows.append((names[key], contrast["delta_mae"], contrast["paired_block_95"]))
    p.intervals(rows, 0.20)
    p.para(
        "Points and lines show MAE differences and 95% intervals. Other families have one fit and different budgets. The graph shares supervision across horizons. Comparing it with a separate booster per horizon combines several design choices."
    )
    p.close(["neural-full", "graph", "reports/neural-full.csv"])
    t = q["weather_minus_standard"]
    d = contrasts["stgcn_graph_weather minus stgcn_graph"]
    w = contrasts["stgcn_graph_weather minus stgcn_identity_weather"]
    p.start(
        "03  /  Weather and timing",
        "Delayed weather raised forecast error",
        f"Adding lagged weather increased hourly MAE by {t['delta_mae']:.3f} in LightGBM and by {d['delta_mae']:.3f} in the graph model. A forecast of future conditions could behave differently.",
    )
    p.sub("What was available at the decision time?")
    p.para(
        "The experiment uses a single ECMWF IFS grid location with a 12-hour delay. Restricting features to the past avoids using the weather that subsequently occurred during a target window. A revised historical archive cannot recover every original publication vintage."
    )
    p.sub("Next-hour MAE change and 95% paired intervals")
    p.y += 14
    p.intervals(
        [
            (label, x["delta_mae"], x["paired_block_95"])
            for label, x in (
                ("LightGBM + weather", t),
                ("STGCN + weather", d),
                ("Links if weather given", w),
            )
        ],
        0.20,
    )
    p.para(
        f"The first two rows add weather to the indicated architecture. They improve on {t['better_dates']} and {d['better_dates']} of 30 dates, respectively. The final row adds connectivity when both arms have weather. That interval spans zero."
    )
    p.sub("Why a negative finding matters")
    p.para(
        "A citywide signal can duplicate season or time features. A long delay can miss the onset of precipitation. Both are plausible explanations. This design cannot separate them or estimate the causal effect of rain on taxis."
    )
    p.note(
        "Next experiment",
        "Archive forecasts with issue and receipt times, align each grid cell to a zone, and compare on a new season. Freeze event definitions before analysis. Keep the current weather-free reference until a forward comparison supports a change.",
    )
    p.close(["tabular-full", "neural-full", "weather-source"])


def location(p: Paper) -> None:
    scale = read("location-scale")
    coverage = scale["coverage"]
    test = scale["june"]
    chosen = scale["choice"]
    primary = scale["primary"]
    settings = scale["resampling"]
    p.start(
        "04  /  Spatial resolution",
        "More detail can dilute probability",
        f"Using geocoded NYPD collision reports, May selects H3 resolution {chosen}. At that scale the June log loss is lower than at resolution 7 on {primary['dates_lower']} dates. The finest model concentrates more reports in its leading cells.",
    )
    p.para(
        f"All models assign probability over the same {scale['support']:,} eligible resolution-10 cells. Pool {test['9']['training_reports']:,} January to March reports at each scale. Divide a group's mass equally among eligible target cells, mix in {scale['smoothing']:.0%} uniform mass, leave April unused and select in May."
    )
    p.sub("June location prediction conditional on a mapped report")
    p.table(
        ["H3 scale", "Groups", "Log loss", "Top 10%", "Unseen"],
        [
            [
                f"Resolution {k}",
                f"{x['groups']:,}",
                f"{x['mean_nats']:.4f}",
                f"{x['top_decile_capture']:.1%}",
                f"{x['zero_training_group_fraction']:.1%}",
            ]
            for k, x in sorted(test.items(), key=lambda row: int(row[0]))
        ],
        [122, 88, 101, 103, 100],
        (chosen - 7,),
    )
    p.para(
        f"Log loss is mean negative log probability in nats per report. The last two columns show the share of reports in the highest-scored tenth of cells and in groups with no training reports. We retained {coverage['2024-06']['included']:,} June reports and could not place {coverage['2024-06']['unplaced']:,}."
    )
    p.para(
        f"The primary change was {primary['delta_nats']:+.4f} nats [{primary['low']:+.4f}, {primary['high']:+.4f}] using {settings['samples']:,} seven-day circular block draws. Missing coordinates could have a distinct distribution. There is no road exposure denominator. These estimates do not measure crash risk per traveller."
    )
    choices = [
        min(x["june"], key=lambda k: x["june"][k]["mean_nats"]) for x in scale["sensitivity"]
    ]
    p.note(
        "Sensitivity",
        f"January alone favors resolution {choices[0]} in June. With all training months and 25% smoothing, resolution {choices[-1]} edges ahead. Those analyses are exploratory. The registered May selection stands.",
    )
    p.close(["location-scale", "scripts/location_scale.py", "docs/CIVIC.md"])


def fleet(p: Paper) -> None:
    f = read("fleet-study")
    r = f["results"]
    e = read("fleet-economics")["comparisons"]["robust_vs_forecast"]
    template = f["template"]
    v = r["forecast"]["vs_stay"]
    lo, hi = v["paired_day_bootstrap_95"]
    p.start(
        "05  /  Fleet allocation",
        "Moving fewer cars saves money",
        f"Following the point forecast gains {v['mean_served_delta']:.2f} services over holding position [{lo:.2f}, {hi:.2f}]. Adjusting for uncertainty lowers spending but serves fewer requests than the point forecast.",
    )
    p.para(
        f"On {f['days']} dates at 08, 12, 18 and 22 local time, reset {template['vehicles']:,} cars from lagged arrivals. For each of three seeds, all rules see the same generated trip stream. Min-cost flow targets stock under travel limits. The risk rule adds {template['risk']:.0%} of the gap from the point estimate to the upper bound."
    )
    p.sub(f"Mean outcomes across {f['pairs']} paired one-hour scenarios")
    p.table(
        ["Target", "Moved", "Served", "Empty km", "Cost, USD"],
        [
            [
                label,
                f"{r[k]['moved']:,.1f}",
                f"{r[k]['served']:,.1f}",
                f"{r[k]['empty_km']:,.1f}",
                f"{r[k]['cost']:,.2f}",
            ]
            for k, label in POLICIES.items()
        ],
        [192, 72, 79, 86, 85],
        (3,),
        size=9,
    )
    p.para(
        "The primary interval resamples whole dates independently 5,000 times. A secondary analysis resamples three-day blocks. The latter compares contributions per completed trip after deducting modeled repositioning."
    )
    c = e["crossover_usd"]
    a = e["served"]
    b = e["cost"]
    p.note(
        "Risk adjustment minus point forecast",
        f"The change is {a['estimate']:+.2f} services [{a['low']:+.2f}, {a['high']:+.2f}] and {b['estimate']:+.2f} dollars [{b['low']:+.2f}, {b['high']:+.2f}]. Their ratio implies a crossover of ${c['estimate']:.2f} per completion [${c['low']:.2f}, ${c['high']:.2f}].",
    )
    p.para(
        "Recorded pickups seed simulated requests. Destinations use truncated training flows. Constant speeds, approximate durations, no waiting queue and hourly resets limit transfer to real shifts. No driver or passenger outcomes were observed."
    )
    p.close(["fleet-study", "fleet-economics", "reports/fleet-paired.csv"])


def computing(p: Paper) -> None:
    a = read("acceleration")
    g = a["hardware"]
    cpu = g["cpu"].replace("(R)", "").replace("(TM)", "")
    p.start(
        "06  /  GPU acceleration",
        "The best device depends on the task",
        f"Same-host Linux comparison on {cpu} and {g['nvml']['name']} with {g['nvml']['total_bytes'] / 2**30:.0f} GiB. CPU thread cap {g['thread_cap']}. The largest workloads show gains for spatial search and losses for ridge regression.",
    )
    p.sub("Warm medians at the largest input size")
    specs = [
        ("Group, pandas / cuDF", "group", "pandas", "cudf"),
        ("Rolling, NumPy / CuPy", "trailing", "numpy", "cupy"),
        ("Nearest, NumPy / CuPy", "nearest", "numpy", "cupy"),
        ("Nearest, BallTree / CuPy", "nearest", "balltree", "cupy"),
        ("Ridge, sklearn / cuML", "ridge", "sklearn", "cuml"),
        ("XGBoost", "boost", "xgb-cpu", "xgb-cuda"),
        ("PyTorch MLP", "mlp", "torch-cpu", "torch-cuda"),
    ]
    rows = []
    for label, task, base, other in specs:
        x = max(
            (
                x
                for x in a["comparisons"]
                if (x["task"], x["base"], x["other"]) == (task, base, other)
            ),
            key=lambda x: x["size"],
        )
        rows.append(
            [
                label,
                f"{x['size']:,}",
                f"{x['reference_ms']:,.2f}",
                f"{x['other_ms']:,.2f}",
                f"{x['median_ratio']:.2f}x",
            ]
        )
    p.table(
        ["Task, CPU / GPU", "Input", "CPU ms", "GPU ms", "Ratio"],
        rows,
        [165, 87, 90, 90, 82],
        (3,),
        9.0,
    )
    p.para(
        "Input counts rows, city frames for rolling sums and junctions for nearest search against 40 anchors. Divide CPU time by GPU time. Five warm repetitions include fitting or index construction, host transfers and synchronization. Imports and data loading are outside the measurements."
    )
    (fail,) = [row for row in a["comparisons"] if not row["eligible"]]
    p.note(
        "One failed equivalence check",
        f"At {fail['size']:,} training rows, XGBoost's mean absolute prediction difference was {fail['consistency']['prediction_mad']:.3f}, above the 0.25 limit. We withhold its speed ratio. The strict benchmark records an incomplete result.",
    )
    p.para(
        "Hardware, libraries, precision and input size matter. An average-error tolerance can mask large single-row differences. Validate serving predictions, calibration and memory before moving a production task."
    )
    p.close(["acceleration", "acceleration-audit", "pipelines/gpu/PROTOCOL.md"])


def rankings(p: Paper) -> None:
    scores = read("site-study")["scores"]
    n = scores["cafe"]["topsis_10"]["stability"]["samples"]
    p.start(
        "07  /  Business location",
        "A stable leader can hide a fragile list",
        f"Across eight profiles, test {n} sets of criterion weights per ranking. The top hospital anchor persists under perturbation. Changing the ranking method changes most of its shortlist.",
    )
    p.para(
        "For each ten-minute profile, TOPSIS ranks candidates by relative distance from ideal and worst combinations. Independently multiply each weight by a uniform draw from 0.70 to 1.30, normalize and rerank. Keep candidates and measurements fixed."
    )
    rows = []
    for name, values in sorted(scores.items()):
        ref = values["topsis_10"]
        rows.append(
            [
                name.capitalize(),
                str(len(ref["ranking"])),
                f"{ref['leaders'][0]['win_fraction']:.1%}",
                f"{ref['stability']['mean_top_set_overlap']:.1%}",
                f"{values['weighted_10']['overlap_first5']} / 5",
            ]
        )
    p.table(
        ["Profile", "Sites", "Wins", "Retained", "Other rule"], rows, [132, 74, 92, 109, 107], (2,)
    )
    p.para(
        "Wins counts how often the original leader stays first. Retained is the mean share of the initial top five still present. The last column counts shared sites when a normalized weighted sum replaces TOPSIS with the original weights."
    )
    best = scores["charging"]["topsis_10"]["leaders"][0]
    p.note(
        "A screening decision",
        f"For charging, {best['name']} stays in the leading five in {best['top5_fraction']:.1%} of draws. That stability concerns analyst preferences. It provides no estimate of revenue or likelihood of site approval.",
    )
    p.para(
        "© OpenStreetMap contributors, ODbL 1.0. Junctions proxy sites. Mapped facilities can be incomplete. Industrial land filters narrow warehouse eligibility."
    )
    p.close(["site-study", "site-build", "docs/SITES.md"])


def transfer(p: Paper) -> None:
    raw = read("tabular-full")
    pairs = {
        (s["holdout"], s["variant"]): x["test"]
        for x in raw["results"]
        if (s := x["config"]["spec"])["holdout"]
    }
    p.start(
        "08  /  Geographic transfer",
        "Local history matters in new areas",
        "Exclude an entire borough from fitting, model selection and interval calibration. When recent pickup history is available at issue time, errors fall in both held-out areas. Coverage still falls short.",
    )
    p.para(
        "Both refits remove zone identifiers and neighbour inputs. The cold-start model uses calendar, coordinates, area and airport distance. The warm model also sees previously reported local pickups in the target borough. We compare one seed at the one-hour horizon."
    )
    p.sub("June MAE in held-out boroughs")
    p.bars(
        [
            (name + " / " + label, pairs[name, method]["mae"], method == "transfer")
            for name in ("Queens", "Brooklyn")
            for method, label in (("cold-start", "cold"), ("transfer", "warm"))
        ],
        decimals=3,
    )
    rows = []
    for name in ("Queens", "Brooklyn"):
        x = raw["contrasts"]["warm_minus_cold_" + name]
        lo, hi = x["paired_block_95"]
        v = pairs[name, "transfer"]
        rows.append(
            [
                name,
                f"{v['n']:,}",
                f"{x['delta_mae']:+.3f}",
                f"[{lo:+.3f}, {hi:+.3f}]",
                f"{v['coverage']:.2%}",
            ]
        )
    p.table(
        ["Borough", "Rows", "Change", "95% interval", "Warm cover"], rows, [100, 85, 82, 139, 108]
    )
    p.para(
        "The change is warm minus cold. A calendar-only service with static geography faces a harder problem than one with local telemetry. Each held-out borough benefits on every June date. Their absolute MAEs reflect very different volumes."
    )
    p.note(
        "Limits of transfer",
        "A warm-start model still needs a local observation stream. Values below the 90% interval target suggest reserving local dates for recalibration. Testing two boroughs of one city cannot establish transfer to another city.",
    )
    p.close(["tabular-full", "EXPERIMENTS.md", "MODEL_CARD.md"])


def conclusion(p: Paper) -> None:
    images = read("imagery")
    offline = read("copilot-frozen-offline")["summary"]["metrics"]["all_required"]
    local = read("copilot-frozen-local")["summary"]["metrics"]["all_required"]
    p.start(
        "Synthesis and replication",
        "What should change next",
        "Retain the May-selected reference for replay. Prioritize prospective testing of better challengers, capture what was actually available at issue time and measure field outcomes before acting.",
    )
    p.sub("Forecasting and decision quality are separate")
    p.para(
        "The graph ablation and neighbour feature comparison support using spatial context. The delayed weather design did worse. XGBoost merits a new forward test under the same information and compute budget. The historical fleet rule remains a useful control because its service difference from the reference is inconclusive."
    )
    p.sub("Other evidence has its own validation limits")
    p.para(
        f"Against model-derived land-cover labels, the selected SegFormer reached {images['test'][images['selected']]['mean_iou']:.4f} mean intersection over union on a spatial split. This measures agreement with a map product. Changed pixels need independent inspection before making a land-use claim."
    )
    p.para(
        f"On a frozen set of English questions, all required checks passed on {offline['yes']} of {offline['n']} offline answers and {local['yes']} of {local['n']} with the local language model. Review source records, tool choices and geographic constraints. Later development on these items does not yield a new holdout."
    )
    p.note(
        "How to audit",
        "Start with the versioned run and input receipts. Follow EXPERIMENTS.md for splits, seeds and commands. Use BENCHMARKS.md for hardware and timing, DATA_SOURCES.md for attribution, and the technical JSON links on each page for unrounded estimates.",
    )
    panel = read("panel-full")
    p.para(
        f"Panel {panel['dataset']}   /   Forecast run {read('forecast-run')['id']}   /   NYC TLC. Study archives contain fitted comparisons, negative results and exclusions. Deployment in a public cloud and causal effects in the field remain untested."
    )
    p.close(["imagery", "copilot-frozen-offline", "copilot-frozen-local", "BENCHMARKS.md"])


def brief() -> Paper:
    paper = Paper("Forecasting urban mobility", "Technical")
    for render in (design, spatial, location, fleet, computing, rankings, transfer, conclusion):
        render(paper)
    return paper
