# A six-minute mobility walkthrough

[Watch the 68-second cut](demo/GeoMind-Walkthrough.mp4?raw=true) or read the [captions](demo/tour.json). The recording uses the default installation at revision `bf5af30`. The downloaded [JSON](demo/GeoMind-Scenario.json) reproduces the [HTML brief](demo/GeoMind-Scenario.html) byte for byte on the recording machine. Both carry report ID `942e1a01141f78e8`.

Open [the offline review](demo/index.html) from a local checkout for the recording, transcript, policy comparison, exported evidence and papers. It needs no running server. The **Open local app** link assumes you have started the dashboard on port 8000.

For the longer session, start `uv run --no-sync geomind demo` after setup and open http://127.0.0.1:8000. Use the bundled full study. Expand the navigation with the two arrows to see page names.

## Build the offline review

From the repository root, after installing the Python environment, run the following command.

```sh
uv run --no-sync python -m scripts.demo_package
```

Extract `runs/GeoMind-Demo.zip` and open `GeoMind-Start.html` in a browser. The six files include the captioned video, the interactive five-policy comparison, both papers, the printable report and the original JSON export. Keep the files together. The optional `--port 8317` changes the link to a running dashboard. No dashboard is needed to use the archive itself.

The [builder](../scripts/demo_package.py) runs the saved request against the packaged study. It compares all JSON fields, checks the HTML byte for byte, matches the recording IDs and verifies the five policies. It renders the comparison using the recorded values, checks the tracked review page and reads back every ZIP entry before publishing. With identical inputs and port the ZIP has a stable SHA-256. The hosted verification saves the ZIP with its test evidence.

After an intentional [template](../scripts/demo_template.html) change, use `--update-index` to regenerate the tracked review. For a different study or scenario, review the narration and re-record the demonstration.

## Run the guided demonstration

The [browser script](../frontend/scripts/tour.mjs) drives the actual local app. It searches Times Square, compares a held-out prediction with the recorded count, plans 1,500 cars, removes 20% of the fleet, evaluates the five policies and downloads the HTML and JSON. The [caption layer](../frontend/scripts/stage.html) frames the dashboard without substituting responses. Counts and intervals come from the running release.

Run this rehearsal from the repository root. Start the demo in the first terminal. Run the remaining commands in a second terminal once it is ready. The isolated browser expects a local, unauthenticated loopback demo. The destination must be new to avoid overwriting another run.

```sh
uv run --no-sync geomind demo --port 8317
```

```sh
cd frontend
npx --no-install playwright install chromium
node scripts/tour.mjs --check --out runs/rehearsal
cd ..
uv run --no-sync geomind report --request runs/rehearsal/GeoMind-Scenario.json --output runs/rebuilt.html
```

`--out` is relative to the repository root. The rehearsal checks total vehicle conservation, the request count, all five served counts, the issue and scenario IDs and a shared report identifier. Add `--stills` to save the key moments. Use `GEOMIND_BROWSER=chrome` for installed Chrome or `GEOMIND_URL=http://127.0.0.1:8000` for the default port.

### Record an MP4

For a captioned 1600 × 900 recording, install FFmpeg with an H.264 encoder on the path or set `GEOMIND_FFMPEG` to its executable. From the repository root run the full tour without `--check`.

```sh
node frontend/scripts/tour.mjs --out runs/recording
```

The [recorder](../frontend/scripts/recording.mjs) captures the rendered Chromium tab only. The output is silent. A table of captions, browser version, duration, issue, scenario ID and report ID accompanies the video in `tour.json`. Compare the values with the [decision cases](CASES.md). Keep the difference between a simulated stress test and a real operating outcome clear.

## Minute 1 • Set the decision

Return to Overview. The default issue is June 1 at 18:00 New York time. The next hour contains 9,016 recorded pickups across 263 zones. Move the time handle one step, then back. Pause before making a decision. These public monthly files support a retrospective exercise.

## Minute 2 • Find a local error

Search “Times Sq” and select Times Sq/Theatre District (#230). Open Forecast, choose 60m and select LightGBM. For the default issue, 163 pickups occurred against a 212.16 prediction. Compare the previous-week model and the uncertainty layer, then select LightGBM again. An interval applies to one zone window. Adding zone endpoints will not give a citywide 90% interval.

## Minute 3 • Challenge the model

Open Models. Compare the validation and June test columns. Explain what a one-pickup error means for a quiet zone versus an airport. The model card reports materially lower coverage at airports. Change to a training date to see why a held-out result is unavailable. Jump to the test period and reset the map.

## Minute 4 • Make a feasible plan

Open Fleet, reset the scenario and plan 1,500 vehicles. Explain that starting supply is apportioned from lagged arrivals. Select a flow and inspect its count, distance and time. Amber links represent empty moves between anchors. For a failure demonstration, request 10 minimum cars per zone. The fleet cannot satisfy that bound. Reset the scenario.

## Minute 5 • Stress-test the decision

Open Simulator, clear the geographic selection via Overview if necessary, then choose Fleet −20% and Compare policies. The reference uses 1,500 vehicles, the scenario uses 1,200. Empty movement consumes time. Compare the same realized volume under all feasible strategies. Change the demand multiplier to 1.2, recompute and inspect modeled service and repositioning cost. The individual run can disagree with the month-average ranking.

## Minute 6 • Leave an audit trail

Open Reports and download JSON, HTML and the selected zone CSV. Recreate the brief with `uv run geomind report --request PATH_TO_JSON --output runs/replica.html`. Confirm the identifier matches. Compare the individual outcome to the [paired study](../EXPERIMENTS.md). The operational question is whether the simulated gain warrants a guarded field trial. No realized savings, available drivers or unmet historical requests were measured.

## Review unusual intervals

1. Open **Overview** on the default June issue. Scroll to **Recent pickup reviews**. The reporting delay matches the forecast setup. Choose a candidate to inspect the same time on the map.
2. Open **Anomalies** from another page for the full June queue. The first ranked record is Times Sq/Theatre District, June 14 at 19:00 ET. Compare the 156 observed pickups with the 52.45 winter expectation. Toggle **Period totals** and **At reading**. The first counts reviews and the second shows their direction in that quarter.
3. Open **Evidence and uncertainty**, compare rules on a fixed reading, then use the chart arrows and Enter to select another interval. Change to **Link travel time** and choose **Data gaps**. No severity is assigned to missing readings.
4. Export the evidence JSON and compare with the [API examples and study](ANOMALIES.md). The export includes the displayed page, totals over all matching pages, same-time peers and the selected reading's history.

## Optional decision exercises

Choose any of the [nine cases](CASES.md). For a short contrast, use the same issue and seed in Demand +20% and Rain scenario. Volume stays constant between the two simulations. Highlight the travel multiplier and the change in service. Close the Park Avenue segment in the [route example](../examples/route.json) to show how a shorter path can take longer.

For a facilities demonstration, choose **Hospital**, three additions, ten minutes and a delay factor of 1.25. Compare current and expanded reach, then read the sensitivity view. Identify the assumptions that would need field verification before choosing a location.

For a developer audience, open **Settings → API documentation**. Search for `forecast/demand` and send the example with index 14660 and horizon 60. Change the horizon to 30, run it again and inspect the changed end time. The [Python example](API.md) extracts the Times Square column and the five policy outcomes.
