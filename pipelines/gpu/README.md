# CPU and CUDA comparisons

Run from the repository root. See the [registered design](PROTOCOL.md). All inputs are public study releases included in the repository. No device package is required for the dashboard. Never compare results from different hosts or environments.

## Linux accelerated run

The hashed [wheel list](requirements.txt) targets CPython 3.12 and Linux x86-64. Review NVIDIA's [RAPIDS platform support](https://docs.rapids.ai/platform-support/) and [installation guide](https://docs.rapids.ai/install/) before running. The CUDA packages require a compatible host driver. The commands install Python libraries into a separate environment and leave the driver alone. Use an isolated cache and temporary directory with enough space for several gigabytes of wheels and unpacked libraries.

```bash
uv venv --python 3.12 runs/cuda-env
export GPU_PYTHON="$PWD/runs/cuda-env/bin/python"
uv pip install --python "$GPU_PYTHON" --only-binary :all: --require-hashes -r pipelines/gpu/requirements.txt
uv pip check --python "$GPU_PYTHON"
"$GPU_PYTHON" -m pipelines.gpu.benchmark --probe
"$GPU_PYTHON" -m pipelines.gpu.benchmark --device cuda --quick --work runs/smoke --report runs/smoke/result.json
"$GPU_PYTHON" -m pipelines.gpu.benchmark --device cuda --work runs/acceleration --report reports/acceleration.json
```

Run only after reading the output of the probe. A detected driver is insufficient evidence. The test allocates an actual CuPy array, reduces it, copies the answer to the host and synchronizes the device. NVIDIA Management Library (NVML) telemetry is independent. Missing fields stay null. The peak of 20 ms samples can miss short-lived allocations. Card-wide memory includes desktop use. PyTorch also records its allocator peak. The worker checks headroom before each size. A library failure or timeout in an isolated process preserves earlier receipts.

## CPU and fallback

For the six CPU tasks in a development environment, use the research and deep learning extras. The additional Polars wheel hashes are a subset of the same experiment lock.

```bash
uv sync --locked --extra research --extra deep
uv pip install --require-hashes -r pipelines/gpu/cpu-addons.txt
python -m pipelines.gpu.benchmark --device cpu --work runs/cpu --report runs/cpu/results.json
```

Activate that virtual environment or use its Python executable directly. A small check of the core environment alone is `python -m pipelines.gpu.benchmark --task nearest --task trailing --device auto --quick`. Automatic mode runs the CPU reference first and records unavailable accelerators without timing a substitute under a CUDA name. Strict CUDA mode exits nonzero if any required pair is unavailable. A failed consistency test or unexpected execution failure is an error in either mode.

- Use `--task` repeatedly for a subset of the workloads. Use `--resume` with a private working directory to reuse completed workers on the same host with the same source fingerprint, versions and trial length. Use a fresh directory after changing inputs. Do not accept receipts from an untrusted directory.
- `--quick` runs only the smallest size with one measured call after initialization. It never qualifies as a completed benchmark. The full run records five measurements and the first call separately. Large arrays, stderr logs and per-worker JSON remain in the work directory.
- The result compares median elapsed milliseconds with host inputs and outputs. A ratio greater than one favors the engine named in `other`. Ratios are omitted on mismatch. Inspect the reference name as some comparisons are between two CPU implementations.
- Model samples are for timing and prediction consistency. The regular forecasting and deployment modules own operational accuracy and calibration.

The [CuPy performance guide](https://docs.cupy.dev/en/stable/user_guide/performance.html) explains why explicit synchronization matters. The training implementations use [cuML Ridge](https://docs.nvidia.com/cuml/latest/api/generated/cuml.linear_model.Ridge/) and the [XGBoost histogram algorithm](https://xgboost.readthedocs.io/en/stable/gpu/). Torch fits start from the same seeded CPU initialization. The phase called compute includes any additional framework-managed transfers and training setup within a fit.

## Reading the recorded run

[Results and exclusions](../../BENCHMARKS.md#accelerator-study) accompany a [timing receipt](../../reports/acceleration.json) and its [array audit](../../reports/acceleration-audit.json). The recorded run collected every timing but failed one prediction gate. Leave its exit status visible. A successful audit means the result and its exclusion are internally consistent.

```bash
# Check hardware and code fingerprints, timing summaries, ratios and exclusions on CPU.
python -m scripts.check_acceleration
# After a fresh run, rebuild inputs, compare saved arrays, re-score labels and count near-ties.
"$GPU_PYTHON" -m scripts.check_acceleration --source reports/acceleration.json --work runs/acceleration --output runs/acceleration/audit.json
```

Run the second command in the same locked environment that generated the arrays. The repository holds digests and measurements. The intermediate arrays stay with the operator.

The application exposes the verified historical study at `GET /api/v1/experiments/acceleration`. The view includes all five warm samples for each engine and size and uses null for a disqualified ratio. Append `/receipt` for the original JSON. Compare its SHA-256 with `audit.receipt` in the view. The API repeats the table audit and checks the separately recorded raw array counts. Only the offline command with `--work` rereads the arrays.
