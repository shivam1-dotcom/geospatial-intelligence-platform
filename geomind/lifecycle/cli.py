"""GeoMind model operations. Keep the optional tracking runtime off the API import path."""

import json
from pathlib import Path

import typer

app = typer.Typer(
    no_args_is_help=True, help="Validate, track and serve local native demand models."
)
DEFAULT = Path("runs/lifecycle")
SOURCE = Path("data/sample/nyc")


def emit(payload: dict) -> None:
    typer.echo(json.dumps(payload, indent=2, allow_nan=False))


@app.command()
def train(
    rounds: int = 120,
    minutes: int = 60,
    home: Path = DEFAULT,
    snapshot: Path = SOURCE,
    threads: int = 2,
) -> None:
    """Fit, validate, log and register one candidate without activation."""
    from geomind.lifecycle.commands import design
    from geomind.lifecycle.ledger import Ledger
    from geomind.lifecycle.tracking import track

    emit(track(Ledger(home), design(snapshot), minutes, rounds, threads))


@app.command()
def rehearse(home: Path = Path("runs/rehearsal"), snapshot: Path = SOURCE) -> None:
    """Run the two-candidate historical rollback exercise in a separate namespace."""
    from geomind.lifecycle.commands import design, rehearse

    emit(rehearse(home, design(snapshot)))


@app.command()
def status(home: Path = DEFAULT) -> None:
    """Show catalog receipts, active generation, deployment history and mirror status."""
    from geomind.lifecycle.ledger import Ledger

    emit(Ledger(home).status())


@app.command()
def promote(
    identifier: str,
    expected: int,
    actor: str,
    reason: str,
    home: Path = DEFAULT,
    snapshot: Path = SOURCE,
) -> None:
    """Activate a validated release at the given prior generation."""
    from geomind.lifecycle.commands import activate, design
    from geomind.lifecycle.ledger import Ledger

    emit(
        activate(
            Ledger(home),
            design(snapshot),
            identifier,
            action="promote",
            expected=expected,
            actor=actor,
            reason=reason,
        )
    )


@app.command()
def rollback(
    identifier: str,
    expected: int,
    actor: str,
    reason: str,
    home: Path = DEFAULT,
    snapshot: Path = SOURCE,
) -> None:
    """Restore a previously served release after fresh validation."""
    from geomind.lifecycle.commands import activate, design
    from geomind.lifecycle.ledger import Ledger

    emit(
        activate(
            Ledger(home),
            design(snapshot),
            identifier,
            action="rollback",
            expected=expected,
            actor=actor,
            reason=reason,
        )
    )


@app.command()
def reconcile(home: Path = DEFAULT) -> None:
    """Retry alias updates against the authoritative local journal."""
    from geomind.lifecycle.ledger import Ledger
    from geomind.lifecycle.tracking import reconcile

    emit(reconcile(Ledger(home)))
