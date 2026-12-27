import {
  ArrowLeft,
  ArrowRight,
  Check,
  ChevronRight,
  Copy,
  Database,
  Download,
  ExternalLink,
  FileCheck2,
  Search,
} from "lucide-react";
import { useEffect, useState } from "react";
import { download, fmt, type Context } from "@/lib/data";
import { useStudy } from "@/lib/study";

type Asset = {
  category: string;
  title: string;
  name: string;
  provider: string;
  url: string;
  catalog_url: string | null;
  license: string;
  attribution: string;
  acquired_at: string;
  period: string;
  spatial_resolution: string;
  temporal_resolution: string;
  schema_version: string;
  quality: "schema_verified";
  refresh: string;
  scope: string;
  bytes: number;
  sha256: string;
  rows: number | null;
  fields: string[];
};
type Summary = {
  dataset: string;
  id: string;
  count: number;
  categories: Record<string, number>;
  scopes: Record<string, number>;
  bytes: number;
};
type Results = {
  registry: Summary;
  scope_labels: Record<string, string>;
  matched: number;
  matched_bytes: number;
  selection_id: string;
  assets: Asset[];
  limit: number;
  offset: number;
};
const pageSize = 6;
const size = (n: number) => {
  if (n < 1024) return fmt(n) + " B";
  const level = Math.min(3, Math.floor(Math.log(n) / Math.log(1024)));
  return fmt(n / 1024 ** level, 1) + " " + ["B", "KiB", "MiB", "GiB"][level];
};

function Digest({ value }: { value: string }) {
  const [message, setMessage] = useState("");
  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setMessage("Copied");
    } catch {
      setMessage("Select the checksum to copy it manually.");
    }
  }
  return (
    <div className="source-digest">
      <div className="row">
        <span>SHA-256</span>
        <button onClick={() => void copy()} aria-label="Copy checksum">
          {message === "Copied" ? <Check size={12} /> : <Copy size={12} />}Copy
        </button>
      </div>
      <code>{value}</code>
      {message && <span role="status">{message}</span>}
    </div>
  );
}

function Receipt({ asset: a, labels }: { asset: Asset; labels: Record<string, string> }) {
  const time = new Date(a.acquired_at).toISOString();
  return (
    <details className="source-file">
      <summary aria-label={a.title + " " + a.period + " " + a.name}>
        <div>
          <div className="source-date">
            {a.category} · {a.period}
          </div>
          <strong>{a.title}</strong>
          <div className="source-filename">{a.name}</div>
        </div>
        <ChevronRight size={14} />
      </summary>
      <div className="source-inside">
        <div className="source-check">
          <FileCheck2 size={14} />
          Schema verified at acquisition
        </div>
        <dl>
          <dt>Provider</dt>
          <dd>{a.provider}</dd>
          <dt>Acquired</dt>
          <dd>
            <time dateTime={time}>
              {time.slice(0, 10)} · {time.slice(11, 16)} UTC
            </time>
          </dd>
          <dt>Spatial unit</dt>
          <dd>{a.spatial_resolution}</dd>
          <dt>Time step</dt>
          <dd>{a.temporal_resolution}</dd>
          <dt>Refresh</dt>
          <dd>{a.refresh}</dd>
          <dt>Schema</dt>
          <dd>{a.schema_version}</dd>
          {a.rows !== null && (
            <>
              <dt>Source rows</dt>
              <dd>{fmt(a.rows)}</dd>
            </>
          )}
          <dt>Digest covers</dt>
          <dd>
            {labels[a.scope]} · {size(a.bytes)}
          </dd>
        </dl>
        {a.fields.length > 0 && (
          <details className="source-fields">
            <summary>Recorded fields ({a.fields.length})</summary>
            <p>{a.fields.join(", ")}</p>
          </details>
        )}
        <Digest value={a.sha256} />
        <h4>License & terms</h4>
        <p>{a.license}</p>
        <h4>Attribution</h4>
        <p>{a.attribution}</p>
        <a className="text-link" rel="noreferrer" target="_blank" href={a.catalog_url || a.url}>
          {a.catalog_url ? "View source catalog" : "Open source"} <ExternalLink size={13} />
        </a>
        {a.scope === "window" && (
          <p>The hash covers the extracted window. The catalog links to its parent scene.</p>
        )}
        {a.scope === "stream" && (
          <p>
            All byte ranges were read and hashed in order. Only the counts and receipt were
            retained.
          </p>
        )}
        {a.scope === "gzip" && (
          <p>The hash covers the compressed copy. A new response can differ.</p>
        )}
      </div>
    </details>
  );
}

function SourceBrowser({ initial }: { initial: string }) {
  const [query, setQuery] = useState(initial);
  const [category, setCategory] = useState("");
  const [scope, setScope] = useState("");
  const [page, setPage] = useState(0);
  const [failure, setFailure] = useState("");
  const [busy, setBusy] = useState(false);
  const [facets, setFacets] = useState<Pick<Results, "registry" | "scope_labels">>();
  const params = new URLSearchParams();
  if (query.trim()) params.set("q", query.trim());
  if (category) params.set("category", category);
  if (scope) params.set("scope", scope);
  const filter = params.toString();
  params.set("offset", String(page * pageSize));
  params.set("limit", String(pageSize));
  const study = useStudy<Results>(
    "datasets/registry?" + params.toString(),
    undefined,
    query ? 200 : 0,
  );
  const data = study.data;
  useEffect(() => {
    if (data) setFacets({ registry: data.registry, scope_labels: data.scope_labels });
  }, [data]);
  const info = data || facets;
  function change() {
    setPage(0);
    setFailure("");
  }
  async function exportData() {
    if (!data) return;
    setBusy(true);
    setFailure("");
    try {
      await download(
        "datasets/registry.json" + (filter ? "?" + filter : ""),
        "GeoMind-sources-" + data.selection_id + ".json",
      );
    } catch (e) {
      setFailure((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="section source-browser">
      {info && (
        <>
          <div className="source-count">
            <strong>{fmt(info.registry.count)}</strong>
            <span>
              source receipts
              <br />
              {Object.keys(info.registry.categories).length} study areas ·{" "}
              {size(info.registry.bytes)}
            </span>
          </div>
          <p>
            Search acquired inputs, including supporting files and metadata. A schema check does not
            guarantee full coverage.
          </p>
        </>
      )}
      <div className="source-controls">
        <label className="source-search">
          <Search size={14} />
          <input
            type="search"
            placeholder="Provider, field, date or checksum"
            aria-label="Search sources"
            maxLength={120}
            value={query}
            onChange={(e) => {
              change();
              setQuery(e.target.value);
            }}
          />
        </label>
        <div>
          <select
            aria-label="Study area"
            value={category}
            onChange={(e) => {
              change();
              setCategory(e.target.value);
            }}
          >
            <option value="">All areas</option>
            {Object.entries(info?.registry.categories ?? {}).map(([name, n]) => (
              <option key={name} value={name}>
                {name} ({n})
              </option>
            ))}
          </select>
          <select
            aria-label="Checksum scope"
            value={scope}
            onChange={(e) => {
              change();
              setScope(e.target.value);
            }}
          >
            <option value="">All file types</option>
            {Object.entries(info?.registry.scopes ?? {}).map(([name, n]) => (
              <option key={name} value={name}>
                {
                  {
                    file: "Stored files",
                    window: "Raster windows",
                    stream: "Range scans",
                    gzip: "Gzip archives",
                  }[name]
                }{" "}
                ({n})
              </option>
            ))}
          </select>
        </div>
      </div>
      {(query || category || scope) && (
        <button
          className="text-link"
          onClick={() => {
            change();
            setQuery("");
            setCategory("");
            setScope("");
          }}
        >
          Clear filters
        </button>
      )}
      {study.loading && <p role="status">Finding sources…</p>}
      {study.error && (
        <p className="caution" role="alert">
          {study.error} <button onClick={study.retry}>Retry</button>
        </p>
      )}
      {data && (
        <>
          <div className="row source-match">
            <span role="status">
              {data.matched === 1 ? "1 match" : fmt(data.matched) + " matches"} ·{" "}
              {size(data.matched_bytes)}
            </span>
            <button
              disabled={!data.matched || busy}
              onClick={() => void exportData()}
              aria-label="Export matching receipts"
            >
              <Download size={13} />
              {busy ? "Saving…" : "JSON"}
            </button>
          </div>
          {failure && (
            <p className="caution" role="alert">
              {failure}
            </p>
          )}
          {!data.matched && <p>No files match. Try a provider, filename or month.</p>}
          {data.assets.map((a) => (
            <Receipt key={a.name} asset={a} labels={data.scope_labels} />
          ))}
          {data.matched > pageSize && (
            <div className="row source-pages">
              <button
                disabled={!page}
                aria-label="Previous sources"
                onClick={() => setPage((p) => p - 1)}
              >
                <ArrowLeft size={15} />
              </button>
              <span>
                {page + 1} / {Math.ceil(data.matched / pageSize)}
              </span>
              <button
                disabled={(page + 1) * pageSize >= data.matched}
                aria-label="Next sources"
                onClick={() => setPage((p) => p + 1)}
              >
                <ArrowRight size={15} />
              </button>
            </div>
          )}
          <p className="source-foot">
            Register {data.registry.id} · Study {data.registry.dataset}
          </p>
        </>
      )}
    </section>
  );
}

export function SourcePanel({ meta }: { meta: Context }) {
  const [query, setQuery] = useState<string | null>(null);
  function switchTo(initial: string | null) {
    setQuery(initial);
    document.querySelector(".insights")?.scrollTo(0, 0);
  }
  const total = meta.sources.reduce((sum, row) => sum + row.raw, 0);
  const kept = meta.sources.reduce((sum, row) => sum + row.accepted, 0);
  return (
    <>
      <section className="section source-heading">
        <div className="eyebrow">
          <Database size={14} />
          DATA REGISTER
        </div>
        <h2>{query === null ? meta.source : "Source library"}</h2>
        <div className="segments" role="group" aria-label="Data register">
          <button aria-pressed={query === null} onClick={() => switchTo(null)}>
            Pickup audit
          </button>
          <button aria-pressed={query !== null} onClick={() => switchTo("")}>
            All sources
          </button>
        </div>
      </section>
      {query !== null ? (
        <SourceBrowser initial={query} />
      ) : (
        <>
          <section className="section source-coverage">
            <h3>Recorded pickups</h3>
            <div className="source-count">
              <strong>{fmt(meta.total)}</strong>
            </div>
            <p>
              Public monthly files aggregated into 15-minute intervals. Requests without a recorded
              trip are absent.
            </p>
            <dl>
              <dt>Study ID</dt>
              <dd>{meta.dataset}</dd>
              <dt>Built</dt>
              <dd>{new Date(meta.created).toLocaleDateString("en-US")}</dd>
              <dt>Missing zone intervals</dt>
              <dd>{fmt(meta.missing_cells)}</dd>
            </dl>
            <a className="text-link" href={meta.source_url} rel="noreferrer" target="_blank">
              Open the TLC catalog <ExternalLink size={14} />
            </a>
          </section>
          <section className="section source-months">
            <h3>Monthly quality</h3>
            <p>
              {fmt((100 * kept) / total, 2)}% of {fmt(total)} source rows passed the citywide pickup
              checks. Select a month for its receipt.
            </p>
            <div className="source-grid source-grid-head">
              <span>Month</span>
              <span>Accepted</span>
              <span>Excluded</span>
            </div>
            {meta.sources.map((s) => (
              <button
                aria-label={"Source for " + s.month}
                key={s.month}
                className="source-grid"
                onClick={() => switchTo(s.input)}
              >
                <b>{s.month}</b>
                <span>{fmt(s.accepted)}</span>
                <span>{fmt(s.raw - s.accepted)}</span>
                <ChevronRight size={13} />
              </button>
            ))}
            <div className="source-grid source-total">
              <span>Total</span>
              <span>{fmt(kept)}</span>
              <span>{fmt(total - kept)}</span>
            </div>
            {meta.total !== kept && (
              <p>Only pickups within the selected study area appear in this replay.</p>
            )}
          </section>
        </>
      )}
    </>
  );
}
