"""Build both printable papers. Compare content across platforms without relying on zlib."""

import argparse
import io
from pathlib import Path

from pypdf import PdfReader

from . import executive, technical
from .layout import BASE, ROOT


def inspect(data: bytes) -> list[tuple]:
    reader = PdfReader(io.BytesIO(data), strict=True)
    pages = []
    for page in reader.pages:
        links = [a.get_object() for a in page.get("/Annots", [])]
        urls = [str(link["/A"]["/URI"]) for link in links]
        if not urls or not all(s.startswith(BASE) for s in urls):
            raise ValueError("Page has missing or invalid citations")
        if not all((ROOT / s.removeprefix(BASE)).is_file() for s in urls):
            raise FileNotFoundError(urls)
        pages.append((page.extract_text(), urls, page.get_contents().get_data()))
    if len(reader.outline) != len(pages):
        raise ValueError("Every page needs one navigation bookmark")
    return pages


def build(folder: Path, verify: bool) -> None:
    if not verify:
        folder.mkdir(exist_ok=True, parents=True)
    for maker, expected in ((executive, 5), (technical, 12)):
        paper = maker.brief()
        data, markdown = paper.finish()
        pages = inspect(data)
        if len(pages) != expected or any(len(s) < 300 for s, _, _ in pages):
            raise ValueError(f"Unexpected content for {paper.kind}")
        pdf = folder / f"GeoMind-{paper.kind}.pdf"
        companion = pdf.with_suffix(".md")
        if verify:
            if (
                companion.read_text(encoding="utf8") != markdown
                or inspect(pdf.read_bytes()) != pages
            ):
                raise ValueError(
                    f"Published evidence differs for {paper.kind}. Regenerate and review."
                )
        else:
            pdf.write_bytes(data)
            companion.write_text(markdown, encoding="utf8", newline="\n")
        print(
            f"{paper.kind} | {len(pages)} pages | {sum(len(u) for _, u, _ in pages)} evidence links"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=ROOT / "docs" / "reports")
    parser.add_argument(
        "--verify", action="store_true", help="Rebuild in memory and compare to checked-in copies."
    )
    args = parser.parse_args()
    build(args.folder, args.verify)
