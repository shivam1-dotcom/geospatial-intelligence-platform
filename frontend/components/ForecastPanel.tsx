import { FlaskConical, TrendingUp, X } from "lucide-react";
import { clock, fmt, modelNames, sum, labels, type Metric } from "@/lib/data";
import { Chart } from "./Chart";
import { LocalExplanation } from "./LocalExplanation";
import { Horizon, Rank, type AnalysisProps } from "./Insights";

type ForecastProps = Omit<AnalysisProps, "go" | "save" | "nums"> & {
  model: string;
  setModel: (name: string) => void;
  setMetric: (m: Metric) => void;
};
export function ForecastPanel({
  study,
  frame,
  trend,
  view,
  horizon,
  changeHorizon,
  choose,
  selected,
  clear,
  seek,
  model,
  setModel,
  metric,
  setMetric,
}: ForecastProps) {
  const meta = study.meta;
  const run = meta.models;
  const experiment = run?.horizons[horizon];
  const lab = view === "Models";
  if (!run || !experiment)
    return (
      <section className="section">
        <h2>Forecasts unavailable</h2>
        <p>
          This bundle has no model outputs for {horizon} minutes. Choose a published horizon or
          train the reference models and attach the run.
        </p>
        <Horizon value={horizon} change={changeHorizon} />
      </section>
    );
  const zones = study.geo.features
    .map((f) => f.properties)
    .filter((z) => !selected.length || selected.includes(z.zone_id));
  const keys = zones.map((z) => z.key);
  const forecast = sum(frame.forecast, keys),
    actual = sum(frame.actual, keys);
  const single = zones.length === 1 ? zones[0] : null;
  const choice = frame.model || model || experiment.champion;
  const challenger = run.challengers?.[choice];
  const boosted = run.challengers?.xgboost;
  const comparison = boosted?.name === "xgboost" ? boosted.comparisons[String(horizon)] : null;
  const contributions =
    challenger?.name === "xgboost" ? challenger.contributions[String(horizon)] : null;
  const drivers = Object.entries(contributions?.mean_abs_log_contribution ?? {})
    .sort((a, b) => b[1] - a[1])
    .slice(0, 7);
  const scores = experiment.test[choice];
  const gain = Object.entries(experiment.gain)
    .sort((a, b) => b[1] - a[1])
    .slice(0, 7);
  const options: Metric[] = ["forecast", "actual", "error", "uncertainty"];
  return (
    <>
      <section className="section">
        <div className="row">
          <div className="eyebrow">
            {lab ? <FlaskConical size={15} /> : <TrendingUp size={15} />}
            {lab ? "MODEL LAB" : "DEMAND FORECAST"}
          </div>
          {!lab && selected.length > 0 && (
            <button className="small-button" aria-label="Clear selected zones" onClick={clear}>
              <X size={14} />
            </button>
          )}
        </div>
        <h2>
          {lab
            ? "Model comparison"
            : single?.name || (selected.length ? selected.length + " zones" : meta.city)}
        </h2>
        <p>
          {lab
            ? "Held-out results · " +
              meta.period.test +
              " through " +
              meta.period.end +
              " (exclusive)"
            : frame.issue.slice(0, 10) +
              " · " +
              clock(frame.issue) +
              " to " +
              clock(frame.end) +
              " ET"}
        </p>
        <div className="row form-line">
          <label htmlFor="forecast-model">Model</label>
          <select id="forecast-model" value={model} onChange={(e) => setModel(e.target.value)}>
            <option value="">Auto · {modelNames[experiment.champion]}</option>
            {Object.keys(experiment.test).map((k) => (
              <option value={k} key={k}>
                {modelNames[k]}
              </option>
            ))}
          </select>
        </div>
        <div className="row form-line">
          Horizon <Horizon value={horizon} change={changeHorizon} />
        </div>
        {challenger?.name === "stgcn" && (
          <p className="caution">
            Research model · {fmt(challenger.parameters)} parameters. Joint 15, 30 and 60 minute
            forecasts use a common issue window.
          </p>
        )}
        {contributions && (
          <p className="caution">
            Research model · {contributions.trees} boosted trees fitted independently for this
            horizon. The original deployment choice stays fixed.
          </p>
        )}
        {!lab &&
          (frame.forecast ? (
            <>
              <div className="metric-grid">
                {options.map((m) => (
                  <button
                    className={metric === m ? "chosen" : ""}
                    key={m}
                    onClick={() => setMetric(m)}
                  >
                    {labels[m]}
                  </button>
                ))}
              </div>
              <div className="count-header">Forecast pickups</div>
              <div className="hero-count">{fmt(forecast, 1)}</div>
              {single ? (
                <p>
                  90% interval · {fmt(frame.lower?.[single.key], 1)} to{" "}
                  {fmt(frame.upper?.[single.key], 1)} pickups
                </p>
              ) : (
                <p>Select one zone for its 90% prediction interval.</p>
              )}
              <div className="summary-pair">
                <div>
                  <span>Recorded</span>
                  <b>{fmt(actual)}</b>
                </div>
                <div>
                  <span>Forecast − actual</span>
                  <b>{actual != null && forecast != null ? fmt(forecast - actual, 1) : "—"}</b>
                </div>
              </div>
            </>
          ) : (
            <>
              <p>
                {challenger && frame.index >= challenger.stop
                  ? "The graph study ends at the final complete 60-minute window. Select an earlier issue or another model."
                  : "Forecasts are available from " +
                    meta.period.test +
                    ". Earlier dates show historical observations."}
              </p>
              <button className="text-link" onClick={() => seek(meta.default_index)}>
                Jump to test period
              </button>
            </>
          ))}
      </section>
      {!lab && frame.forecast && (
        <section className="section">
          <h3>Actual vs. forecast</h3>
          <div className="chart-key">
            <span>Recorded</span>
            <span>{modelNames[choice]}</span>
          </div>
          <Chart trend={trend} index={frame.index} seek={seek} />
          <p>
            Inputs have a {run.available_after_bins * 15}-minute reporting delay. Outcomes are shown
            for retrospective evaluation.
          </p>
        </section>
      )}
      {!lab &&
        frame.forecast &&
        single &&
        frame.model &&
        ["lightgbm", "xgboost", "poisson"].includes(frame.model) && (
          <LocalExplanation frame={frame} zone={single} />
        )}
      {!lab && frame.forecast && !single && (
        <section className="section">
          <Rank label="Top forecast zones" nums={frame.forecast} zones={zones} choose={choose} />
        </section>
      )}
      <section className="section">
        <h3>Held-out performance</h3>
        <p>
          {modelNames[choice]} · {fmt(scores.n)} zone windows
        </p>
        <dl>
          <dt>MAE · pickups per zone</dt>
          <dd>{fmt(scores.mae, 3)}</dd>
          <dt>RMSE</dt>
          <dd>{fmt(scores.rmse, 3)}</dd>
          <dt>WAPE</dt>
          <dd>{scores.wape != null ? fmt(100 * scores.wape, 1) + "%" : "—"}</dd>
          <dt>90% interval coverage</dt>
          <dd>{fmt(100 * scores.coverage, 1)}%</dd>
          <dt>Mean interval width</dt>
          <dd>{fmt(scores.mean_width, 2)}</dd>
        </dl>
        {experiment.segments?.[choice]?.airports && (
          <div className="caution">
            <strong>Coverage varies by location</strong>
            <p>
              Airport zones · {fmt(100 * experiment.segments[choice].airports.coverage, 1)}% covered
              <br />
              Higher-volume half ·{" "}
              {fmt(100 * experiment.segments[choice].upper_volume_half.coverage, 1)}% covered
            </p>
          </div>
        )}
        {lab && (
          <>
            <table className="comparison-table">
              <thead>
                <tr>
                  <th>Model</th>
                  <th>Val. MAE</th>
                  <th>Test MAE</th>
                </tr>
              </thead>
              <tbody>
                {Object.keys(experiment.test)
                  .sort((a, b) => experiment.validation[a].mae - experiment.validation[b].mae)
                  .map((k) => (
                    <tr key={k} className={k === experiment.champion ? "accent" : ""}>
                      <td>{modelNames[k]}</td>
                      <td>{fmt(experiment.validation[k].mae, 3)}</td>
                      <td>{fmt(experiment.test[k].mae, 3)}</td>
                    </tr>
                  ))}
              </tbody>
            </table>
            <p>
              The highlighted model won the original six-model validation.{" "}
              {run.challengers?.stgcn &&
                "STGCN is a later research comparison. Its shorter horizons exclude the final three and two issue times."}{" "}
              Test outcomes are reserved for evaluation.
            </p>
          </>
        )}
      </section>
      {lab && (
        <>
          {comparison && (
            <section className="section">
              <h3>Matched model study</h3>
              <p>
                June · {fmt(comparison.n)} matching zone windows. Each difference is the change in
                MAE when moving from the reference below to the graph model. Negative values favor
                the graph.
              </p>
              <dl>
                <dt>Graph · three-seed MAE</dt>
                <dd>{fmt(comparison.mae.stgcn_graph, 3)}</dd>
                {(["lightgbm", "xgboost", "stgcn_identity"] as const).map((k) => {
                  const r = comparison.paired["stgcn_graph minus " + k];
                  return (
                    <div key={k} style={{ display: "contents" }}>
                      <dt>{k === "stgcn_identity" ? "Self only" : modelNames[k]}</dt>
                      <dd>
                        {fmt(r.delta_mae, 3)} [{r.paired_block_95.map((x) => fmt(x, 3)).join(", ")}]
                      </dd>
                    </div>
                  );
                })}
              </dl>
              <p>
                95% intervals resample three-day blocks. Graph errors are averaged across three
                seeds. Boosted trees use one seed. The map shows an individual fitted run.
              </p>
            </section>
          )}
          {challenger?.name === "xgboost" && contributions && (
            <section className="section">
              <h3>XGBoost contributions</h3>
              <p>
                Mean absolute TreeSHAP contribution to the log rate on{" "}
                {fmt(contributions.explanation_rows)} sampled test rows. Related features can share
                credit.
              </p>
              {drivers.map(([name, n]) => (
                <div className="importance" key={name}>
                  <span>{name.replaceAll("_", " ")}</span>
                  <i style={{ width: (100 * n) / drivers[0][1] + "%" }} />
                  <b>{fmt(n, 3)}</b>
                </div>
              ))}
              <dl>
                <dt>Experiment</dt>
                <dd>{challenger.id}</dd>
                <dt>Horizon run</dt>
                <dd>{challenger.members[String(horizon)]}</dd>
                <dt>Rescored rows</dt>
                <dd>{fmt(contributions.native_rows)}</dd>
                <dt>Max replay error</dt>
                <dd>{fmt(contributions.max_native_delta, 6)}</dd>
              </dl>
            </section>
          )}
          {challenger?.name === "stgcn" && (
            <section className="section">
              <h3>Graph support weights</h3>
              <p>
                Learned mixture of neighboring signals. These model weights cannot show causality.
              </p>
              {["Boundaries", "Distance", "Outbound", "Inbound", "Time band"].map((label, i) => (
                <div className="importance" key={label}>
                  <span>{label}</span>
                  <i
                    style={{ width: (100 * challenger.mix[i]) / Math.max(...challenger.mix) + "%" }}
                  />
                  <b>{fmt(100 * challenger.mix[i], 1)}%</b>
                </div>
              ))}
              <dl>
                <dt>Graph run</dt>
                <dd>{challenger.id}</dd>
                <dt>Connectivity</dt>
                <dd>{challenger.graph}</dd>
                <dt>Training issues</dt>
                <dd>{fmt(challenger.learning.training_issues)}</dd>
                <dt>Selected epoch</dt>
                <dd>
                  {challenger.learning.selected_epoch} / {challenger.options.epochs}
                </dd>
                <dt>Hidden width</dt>
                <dd>{challenger.options.width}</dd>
                <dt>Dropout</dt>
                <dd>{challenger.options.dropout}</dd>
                <dt>Run duration</dt>
                <dd>{fmt(challenger.duration_s, 1)} s</dd>
              </dl>
            </section>
          )}
          <section className="section">
            <h3>LightGBM feature gain</h3>
            <p>
              Relative share of split gain across the training trees. This describes the model
              globally.
            </p>
            {gain.map(([name, n]) => (
              <div className="importance" key={name}>
                <span>{name.replaceAll("_", " ")}</span>
                <i style={{ width: (100 * n) / gain[0][1] + "%" }} />
                <b>{fmt(n * 100, 1)}%</b>
              </div>
            ))}
          </section>
          <section className="section">
            <h3>Reference run details</h3>
            <dl>
              <dt>Run</dt>
              <dd>{run.id}</dd>
              <dt>Revision</dt>
              <dd>{run.revision.slice(0, 10)}</dd>
              <dt>Training rows</dt>
              <dd>{fmt(experiment.training_examples)}</dd>
              <dt>Boosting rounds</dt>
              <dd>{experiment.rounds}</dd>
              <dt>Learning rate</dt>
              <dd>{experiment.parameters.learning_rate}</dd>
              <dt>Study run time</dt>
              <dd>{fmt(run.duration_s, 1)} s</dd>
            </dl>
          </section>
        </>
      )}
    </>
  );
}
