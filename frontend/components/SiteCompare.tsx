import type { Factors, Ranking, Site, Network, Census, Layer } from "@/lib/sites";
import { fmt } from "@/lib/data";
import { pct, palette } from "@/lib/study";

const short: Record<string, string> = {
  residents: "Density",
  commerce: "Commerce",
  complements: "Mix",
  rivals: "Few peers",
  transit: "Transit",
  roads: "Junctions",
  pickups: "Pickups",
  storage: "Storage",
  catchment: "Reach",
  gap: "Gain",
  travel: "Time",
  rent: "Cost",
};
const dollars = (v: number | null) => (v == null ? "—" : "$" + fmt(v));
export function Household({ row, layer, index }: { row: Census; layer: Layer; index: number }) {
  return (
    <div className="tract-details">
      <h3>
        {row.borough} · Tract {row.geoid.slice(5)}
      </h3>
      <p>ACS 2018–22 · 90% margins of error</p>
      <div className="comparison">
        <div className="row">
          Residents{" "}
          <b>
            {fmt(row.population)} ± {fmt(row.population_moe)}
          </b>
        </div>
        <div className="row">
          Median income{" "}
          <b>
            {dollars(row.median_income)} ± {dollars(row.median_income_moe)}
          </b>
        </div>
        <div className="row">
          Gross housing rent{" "}
          <b>
            {dollars(row.median_gross_rent)} ± {dollars(row.median_gross_rent_moe)}
          </b>
        </div>
        <div className="row">
          Median age <b>{fmt(row.median_age, 1)}</b>
        </div>
        <div className="row">
          Transit commuters <b>{row.workers ? pct(row.transit_commuters / row.workers) : "—"}</b>
        </div>
        <div className="row">
          Modeled reach · tract <b>{pct(layer.coverage[index], 1)}</b>
        </div>
        <div className="row">
          Existing reach <b>{pct(layer.existing[index], 1)}</b>
        </div>
      </div>
      <p>
        Access shares use residents on the connected network. Housing rent excludes commercial
        leases.
      </p>
    </div>
  );
}

export function Compare({ a, b, report }: { a: Site; b: Site; report: Ranking }) {
  const keys = Object.keys(report.criteria);
  const angle = (i: number) => i * ((2 * Math.PI) / keys.length) - Math.PI / 2;
  const point = (i: number, r: number) => [
    165 + Math.cos(angle(i)) * r,
    124 + Math.sin(angle(i)) * r,
  ];
  const ring = (r: number, values?: Factors) =>
    keys.map((k, i) => point(i, r * (values?.[k] ?? 1)).join(",")).join(" ");
  return (
    <>
      <h3>Relative strengths</h3>
      <div className="radar-key">
        <b>A</b>
        {a.name}
      </div>
      <div className="radar-key">
        <b style={{ color: palette[1] }}>B</b>
        {b.name}
      </div>
      <svg className="radar" role="img" aria-label="Relative site comparison" viewBox="0 0 330 248">
        {[1, 2, 3, 4].map((n) => (
          <polygon key={n} points={ring(n * 23)} fill="none" stroke="#375068" strokeWidth={1} />
        ))}
        {keys.map((k, i) => {
          const [x, y] = point(i, 92),
            [tx, ty] = point(i, 110);
          return (
            <g key={k}>
              <line x1={165} x2={x} y1={124} y2={y} stroke="#375068" />
              <text x={tx} y={ty + 3} fill="#bfd2e5" fontSize={11} textAnchor="middle">
                {short[k]}
              </text>
            </g>
          );
        })}
        {[b, a].map((r, i) => (
          <g key={r.id} stroke={palette[1 - i]} fill={palette[1 - i]}>
            <polygon points={ring(92, r.benefit)} fillOpacity={0.21} strokeWidth={2} />
            {keys.map((k, j) => {
              const [x, y] = point(j, r.benefit[k] * 92);
              return <circle key={k} cx={x} cy={y} r={2.4} />;
            })}
          </g>
        ))}
      </svg>
      <p>
        Outer edge is more favourable within this shortlist. A lower cost or shorter time plots
        farther out. The map shows A.
      </p>
      <table className="comparison-table site-table">
        <thead>
          <tr>
            <th>Factor</th>
            <th>A</th>
            <th>B</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>Suitability</td>
            <td>{a.score.toFixed(3)}</td>
            <td>{b.score.toFixed(3)}</td>
          </tr>
          {keys.map((k) => (
            <tr key={k}>
              <td>
                {report.criteria[k].label}
                <small>{report.criteria[k].unit}</small>
              </td>
              <td>{fmt(a.values[k], 1)}</td>
              <td>{fmt(b.values[k], 1)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

export function Assessment({ site, report }: { site: Site; report: Ranking }) {
  const factor = (k: string) =>
    report.criteria[k].label.toLowerCase() +
    " (" +
    fmt(site.values[k], 1) +
    " " +
    report.criteria[k].unit +
    ")";
  return (
    <>
      <h3>What drives this score?</h3>
      {site.strengths.length > 0 && (
        <p>
          <b className="accent">Raises</b> · {site.strengths.map(factor).join(", ")}
        </p>
      )}
      {site.limitations.length > 0 && (
        <p>
          <b className="caution">Lowers</b> · {site.limitations.map(factor).join(", ")}
        </p>
      )}
      {!site.strengths.length && !site.limitations.length && (
        <p>No single factor changes the score when removed.</p>
      )}
      <p>Remove each criterion in turn and renormalize. Report the largest changes.</p>
      <h3>Weight sensitivity</h3>
      <div className="stat-strip">
        <span>
          <strong>{pct(site.win_fraction, 1)}</strong>Ranks first
        </span>
        <span>
          <strong>{pct(site.top5_fraction, 1)}</strong>Top five
        </span>
        <span>
          <strong>{site.rank_range.join("–")}</strong>Rank range
        </span>
      </div>
      <p>
        {report.stability.samples} independent trials vary priorities by ±30%. Range covers the 5th
        to 95th percentiles. Frequencies describe preferences only.
      </p>
      <details className="site-details">
        <summary>All factors and effects</summary>
        <table className="comparison-table site-table">
          <thead>
            <tr>
              <th>Factor</th>
              <th>Observed</th>
              <th>Δ score</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(report.criteria).map(([k, v]) => (
              <tr key={k}>
                <td>
                  {v.label}
                  <small>{v.unit}</small>
                </td>
                <td>{fmt(site.values[k], 1)}</td>
                <td>
                  {site.exclusion_delta[k] > 0 ? "+" : ""}
                  {site.exclusion_delta[k].toFixed(3)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </>
  );
}

export function NetworkResult({ plan, ranking }: { plan: Network; ranking: Ranking }) {
  const { best, existing, individual_ranking: other } = plan;
  if (!plan.feasible) return <p className="caution">{plan.reason}</p>;
  const site = (id: number) => ranking.sites.find((s) => s.id === id)!;
  return (
    <>
      <h3>Selected network</h3>
      {best.ids.map((id, i) => (
        <div className="radar-key" key={id}>
          <b>{String.fromCharCode(65 + i)}</b>
          {site(id).name} · {site(id).area}
        </div>
      ))}
      <div className="stat-strip">
        <span>
          <strong>{pct(best.share, 2)}</strong>Covered
        </span>
        <span>
          <strong>{fmt(best.mean_minutes, 2)}</strong>Mean min
        </span>
        <span>
          <strong>{fmt(plan.admissible_sets)}</strong>Feasible sets
        </span>
      </div>
      {existing && (
        <p>
          <b className="accent">{fmt(best.newly_covered)}</b> additional residents within the
          cutoff. Modeled reach rises from {pct(existing.share, 2)} to {pct(best.share, 2)}.
        </p>
      )}
      <table className="comparison-table site-table">
        <thead>
          <tr>
            <th>Network</th>
            <th>In reach</th>
            <th>Mean min</th>
          </tr>
        </thead>
        <tbody>
          {existing && (
            <tr>
              <td>Existing</td>
              <td>{fmt(existing.within)}</td>
              <td>{fmt(existing.mean_minutes, 2)}</td>
            </tr>
          )}
          <tr>
            <td>By site rank</td>
            <td>{fmt(other.within)}</td>
            <td>{fmt(other.mean_minutes, 2)}</td>
          </tr>
          <tr>
            <td>Joint choice</td>
            <td>{fmt(best.within)}</td>
            <td>{fmt(best.mean_minutes, 2)}</td>
          </tr>
        </tbody>
      </table>
      <p>
        Checked {fmt(plan.sets_evaluated)} sets. Independent ranking picks{" "}
        {other.ids.map((id) => "#" + site(id).rank).join(", ")}. Each resident counts once at their
        closest service.
      </p>
      {best.monthly_cost != null && (
        <p>
          Assumed cost {dollars(best.monthly_cost)}/month. Ranked alternative{" "}
          {dollars(other.monthly_cost)}
          {other.affordable ? "" : " exceeds budget"}.
        </p>
      )}
    </>
  );
}
