# Local HTTP load check

Use a dedicated **loopback** process serving the packaged NYC study. The client accepts a local unprivileged port only, ignores proxy settings and rejects redirects. No traffic leaves the local machine during the measurement. Dependency installation requires internet access.

## Server

In the project Python 3.13 environment, from the repository root, run the following in a dedicated terminal. Keep the ordinary demo on a different port. The larger request budget applies only to this test process. Job execution is disabled.

```sh
GEOMIND_REQUESTS_MINUTE=10000 GEOMIND_JOB_MODE=disabled python -m geomind.cli serve --port 8322
```

## Client

The [Locust library](https://docs.locust.io/en/stable/use-as-lib.html) runs in another environment because it patches networking in its own process. Do not import it into the API server. From the same checkout in a separate terminal, use the Python 3.13 lock.

```sh
uv venv --no-project --python 3.13 runs/load/env
client=runs/load/env/bin/python
uv pip sync --python "$client" --only-binary :all: --require-hashes pipelines/load/requirements.txt
uv pip check --python "$client"
"$client" -m pipelines.load.run --port 8322 --revision "$(git rev-parse HEAD)" --rounds 50
```

On Windows, use PowerShell and choose an environment directory with enough space.

```powershell
$dir = 'runs/load/env'
uv venv --no-project --python 3.13 $dir
$client = Join-Path $dir 'Scripts/python.exe'
uv pip sync --python $client --only-binary :all: --require-hashes pipelines/load/requirements.txt
uv pip check --python $client
& $client -m pipelines.load.run --port 8322 --revision (git rev-parse HEAD) --rounds 50
```

The Windows server variables can be set in its dedicated terminal with `$env:GEOMIND_REQUESTS_MINUTE='10000'` and `$env:GEOMIND_JOB_MODE='disabled'`. If authentication is required, supply the client credential privately through `GEOMIND_BENCHMARK_KEY`. Test the same source revision that you record. Stop the dedicated server after the trial.

## Design and interpretation

- Three preflight requests per path must agree. Check arrays for 263 zones, bounds around predictions, full-geometry Manhattan intersections, June collision totals, and the six range-scan receipts. Each measured body must match its own reference SHA-256 and each summary must be a cache hit.
- Run 1, 4 and 8 users in sequence. All users start behind a barrier. Each cycles through four paths in a staggered order, with a 50 ms pause between requests and persistent sessions. With 50 rounds this yields 200, 800 and 1,600 requests. Timeouts, status errors and mismatches count as failures. The process exits nonzero for invalid evidence.
- The JSON at `runs/load/observations.json` records every Locust response time in milliseconds to three decimal places, nearest-rank quantiles, counts, failures and throughput. Timer boundaries exclude the following digest check and pause. Throughput includes both. `met` reports measured targets separately from correctness.
- These are warm, closed-loop observations on one host. They do not establish saturation, production capacity, network performance, storage throughput, browser rendering time or uncached tail latency.

Regenerate the lock deliberately with `uv pip compile --python-version 3.13 --universal --generate-hashes --no-emit-index-url --no-header --no-annotate pipelines/load/requirements.in -o pipelines/load/requirements.txt`. Rerun the client and checks after changing versions.
