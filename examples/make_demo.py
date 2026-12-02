"""Build a disposable synthetic PDF and draft set for offline testing."""

import argparse
import json
from pathlib import Path

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject


KEY = "DEMO0001"
PDF_KEY = "DEMO0002"
TITLE = "Synthetic Cache Eviction Study"
EVIDENCE = f"[[Fulltext/{KEY}#Page 1]]"
ZOTERO_EVIDENCE = f"[PDF p.1](zotero://open-pdf/library/items/{PDF_KEY}?page=1)"

NOTE = f"""## Summary

A synthetic caching example defines an occupancy threshold. The material is fictitious.

## Research question

How does an occupancy threshold change eviction behavior under bursty reads?

## Method

The example evicts cold blocks once cache occupancy exceeds eighty percent.

## Evidence

The example states its threshold on PDF page 1. {EVIDENCE}

## Limitations

The synthetic example contains no measured latency plots."""

REPORT = f"""## Takeaways

The threshold controls when cold entries are evicted.

## Walkthrough

Read the rule on PDF page 1 and evaluate two occupancy states. {EVIDENCE}

## Next steps

Separate synthetic walkthrough calculations from empirical measurements."""

NOTE_V2 = f"""# Synthetic Cache Eviction Study (DEMO0001)

- **Links**: [Zotero Item](zotero://select/library/items/{KEY}) · {ZOTERO_EVIDENCE}
- **Takeaway**: Evicting cold entries above an 80% occupancy watermark bounds tail latency without scanning the full table.

## Core Mechanism

Once buffer occupancy exceeds 80%, the controller scans the cold tail and drops unreferenced entries first ({ZOTERO_EVIDENCE}).

## Limitations

Synthetic demonstration only; no production workload trace is included.
"""


def make_pdf(path: Path, text: str = "Synthetic rule: evict cold blocks above eighty percent occupancy.", *, blank=False):
    writer = PdfWriter()
    page = writer.add_blank_page(300, 300)
    if not blank:
        font = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})
        })
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 10 Tf 10 240 Td ({escaped}) Tj ET".encode("ascii"))
        page.replace_contents(stream)
    writer.add_blank_page(300, 300)
    writer.write(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path, help="New directory for generated examples")
    parser.add_argument("--v2", action="store_true", help="Also emit a v2 body-only unified note draft (note_v2.md)")
    args = parser.parse_args()
    target = args.target
    target.mkdir(parents=True, exist_ok=False)
    make_pdf(target / "example.pdf")
    paper = {"zotero_key": KEY, "pdf_key": PDF_KEY, "title": TITLE}
    (target / "paper.json").write_text(json.dumps(paper, indent=2) + "\n", encoding="utf-8")
    (target / "note.md").write_text(NOTE + "\n", encoding="utf-8")
    (target / "report.md").write_text(REPORT + "\n", encoding="utf-8")
    if args.v2:
        (target / "note_v2.md").write_text(NOTE_V2, encoding="utf-8")
    print(f"Synthetic inputs written to {target}")


if __name__ == "__main__":
    main()
