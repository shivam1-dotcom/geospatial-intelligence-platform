"""Check Git-tracked internal Markdown destinations and section links, including case."""

from __future__ import annotations

import posixpath
import re
import subprocess
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"!?\[[^\]\n]*\]\((?:<([^>]+)>|([^\s)]+))(?:\s+[\"'][^\"']*[\"'])?\)")
HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$")
CODE = re.compile(r"(`+).*?\1")
FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")


def parse(text: str) -> tuple[set[str], list[tuple[int, str]]]:
    anchors = set()
    links = []
    fence = ""
    for number, line in enumerate(text.splitlines(), 1):
        match = FENCE.match(line)
        if match:
            code = match.group(1)
            if not fence:
                fence = code
            elif code.startswith(fence):
                fence = ""
            continue
        if fence:
            continue
        if m := HEADING.match(line):
            heading = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", m.group(1)).lower()
            base = re.sub(r"[^\w -]", "", heading).replace(" ", "-")
            slug = base
            index = 0
            while slug in anchors:
                index += 1
                slug = f"{base}-{index}"
            anchors.add(slug)
        for hit in LINK.finditer(CODE.sub("", line)):
            target = hit.group(1) or hit.group(2)
            u = urlsplit(target)
            if not u.scheme and not u.netloc:
                links.append((number, target))
    return anchors, links


def audit(tracked: set[str], pages: dict[str, str]) -> tuple[int, list[str]]:
    known = tracked | {str(d) for path in tracked for d in PurePosixPath(path).parents}
    docs = {path: parse(s) for path, s in pages.items()}
    errors = []
    count = 0
    for path, (_, links) in sorted(docs.items()):
        for line, target in links:
            count += 1
            url = urlsplit(target)
            raw = unquote(url.path)
            dest = posixpath.normpath(posixpath.join(posixpath.dirname(path), raw)) if raw else path
            anchor = unquote(url.fragment)
            if dest not in known:
                errors.append(f"{path}:{line}: missing path {target}")
            elif anchor and dest in docs and anchor not in docs[dest][0]:
                errors.append(f"{path}:{line}: missing heading {target}")
    return count, errors


def main() -> None:
    result = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode("utf8")
    tracked = {x for x in result.split("\0") if x}
    pages = {x: (ROOT / x).read_text(encoding="utf8") for x in tracked if x.lower().endswith(".md")}
    if not pages:
        raise SystemExit("No tracked documentation found")
    count, errors = audit(tracked, pages)
    print(f"{len(pages)} Markdown files | {count} relative links | {len(errors)} broken")
    if errors:
        raise SystemExit("\n".join(errors))


if __name__ == "__main__":
    main()
