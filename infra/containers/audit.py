"""Check wheel payloads after installation and in the final container image."""

import base64
import csv
import hashlib
import io
from importlib.metadata import distributions
from pathlib import Path


def check() -> dict:
    verified = 0
    failures: list[str] = []
    count = 0
    for package in distributions():
        count += 1
        record = package.read_text("RECORD")
        if not record:
            failures.append(str(package.name) + " missing RECORD")
            continue
        # Some Python versions filter missing files out of Distribution.files.
        for member, token, size in csv.reader(io.StringIO(record)):
            if not token:
                # Installers may add unsealed metadata and scripts. RECORD excludes itself.
                continue
            mode, expected = token.split("=", 1)
            path = Path(str(package.locate_file(member)))
            try:
                with path.open("rb") as source:
                    actual = hashlib.file_digest(source, mode)
                value = base64.urlsafe_b64encode(actual.digest()).decode().rstrip("=")
                if value != expected or (size and path.stat().st_size != int(size)):
                    failures.append(f"{package.name} {member}")
                else:
                    verified += 1
            except OSError:
                failures.append(f"{package.name} {member} unreadable")
    if not verified or failures:
        raise RuntimeError(
            f"{len(failures)} invalid files in {count} distributions ({verified} verified). "
            f"First 15 failures: {failures[:15]}"
        )
    return dict(packages=count, verified_files=verified)


if __name__ == "__main__":
    print(check())
