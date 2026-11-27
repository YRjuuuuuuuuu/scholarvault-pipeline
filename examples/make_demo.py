"""Build a disposable PDF and draft set with entirely fictitious content."""

import argparse
import json
from pathlib import Path

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject


KEY = "DEMO0001"
PDF_KEY = "DEMO0002"
TITLE = "Synthetic streaming control example"
EVIDENCE = f"[[Fulltext/{KEY}#Page 1]]"
NOTE = f"""## Summary

A toy streaming example defines a buffer threshold. The material is synthetic.

## Research question

How does one threshold change the action at low buffer?

## Method

The example maps a buffer below three seconds to a lower rate.

## Evidence

The example states its threshold on PDF page 1. {EVIDENCE}

## Limitations

The synthetic example contains no measured performance plots."""
REPORT = f"""## Takeaways

The threshold is an input to one decision rule.

## Walkthrough

Read the rule on PDF page 1 and test the action with two buffer values. {EVIDENCE}

## Next steps

Separate a measured result from a statement about the example."""


def make_pdf(path: Path, text: str = "Toy rule: lower the rate below three seconds of buffer.", *, blank=False):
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
    target = parser.parse_args().target
    target.mkdir(parents=True, exist_ok=False)
    make_pdf(target / "example.pdf")
    paper = {"zotero_key": KEY, "pdf_key": PDF_KEY, "title": TITLE}
    (target / "paper.json").write_text(json.dumps(paper, indent=2) + "\n", encoding="utf-8")
    (target / "note.md").write_text(NOTE + "\n", encoding="utf-8")
    (target / "report.md").write_text(REPORT + "\n", encoding="utf-8")
    print(f"Synthetic inputs written to {target}")


if __name__ == "__main__":
    main()
