"""Explicit operator actions and a repeatable local change rehearsal."""

import os
from pathlib import Path
from typing import Literal

from geomind.forecasting.features import Features
from geomind.io import write_json
from geomind.lifecycle.gates import gates
from geomind.lifecycle.ledger import Ledger
from geomind.lifecycle.package import load_package
from geomind.lifecycle.tracking import artifact_check, configure, reconcile, track


def design(path: Path) -> Features:
    from backend.explain import replay_features
    from backend.snapshot import Snapshot

    return replay_features(Snapshot(path))


def activate(
    ledger: Ledger,
    f: Features,
    identifier: str,
    *,
    action: Literal["promote", "rollback"],
    expected: int,
    actor: str,
    reason: str,
    threads: int = 2,
) -> dict:
    links = {v["id"]: v for v in ledger.status()["versions"]}
    if identifier not in links:
        raise ValueError("Unregistered release")
    card, _ = load_package(ledger.home, identifier)
    artifact_check(configure(ledger.home), links[identifier], ledger.home)
    event = ledger.change(
        identifier,
        action=action,
        expected=expected,
        actor=actor,
        reason=reason,
        f=f,
        minutes=card["contract"]["horizon"],
        threads=threads,
    )
    # The journal is authoritative. If the registry is unavailable, retry only reconciliation.
    try:
        aliases = reconcile(ledger)
    except Exception as exc:
        raise RuntimeError(
            f"Local generation {event['generation']} committed. Run ops reconcile to retry the registry."
        ) from exc
    return dict(event=event, aliases=aliases)


def rehearse(home: Path, f: Features) -> dict:
    """Resume an interrupted local rehearsal without touching an unrelated deployment."""
    if os.getenv("GEOMIND_MLFLOW_URI"):
        raise ValueError("Use a dedicated local tracking database for this rehearsal")
    ledger = Ledger(home)
    state = ledger.status()
    if len(state["versions"]) > 2 or any(
        change["actor"] != "rehearsal" for change in state["history"]
    ):
        raise ValueError("Use an isolated rehearsal directory")
    candidates = {}
    for v in state["versions"]:
        card, _ = load_package(home, v["id"])
        if (
            card["contract"]["dataset"] != f.panel.dataset
            or card["contract"]["horizon"] != 60
            or card["rounds"] not in (80, 120)
        ):
            raise ValueError("Unexpected rehearsal inputs")
        candidates[card["rounds"]] = v
    for rounds in (80, 120):
        if rounds not in candidates:
            candidates[rounds] = track(ledger, f, 60, rounds)
    scores = []
    for rounds, v in candidates.items():
        card, _ = load_package(home, v["id"])
        validation = card["validation"]
        scores.append(
            dict(
                id=v["id"],
                rounds=rounds,
                mae=validation["selection"]["model"]["mae"],
                checks=gates(validation),
            )
        )
    scores.sort(key=lambda x: (x["mae"], x["rounds"]))
    write_json(home / "selection.json", scores)
    if len(scores) != 2 or not all(all(x["checks"].values()) for x in scores):
        raise ValueError("Rehearsal stopped. See selection.json for failed gates.")
    better, first = scores[0]["id"], scores[1]["id"]
    plan: list[tuple[Literal["promote", "rollback"], str, str]] = [
        ("promote", first, "Establish a validated rehearsal baseline"),
        ("promote", better, "Promote the lowest validation MAE"),
        ("rollback", first, "Exercise recovery to the last known validated model"),
        ("promote", better, "Restore the validation winner after the exercise"),
    ]
    if len(state["history"]) > len(plan):
        raise ValueError("Unexpected activation history")
    for generation, (action, identifier, reason) in enumerate(plan):
        if generation < len(state["history"]):
            event = state["history"][generation]
            if event["active"] != identifier or event["action"] != action:
                raise ValueError("History does not match the rehearsal")
            if generation + 1 == state["generation"]:
                reconcile(ledger)
        else:
            activate(
                ledger,
                f,
                identifier,
                action=action,
                expected=generation,
                actor="rehearsal",
                reason=reason,
            )
    result = ledger.status()
    write_json(home / "rollout.json", result)
    return result
