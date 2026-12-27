"""Recompute sampled site costs with independent turn-aware bidirectional path search."""

from pathlib import Path

import numpy as np

from geomind.io import read_json, verify_bundle, write_json
from geomind.sites.support import snap
from geomind.transport.network import Network
from geomind.transport.search import costs, search


def verify(root: Path, seed: int = 42) -> dict:
    net = Network(root)
    path = root / "sites"
    meta = verify_bundle(path, ("nearby.json.gz", "access.npz", "candidates.json"))
    assert net.meta["id"] == meta["network"]
    sites = read_json(path / "candidates.json")
    rng = np.random.default_rng(seed)
    base = costs(net)
    rows = []
    with np.load(path / "access.npz", allow_pickle=False) as data:
        units, gap = snap(net, np.column_stack([data["x"], data["y"]]))
        np.testing.assert_allclose(gap, data["snap_m"], rtol=0.00001)
        inbound, outbound = data["inbound"], data["outbound"]
        valid = data["valid"]
        for i in rng.choice(len(sites), size=12, replace=False):
            near = valid & (inbound[i] < 900) & (inbound[i] > 180)
            j = int(rng.choice(np.flatnonzero(near)))
            for key in ("inbound", "outbound"):
                a, b = int(units[j]), int(sites[i]["node"])
                reported = float(inbound[i, j])
                if key == "outbound":
                    a, b = b, a
                    reported = float(outbound[i, j])
                route = search(net, a, b, base, "bidirectional")
                direct = float(base.seconds[list(route.edges)].sum())
                if abs(direct - reported) > 0.001:
                    raise AssertionError(f"Travel time mismatch for {i},{j},{key}")
                rows.append(
                    {
                        "node": sites[i]["id"],
                        "unit": j,
                        "direction": key,
                        "matrix": reported,
                        "path": direct,
                    }
                )
    return {
        "archive": meta["id"],
        "seed": seed,
        "cases": rows,
        "n": len(rows),
        "max_abs_error_s": max(abs(row["path"] - row["matrix"]) for row in rows),
        "attribution": meta["attribution"],
        "license": meta["license"],
    }


if __name__ == "__main__":
    result = verify(Path("data/sample/osm-nyc"))
    write_json(Path("reports/access-check.json"), result)
    print(result["n"], result["max_abs_error_s"])
