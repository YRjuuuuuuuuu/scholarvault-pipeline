"""Command-line entry point for ScholarVault Pipeline."""

import argparse
import json
from pathlib import Path

from .vault import Paper, Vault, WorkflowError, item_key
from .zotero import LocalZotero


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="scholarvault", description="Archive and validate a specified research paper.")
    commands = root.add_subparsers(dest="command", required=True)

    def add(name, help_text, *, key=True):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--vault", required=True, type=Path, help="Path to the target vault")
        if key:
            command.add_argument("--key", required=True, help="Zotero parent item key")
        return command

    init_cmd = add("init", "Initialize an empty ScholarVault layout", key=False)
    init_cmd.add_argument("--no-report", action="store_true")
    init_cmd.add_argument("--v2", action="store_true", help="Initialize with v2 defaults (hidden fulltext, flexible headings, topic subfolders)")
    add("status", "Inspect the next required stage without writing")
    live = add("ingest", "Read one Zotero item and archive its local PDF")
    live.add_argument("--zotero-url", default="http://127.0.0.1:23119")
    live.add_argument("--pdf-key", help="Select the original if multiple attachments exist")
    live.add_argument("--replace", metavar="SHA256")
    local = add("archive", "Archive a user-supplied PDF and JSON metadata", key=False)
    local.add_argument("--paper", type=Path, required=True)
    local.add_argument("--pdf", type=Path, required=True)
    local.add_argument("--replace", metavar="SHA256")
    record = add("record", "Validate and save a body-only Markdown note or report")
    record.add_argument("--kind", choices=("note", "report"), required=True)
    record.add_argument("--draft", type=Path, required=True)
    record.add_argument("--topic", help="Subfolder inside Notes/ (e.g. Systems)")
    record.add_argument("--slug", help="Custom Obsidian-friendly filename inside Notes/")
    record.add_argument("--replace", metavar="SHA256", help="Digest of the artifact you reviewed and intend to replace")
    record.add_argument("--backup-replace", action="store_true", help="Snapshot existing artifact into revisions/ and replace without passing hash")
    changes = add("changes", "Compare a saved artifact with its generated baseline")
    changes.add_argument("--kind", choices=("note", "report"), required=True)
    visuals = add("extract-visuals", "Render PDF pages or cropped figure regions as PNGs under _assets/<KEY>/")
    visuals.add_argument("--pages", required=True, help="Comma-separated 1-based page numbers, e.g. 1,4,6")
    visuals.add_argument("--dpi", type=int, default=180)
    visuals.add_argument("--crop", help="Optional normalized crop box x0,y0,x1,y1 in [0,1]")
    visuals.add_argument("--pdf", type=Path, help="Optional local PDF path instead of Zotero Local API lookup")
    visuals.add_argument("--zotero-url", default="http://127.0.0.1:23119")
    visuals.add_argument("--pdf-key", help="Select attachment key if multiple exist")
    add("learn", "Scan tracked notes/reports against generated baselines for user edits", key=False)
    decide = add("decide", "Record a reviewed cross-paper knowledge decision")
    decide.add_argument("--decision", choices=("updated", "no-change"), required=True)
    decide.add_argument("--reason", required=True)
    decide.add_argument("--page", metavar="Knowledge/PAGE.md")
    add("finish", "Validate the complete chain and write a deduplicated event")
    return root


def manual_paper(path: Path) -> Paper:
    try:
        data = json.loads(path.read_bytes())
        return Paper.create(data["zotero_key"], data["pdf_key"], data["title"], data.get("doi", ""))
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise WorkflowError("INVALID_INPUT", "Provide a JSON paper with zotero_key, pdf_key, and title.") from exc


def run(args) -> dict:
    vault = Vault(args.vault)
    command = args.command
    if command == "init":
        if args.v2:
            return vault.init(False, hidden_fulltext=True, flexible_headings=True, topic_subfolders=True)
        return vault.init(not args.no_report)
    vault.reports()
    if command == "archive":
        return vault.archive(manual_paper(args.paper), args.pdf, args.replace)
    if command == "learn":
        return vault.learn()

    key = item_key(args.key)
    if command == "status":
        return vault.status(key)
    if command == "ingest":
        client = LocalZotero(args.zotero_url)
        paper = client.resolve(key, args.pdf_key)
        return vault.archive(paper, client.pdf_path(paper.pdf_key), args.replace)
    if command == "record":
        return vault.record(
            key,
            args.kind,
            args.draft,
            args.replace,
            topic=args.topic,
            slug=args.slug,
            backup_replace=args.backup_replace,
        )
    if command == "changes":
        return vault.changes(key, args.kind)
    if command == "extract-visuals":
        pages = [int(p.strip()) for p in args.pages.split(",") if p.strip()]
        crop = None
        if args.crop:
            vals = [float(v.strip()) for v in args.crop.split(",")]
            if len(vals) != 4:
                raise WorkflowError("INVALID_INPUT", "--crop must have 4 comma-separated floats x0,y0,x1,y1.")
            crop = (vals[0], vals[1], vals[2], vals[3])
        if args.pdf:
            pdf_path = args.pdf
        else:
            client = LocalZotero(args.zotero_url)
            paper = client.resolve(key, args.pdf_key)
            pdf_path = client.pdf_path(paper.pdf_key)
        return vault.extract_visuals(pdf_path, key, pages, dpi=args.dpi, crop=crop)
    if command == "decide":
        return vault.decide(key, args.decision, args.reason, args.page)
    return vault.finish(key)


def main(argv=None) -> int:
    args = parser().parse_args(argv)
    try:
        result = run(args)
    except WorkflowError as exc:
        print(json.dumps(exc.result(), ensure_ascii=True, indent=2))
        return 2
    except (OSError, UnicodeError) as exc:
        print(json.dumps({"state": "IO_FAILED", "message": str(exc)}, ensure_ascii=True, indent=2))
        return 2
    print(json.dumps(result, ensure_ascii=True, indent=2))
    if args.command == "finish" and result["state"] not in ("COMPLETE", "ALREADY_COMPLETE"):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
