from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest

from examples.make_demo import KEY, NOTE, PDF_KEY, REPORT, TITLE, make_pdf
from scholarvault.cli import main
from scholarvault.vault import Paper, Vault, WorkflowError, sha256
from scholarvault.zotero import LocalZotero


class PipelineTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.vault = Vault(self.root / "测试 vault")
        self.paper = Paper.create(KEY, PDF_KEY, TITLE)
        self.pdf = self.root / "test.pdf"
        make_pdf(self.pdf)
        self.note = self.draft("note.md", NOTE)
        self.report = self.draft("report.md", REPORT)

    def draft(self, name, body):
        path = self.root / name
        path.write_text(body, encoding="utf-8")
        return path

    def next(self, state):
        self.assertEqual(self.vault.status(KEY)["state"], state)

    def ready(self, reports=True):
        self.vault.init(reports)
        self.vault.archive(self.paper, self.pdf)
        self.vault.record(KEY, "note", self.note)

    def complete(self, reports=True):
        self.ready(reports)
        if reports:
            self.vault.record(KEY, "report", self.report)
        self.vault.decide(KEY, "no-change", "Synthetic paper adds no supporting claim.", None)
        return self.vault.finish(KEY)

    def test_cli_roundtrip_and_idempotency(self):
        metadata = self.draft("paper.json", json.dumps(dict(zotero_key=KEY, pdf_key=PDF_KEY, title=TITLE)))

        def cli(args, state, code=0):
            output = io.StringIO()
            with redirect_stdout(output):
                rc = main([*args, "--vault", str(self.vault.root)])
            result = json.loads(output.getvalue())
            self.assertEqual((result["state"], rc), (state, code), result)
            return result

        cli(["init"], "VAULT_READY")
        cli(["status", "--key", KEY], "FULLTEXT_DEFERRED")
        args = ["archive", "--paper", str(metadata), "--pdf", str(self.pdf)]
        self.assertEqual(cli(args, "FULLTEXT_READY")["pages_without_text"], [2])
        cli(args, "FULLTEXT_REUSED")
        cli(["finish", "--key", KEY], "NOTE_REQUIRED", 2)
        cli(["record", "--key", KEY, "--kind", "note", "--draft", str(self.note)], "NOTE_READY")
        cli(["finish", "--key", KEY], "REPORT_REQUIRED", 2)
        cli(["record", "--key", KEY, "--kind", "report", "--draft", str(self.report)], "REPORT_READY")
        cli(["decide", "--key", KEY, "--decision", "no-change", "--reason", "Synthetic example."], "KNOWLEDGE_RECORDED")
        completed = cli(["finish", "--key", KEY], "COMPLETE")
        event = self.vault.root / completed["event"]
        before = (event.read_bytes(), event.stat().st_mtime_ns)
        cli(["finish", "--key", KEY], "ALREADY_COMPLETE")
        self.assertEqual((event.read_bytes(), event.stat().st_mtime_ns), before)
        self.assertEqual(len(list(event.parent.glob("*.json"))), 1)

    def test_status_does_not_initialize(self):
        self.assertFalse(self.vault.root.exists())
        with self.assertRaisesRegex(WorkflowError, "init"):
            self.vault.status(KEY)
        self.assertFalse(self.vault.root.exists())

    def test_blank_pdf_leaves_no_archive(self):
        self.vault.init(True)
        make_pdf(self.pdf, blank=True)
        with self.assertRaisesRegex(WorkflowError, "No text layer"):
            self.vault.archive(self.paper, self.pdf)
        self.next("FULLTEXT_DEFERRED")

    def test_evidence_must_cite_nonempty_page_for_this_paper(self):
        self.vault.init(False)
        self.vault.archive(self.paper, self.pdf)
        for wrong_reference in (NOTE.replace("#Page 1", "#Page 2"), NOTE.replace(KEY, "OTHERKEY")):
            with self.assertRaisesRegex(WorkflowError, "Cite"):
                self.vault.record(KEY, "note", self.draft("invalid.md", wrong_reference))
        self.next("NOTE_REQUIRED")

    def test_report_must_follow_valid_note(self):
        self.vault.init(True)
        self.vault.archive(self.paper, self.pdf)
        with self.assertRaisesRegex(WorkflowError, "Missing Notes"):
            self.vault.record(KEY, "report", self.report)
        self.next("NOTE_REQUIRED")

    def test_note_edit_reports_diff_and_stales_dependents(self):
        completed = self.complete()
        path = self.vault.artifact(KEY, "note")
        self.assertEqual(self.vault.changes(KEY, "note")["state"], "NO_EDITS")
        old = path.read_bytes()
        edited = old + b"\nAdditional user observation.\n"
        path.write_bytes(edited)
        for _ in range(2):
            changes = self.vault.changes(KEY, "note")
            self.assertEqual(changes["state"], "EDITS_FOUND")
            self.assertIn("+Additional user observation.", changes["diff"])
        self.next("REPORT_REVIEW_REQUIRED")
        with self.assertRaisesRegex(WorkflowError, "preserved"):
            self.vault.record(KEY, "note", self.note)
        self.assertEqual(path.read_bytes(), edited)
        report = self.vault.artifact(KEY, "report")
        self.vault.record(KEY, "report", self.report, sha256(report.read_bytes()))
        self.next("KNOWLEDGE_REVIEW_REQUIRED")
        self.vault.decide(KEY, "no-change", "Rechecked the revised note.", None)
        updated = self.vault.finish(KEY)
        self.assertNotEqual(completed["event"], updated["event"])

    def test_replace_requires_current_hash_and_preserves_prior_artifact(self):
        self.ready()
        path = self.vault.artifact(KEY, "fulltext")
        old = path.read_bytes()
        make_pdf(self.pdf, "A different original does not validate the old note.")
        with self.assertRaisesRegex(WorkflowError, "changed"):
            self.vault.archive(self.paper, self.pdf)
        with self.assertRaisesRegex(WorkflowError, "preserved"):
            self.vault.archive(self.paper, self.pdf, "0" * 64)
        self.assertEqual(path.read_bytes(), old)
        self.vault.archive(self.paper, self.pdf, sha256(old))
        backup = self.vault.root / ".scholarvault" / "revisions" / (sha256(old) + ".md")
        self.assertEqual(backup.read_bytes(), old)
        self.next("NOTE_REVIEW_REQUIRED")

    def test_knowledge_updated_requires_source_and_tracks_page_revision(self):
        self.ready(reports=False)
        page = self.vault.root / "Knowledge" / "Buffer.md"
        page.parent.mkdir()
        page.write_text("No source link yet.\n", encoding="utf-8")
        with self.assertRaisesRegex(WorkflowError, "exact source note"):
            self.vault.decide(KEY, "updated", "Add one cited point.", "Knowledge/Buffer.md")
        page.write_text(f"References include [[Notes/{KEY}]].\n", encoding="utf-8")
        self.vault.decide(KEY, "updated", "Added a source.", "Knowledge/Buffer.md")
        self.next("READY_TO_FINALIZE")
        page.write_text(f"Revised claim. [[Notes/{KEY}]].\n", encoding="utf-8")
        self.next("KNOWLEDGE_REVIEW_REQUIRED")

    def test_paths_and_concurrent_writes(self):
        self.vault.init(False)
        with self.assertRaises(WorkflowError):
            self.vault.path("..", "outside.md")
        with self.vault.locked(KEY):
            with self.assertRaisesRegex(WorkflowError, "Another write"):
                self.vault.archive(self.paper, self.pdf)
        self.vault.archive(self.paper, self.pdf)
        self.next("NOTE_REQUIRED")

    def test_invalid_event_does_not_report_complete(self):
        result = self.complete(reports=False)
        (self.vault.root / result["event"]).write_bytes(b"{}")
        self.next("EVENT_REVIEW_REQUIRED")

    def test_v2_hidden_fulltext_topic_subfolders_backup_replace_and_learn(self):
        v2 = Vault(self.root / "v2_vault")
        v2.init(False, hidden_fulltext=True, flexible_headings=True, topic_subfolders=True)
        res = v2.archive(self.paper, self.pdf)
        self.assertEqual(res["state"], "FULLTEXT_READY")
        self.assertTrue((v2.root / ".scholarvault" / "fulltext" / f"{KEY}.md").is_file())
        self.assertFalse((v2.root / "Fulltext").exists())

        v2_draft = self.draft(
            "v2_note.md",
            f"# 2024 - Demo Note\n\n## Core Mechanism\n\nEvidence from [PDF p.1](zotero://open-pdf/library/items/{PDF_KEY}?page=1).\n",
        )
        rec = v2.record(KEY, "note", v2_draft, topic="Systems", slug="2024 - Demo Note")
        self.assertEqual(rec["state"], "NOTE_READY")
        self.assertEqual(rec["path"], "Notes/Systems/2024 - Demo Note.md")

        # User edits the note -> learn detects deletions & additions -> backup_replace succeeds
        note_file = v2.root / rec["path"]
        note_file.write_text(note_file.read_text(encoding="utf-8") + "\n## Follow-up\nAdded note.\n", encoding="utf-8")
        learned = v2.learn()
        self.assertEqual(learned["state"], "EDITS_LEARNED")
        self.assertEqual(learned["edited_count"], 1)
        self.assertIn("## Follow-up", learned["items"][0]["additions"])

        v2_draft2 = self.draft(
            "v2_note2.md",
            f"# 2024 - Demo Note v2\n\n## Core Mechanism\n\nUpdated citation [PDF p.1](zotero://open-pdf/library/items/{PDF_KEY}?page=1).\n",
        )
        rec2 = v2.record(KEY, "note", v2_draft2, topic="Systems", slug="2024 - Demo Note", backup_replace=True)
        self.assertEqual(rec2["state"], "NOTE_READY")

        kp = v2.root / "Knowledge" / "Systems.md"
        kp.parent.mkdir(parents=True, exist_ok=True)
        kp.write_text("Linked [[Notes/Systems/2024 - Demo Note]].\n", encoding="utf-8")
        v2.decide(KEY, "updated", "Linked topic-subfolder note.", "Knowledge/Systems.md")
        fin = v2.finish(KEY)
        self.assertEqual(fin["state"], "COMPLETE")


class ZoteroContractTests(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.pdf = Path(self.scratch.name) / "原始 paper.pdf"
        make_pdf(self.pdf)
        self.requests = []
        self.children = [self.attached(PDF_KEY)]
        self.deny = False
        context = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                context.requests.append(self.path)
                root = "/api/users/0/items/"
                response = b""
                result = 200
                if context.deny:
                    result = 403
                elif self.path == root + KEY:
                    response = json.dumps({"data": {"key": KEY, "itemType": "journalArticle", "title": TITLE}}).encode()
                elif self.path == root + KEY + "/children":
                    response = json.dumps(context.children).encode()
                elif self.path == root + PDF_KEY + "/file/view/url":
                    response = context.pdf.as_uri().encode()
                else:
                    result = 404
                self.send_response(result)
                self.end_headers()
                self.wfile.write(response)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.client = LocalZotero(f"http://127.0.0.1:{server.server_port}")

    @staticmethod
    def attached(pdf_key):
        return {"data": {"parentItem": KEY, "key": pdf_key, "itemType": "attachment", "contentType": "application/pdf"}}

    def test_read_only_request_path_and_pdf_filename(self):
        target = Vault(Path(self.scratch.name) / "vault")
        target.init(True)
        paper = self.client.resolve(KEY, None)
        self.assertEqual(paper.origin, "zotero")
        self.assertEqual(self.client.pdf_path(paper.pdf_key), self.pdf)
        result = target.archive(paper, self.client.pdf_path(paper.pdf_key))
        self.assertEqual(result["state"], "FULLTEXT_READY")
        self.assertTrue(all(request.startswith("/api/users/0/items/") for request in self.requests))

    def test_multiple_attachments_requires_selection(self):
        self.children.append(self.attached("DEMO0003"))
        with self.assertRaises(WorkflowError) as err:
            self.client.resolve(KEY, None)
        self.assertEqual(err.exception.state, "PDF_SELECTION_REQUIRED")
        self.assertEqual(self.client.resolve(KEY, PDF_KEY).pdf_key, PDF_KEY)
        with self.assertRaisesRegex(WorkflowError, "not attached"):
            self.client.resolve(KEY, "DEMO0004")

    def test_auto_selects_original_when_translated_pdf_coexists(self):
        self.children[0]["data"]["filename"] = "Smith - 2024 - Paper.pdf"
        translated = self.attached("DEMO0003")
        translated["data"]["filename"] = "Smith - 2024 - Paper.no_watermark.zh-CN.dual.pdf"
        self.children.append(translated)
        paper = self.client.resolve(KEY, None)
        self.assertEqual(paper.pdf_key, PDF_KEY)

    def test_local_api_disabled_and_non_loopback_url(self):
        self.deny = True
        with self.assertRaisesRegex(WorkflowError, "Enable local API"):
            self.client.resolve(KEY, None)
        with self.assertRaisesRegex(WorkflowError, "loopback"):
            LocalZotero("http://example.test")


if __name__ == "__main__":
    unittest.main()
