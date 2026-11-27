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

    add("init", "Initialize an empty ScholarVault layout", key=False).add_argument("--no-report", action="store_true")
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
    record.add_argument("--replace", metavar="SHA256", help="Digest of the artifact you reviewed and intend to replace")
    changes = add("changes", "Compare a saved artifact with its generated baseline")
    changes.add_argument("--kind", choices=("note", "report"), required=True)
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
        return vault.init(not args.no_report)
    vault.reports()
    if command == "archive":
        return vault.archive(manual_paper(args.paper), args.pdf, args.replace)

    key = item_key(args.key)
    if command == "status":
        return vault.status(key)
    if command == "ingest":
        client = LocalZotero(args.zotero_url)
        paper = client.resolve(key, args.pdf_key)
        return vault.archive(paper, client.pdf_path(paper.pdf_key), args.replace)
    if command == "record":
        return vault.record(key, args.kind, args.draft, args.replace)
    if command == "changes":
        return vault.changes(key, args.kind)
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
