"""Filesystem state, evidence checks, and resumable writes for one vault."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from difflib import unified_diff
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import tempfile

from pypdf import PdfReader
from pypdf.errors import PyPdfError


KEY = re.compile(r"[A-Za-z0-9]{8}")
HEADINGS = {
    "note": ("Summary", "Research question", "Method", "Evidence", "Limitations"),
    "report": ("Takeaways", "Walkthrough", "Next steps"),
}
FOLDERS = {"fulltext": "Fulltext", "note": "Notes", "report": "Reports"}
SCHEMA = 1


class WorkflowError(Exception):
    def __init__(self, state: str, message: str, **details):
        super().__init__(message)
        self.state = state
        self.details = details

    def result(self) -> dict:
        return {"state": self.state, "message": str(self), **self.details}


def item_key(value: str) -> str:
    if not isinstance(value, str) or KEY.fullmatch(value) is None:
        raise WorkflowError("INVALID_INPUT", "An item key must contain eight letters or digits.")
    return value.upper()


def sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def json_bytes(value: dict) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def document(meta: dict, body: str) -> bytes:
    # JSON scalars and arrays in a YAML mapping are readable by Obsidian.
    fields = "\n".join(f"{key}: {json.dumps(value, ensure_ascii=False)}" for key, value in meta.items())
    return f"---\n{fields}\n---\n\n{body.strip()}\n".encode("utf-8")


def unpack(raw: bytes) -> tuple[dict, str]:
    try:
        lines = raw.decode("utf-8").splitlines(keepends=True)
        if not lines or lines[0].strip() != "---":
            raise ValueError
        meta = {}
        for index, line in enumerate(lines[1:], start=1):
            if line.strip() == "---":
                return meta, "".join(lines[index + 1:]).strip()
            key, _, value = line.partition(":")
            if not key or key in meta:
                raise ValueError
            meta[key] = json.loads(value)
    except (UnicodeError, ValueError) as exc:
        raise WorkflowError("INVALID_ARTIFACT", "Could not read ScholarVault frontmatter.") from exc
    raise WorkflowError("INVALID_ARTIFACT", "Missing closing frontmatter delimiter.")


def atomic_write(path: Path, value: bytes, *, replace: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(value)
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            handle.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        if replace:
            os.replace(temp, path)
        else:
            # An atomic create-only publish. A parallel creator cannot be overwritten.
            os.link(temp, path)
    finally:
        temp.unlink(missing_ok=True)


@dataclass(frozen=True)
class Paper:
    zotero_key: str
    pdf_key: str
    title: str
    doi: str
    origin: str

    @classmethod
    def create(cls, key, pdf_key, title, doi="", origin="manual"):
        key, pdf_key = item_key(key), item_key(pdf_key)
        if key == pdf_key or not isinstance(title, str) or not title.strip() or not isinstance(doi, str):
            raise WorkflowError("INVALID_INPUT", "Provide distinct parent/PDF keys, a title, and an optional DOI.")
        if origin not in ("manual", "zotero"):
            raise WorkflowError("INVALID_INPUT", "Unrecognized paper origin.")
        return cls(key, pdf_key, title.strip(), doi.strip(), origin)


class Vault:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def path(self, *parts: str) -> Path:
        path = self.root.joinpath(*parts)
        if not path.is_relative_to(self.root) or path.resolve() != path:
            raise WorkflowError("INVALID_PATH", "Vault paths must remain inside the vault without symlinks.")
        return path

    @property
    def config(self) -> Path:
        return self.path(".scholarvault", "config.json")

    def _cfg(self) -> dict:
        if not self.config.is_file():
            raise WorkflowError("VAULT_NOT_INITIALIZED", "Run scholarvault init --vault PATH.")
        try:
            config = json.loads(self.config.read_bytes())
        except (ValueError, UnicodeError) as exc:
            raise WorkflowError("INVALID_CONFIG", "Config is not valid JSON.") from exc
        if (not isinstance(config, dict) or config.get("schema") != SCHEMA
                or type(config.get("personal_report")) is not bool):
            raise WorkflowError("INVALID_CONFIG", "Expected schema 1 with a boolean personal_report field.")
        return {
            "personal_report": config["personal_report"],
            "hidden_fulltext": bool(config.get("hidden_fulltext", False)),
            "flexible_headings": bool(config.get("flexible_headings", False)),
            "topic_subfolders": bool(config.get("topic_subfolders", False)),
        }

    def init(
        self,
        reports: bool,
        *,
        hidden_fulltext: bool = False,
        flexible_headings: bool = False,
        topic_subfolders: bool = False,
    ) -> dict:
        if not self.config.exists():
            payload = {"schema": SCHEMA, "personal_report": reports}
            if hidden_fulltext or flexible_headings or topic_subfolders:
                payload.update({
                    "hidden_fulltext": hidden_fulltext,
                    "flexible_headings": flexible_headings,
                    "topic_subfolders": topic_subfolders,
                })
            try:
                atomic_write(self.config, json_bytes(payload))
            except FileExistsError:
                pass
        return {"state": "VAULT_READY", "personal_report": self.reports()}

    def reports(self) -> bool:
        return self._cfg()["personal_report"]

    @contextmanager
    def locked(self, key: str):
        self.reports()
        lock = self.path(".scholarvault", "locks", f"{item_key(key)}.lock")
        lock.parent.mkdir(parents=True, exist_ok=True)
        try:
            with lock.open("x", encoding="ascii") as handle:
                handle.write(f"{os.getpid()}\n")
        except FileExistsError as exc:
            raise WorkflowError("LOCKED", "Another write is in progress. Check the recorded PID before clearing an abandoned lock.") from exc
        try:
            yield
        finally:
            lock.unlink()

    def _find_note_by_key(self, key: str) -> Path | None:
        key = item_key(key)
        canonical = self.path("Notes", f"{key}.md")
        if canonical.is_file():
            return canonical
        notes_dir = self.root / "Notes"
        if not notes_dir.is_dir():
            return None
        for candidate in sorted(notes_dir.rglob("*.md")):
            if candidate.resolve() != candidate or not candidate.is_relative_to(self.root):
                continue
            try:
                meta, _ = unpack(candidate.read_bytes())
            except WorkflowError:
                continue
            if meta.get("kind") == "note" and meta.get("zotero_key") == key:
                return candidate
        return None

    def artifact(self, key: str, kind: str, *, topic: str | None = None, slug: str | None = None) -> Path:
        key = item_key(key)
        if kind == "fulltext":
            if self._cfg()["hidden_fulltext"]:
                return self.path(".scholarvault", "fulltext", f"{key}.md")
            return self.path(FOLDERS[kind], f"{key}.md")
        if kind == "note":
            if topic is not None or slug is not None:
                parts = ["Notes"]
                if topic:
                    pure_topic = PurePosixPath(topic.replace("\\", "/").strip("/"))
                    if pure_topic.is_absolute() or ".." in pure_topic.parts or not pure_topic.parts:
                        raise WorkflowError("INVALID_PATH", "Topic must be a relative subfolder inside Notes/.")
                    parts.extend(pure_topic.parts)
                filename = (slug or key).strip()
                if not filename.lower().endswith(".md"):
                    filename += ".md"
                if "/" in filename or "\\" in filename or filename in (".", "..") or ":" in filename:
                    raise WorkflowError("INVALID_PATH", "Slug must be a single filename.")
                parts.append(filename)
                return self.path(*parts)
            existing = self._find_note_by_key(key)
            if existing is not None:
                return existing
        return self.path(FOLDERS[kind], f"{key}.md")

    def _replaceable(self, path: Path, replace: str | None) -> bytes | None:
        if not path.exists():
            if replace is not None:
                raise WorkflowError("ARTIFACT_CHANGED", "The artifact no longer exists.")
            return None
        current = path.read_bytes()
        digest = sha256(current)
        if digest != replace:
            raise WorkflowError("ARTIFACT_CHANGED", "Existing artifact was preserved. Review it before replacing.", sha256=digest)
        return current

    def _snapshot(self, folder: str, raw: bytes) -> str:
        digest = sha256(raw)
        path = self.path(".scholarvault", folder, f"{digest}.md")
        if not path.exists():
            try:
                atomic_write(path, raw)
            except FileExistsError:
                pass
        if path.read_bytes() != raw:
            raise WorkflowError("INVALID_ARTIFACT", "A content-addressed snapshot does not match its digest.")
        return digest

    def _publish(self, path: Path, new: bytes, previous: bytes | None) -> None:
        if previous is not None:
            self._snapshot("revisions", previous)
            self._replaceable(path, sha256(previous))
        atomic_write(path, new, replace=previous is not None)

    def archive(self, paper: Paper, pdf: Path, replace: str | None = None) -> dict:
        key = paper.zotero_key
        with self.locked(key):
            path = self.artifact(key, "fulltext")
            try:
                original = pdf.read_bytes()
            except OSError as exc:
                raise WorkflowError("FULLTEXT_DEFERRED", "The selected local PDF cannot be read.") from exc
            pdf_hash = sha256(original)
            if path.exists():
                current = path.read_bytes()
                try:
                    existing = self._fulltext(key, current)
                except WorkflowError:
                    if replace is None:
                        raise WorkflowError("FULLTEXT_REVIEW_REQUIRED", "Review the existing archive before replacing.", sha256=sha256(current))
                else:
                    if (existing.get("pdf_key"), existing.get("pdf_sha256"), existing.get("origin")) == (
                        paper.pdf_key, pdf_hash, paper.origin
                    ):
                        return {"state": "FULLTEXT_REUSED", "path": self.relative(path), "sha256": sha256(current)}
                    if replace is None:
                        raise WorkflowError("FULLTEXT_REVIEW_REQUIRED", "PDF identity or bytes changed. Archive was preserved.", sha256=sha256(current))
            previous = self._replaceable(path, replace)
            if b"%PDF-" not in original[:1024]:
                raise WorkflowError("FULLTEXT_DEFERRED", "The source does not have a PDF header.")
            try:
                reader = PdfReader(io.BytesIO(original))
                if reader.is_encrypted:
                    raise WorkflowError("FULLTEXT_DEFERRED", "Provide an authorized, unlocked PDF.")
                pages = [page.extract_text().strip() for page in reader.pages]
            except (PyPdfError, ValueError, KeyError, UnicodeError) as exc:
                raise WorkflowError("FULLTEXT_DEFERRED", "The PDF could not be extracted. Check the file in a PDF reader.") from exc
            readable = [n for n, content in enumerate(pages, 1) if content]
            if not readable:
                raise WorkflowError("FULLTEXT_DEFERRED", "No text layer was extracted. Supply a text-searchable PDF.")
            raw = document(
                {"kind": "fulltext", **asdict(paper), "pdf_sha256": pdf_hash,
                 "page_count": len(pages), "text_pages": readable},
                "\n\n".join(self._page_section(n, content) for n, content in enumerate(pages, 1)),
            )
            self._fulltext(key, raw)
            self._publish(path, raw, previous)
            return {"state": "FULLTEXT_READY", "path": self.relative(path),
                    "sha256": sha256(raw), "pages_without_text": sorted(set(range(1, len(pages) + 1)) - set(readable))}

    @staticmethod
    def _page_section(number: int, content: str) -> str:
        # Keep headings supplied by the PDF separate from archive page anchors.
        literal_text = "\n".join(f"    {line}" for line in content.splitlines())
        return f"## Page {number}\n\n{literal_text or '*No text extracted on this page.*'}"

    def _fulltext(self, key: str, raw: bytes) -> dict:
        meta, body = unpack(raw)
        try:
            paper = Paper.create(meta.get("zotero_key"), meta.get("pdf_key"), meta.get("title"), meta.get("doi"), meta.get("origin"))
        except WorkflowError as exc:
            raise WorkflowError("INVALID_ARTIFACT", "The archive identity is invalid.") from exc
        pages = meta.get("text_pages")
        count = meta.get("page_count")
        actual = re.findall(r"^## Page ([1-9][0-9]*)\r?$", body, re.M)
        if (meta.get("kind") != "fulltext" or paper.zotero_key != key
                or not isinstance(meta.get("pdf_sha256"), str) or not re.fullmatch(r"[a-f0-9]{64}", meta["pdf_sha256"])
                or type(count) is not int or count != len(actual) or count < 1
                or any(page != str(n) for n, page in enumerate(actual, 1))
                or not isinstance(pages, list) or not pages
                or any(type(n) is not int or not 1 <= n <= count for n in pages)
                or sorted(set(pages)) != pages):
            raise WorkflowError("INVALID_ARTIFACT", "The archive identity or page map is invalid.")
        return meta

    def relative(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def _load(self, key: str, kind: str) -> tuple[bytes, dict]:
        path = self.artifact(key, kind)
        if not path.is_file():
            state = "FULLTEXT_DEFERRED" if kind == "fulltext" else f"{kind.upper()}_REQUIRED"
            raise WorkflowError(state, f"Missing {self.relative(path)}.")
        raw = path.read_bytes()
        if kind == "fulltext":
            meta = self._fulltext(key, raw)
        else:
            meta, _ = unpack(raw)
        return raw, meta

    def _source(self, key: str, kind: str) -> tuple[bytes, dict, str | None]:
        fulltext, identity = self._load(key, "fulltext")
        if kind == "report":
            note, _ = self._authored(key, "note", fulltext, identity, None)
            return fulltext, identity, sha256(note)
        return fulltext, identity, None

    def _check_body(self, key: str, kind: str, body: str, identity: dict) -> None:
        body = body.replace("\r\n", "\n")
        if self._cfg()["flexible_headings"]:
            if not body.strip() or not re.search(r"^#{1,3}\s+\S+", body, re.M):
                raise WorkflowError("INVALID_DRAFT", "Provide a non-empty Markdown note with at least one heading.")
            fulltext_target = rf"\[\[Fulltext/{re.escape(key)}#Page ([1-9][0-9]*)(?:\|[^\]\n]+)?\]\]"
            fulltext_refs = re.findall(fulltext_target, body)
            all_ft_links = re.findall(r"\[\[(Fulltext/[^\]\r\n]+)\]\]", body)
            if len(all_ft_links) != len(fulltext_refs):
                raise WorkflowError("INVALID_DRAFT", "A Fulltext link targets an unrelated or invalid page.")
            if any(int(page) not in identity["text_pages"] for page in fulltext_refs):
                raise WorkflowError("INVALID_DRAFT", "Cite extracted text pages from this paper.")

            pdf_key = identity["pdf_key"]
            zotero_pdf_target = rf"zotero://open-pdf/library/items/{re.escape(pdf_key)}\?page=([1-9][0-9]*)"
            zotero_refs = re.findall(zotero_pdf_target, body)
            if any(not (1 <= int(page) <= identity["page_count"]) for page in zotero_refs):
                raise WorkflowError("INVALID_DRAFT", "Cite PDF page numbers within this paper's page range.")
            if not fulltext_refs and not zotero_refs:
                raise WorkflowError("INVALID_DRAFT", "Cite at least one verified page via zotero://open-pdf/...?page=N or [[Fulltext/...#Page N]].")

            # Verify local _assets embeds exist inside vault
            for match in re.findall(r"!\[\[([^\[\]\|\r\n]+?)(?:\|[^\]\r\n]+)?\]\]", body):
                target = match.strip().lstrip("/")
                if "_assets/" in target:
                    rel_part = target[target.index("_assets/"):]
                    asset_path = self.path(*PurePosixPath(rel_part).parts)
                    if not asset_path.is_file():
                        raise WorkflowError("INVALID_DRAFT", f"Missing embedded visual asset: {rel_part}")
            for match in re.findall(r"!\[[^\]]*\]\(([^)\r\n]+)\)", body):
                target = match.strip()
                if target.startswith("_assets/") or "/_assets/" in target or target.startswith("../_assets/"):
                    rel_part = target[target.index("_assets/"):]
                    asset_path = self.path(*PurePosixPath(rel_part).parts)
                    if not asset_path.is_file():
                        raise WorkflowError("INVALID_DRAFT", f"Missing embedded visual asset: {rel_part}")
            return

        headings = re.findall(r"^## ([^\r\n]+)$", body, re.M)
        if headings != list(HEADINGS[kind]):
            raise WorkflowError("INVALID_DRAFT", f"Use these H2 headings in order: {', '.join(HEADINGS[kind])}.")
        parts = re.split(r"^## [^\r\n]+$", body, flags=re.M)[1:]
        if any(not part.strip() for part in parts):
            raise WorkflowError("INVALID_DRAFT", "Fill in each required section.")
        # Require a verified page reference in the Evidence section itself.
        target = rf"\[\[Fulltext/{re.escape(key)}#Page ([1-9][0-9]*)(?:\|[^\]\n]+)?\]\]"
        all_refs = re.findall(target, body)
        if kind == "note" and not re.search(target, parts[HEADINGS[kind].index("Evidence")]):
            raise WorkflowError("INVALID_DRAFT", "Cite at least one archive page in Evidence.")
        if not all_refs or any(int(page) not in identity["text_pages"] for page in all_refs):
            raise WorkflowError("INVALID_DRAFT", "Cite extracted text pages from this paper.")
        evidence_links = re.findall(r"\[\[(Fulltext/[^\]\r\n]+)\]\]", body)
        if len(evidence_links) != len(all_refs):
            raise WorkflowError("INVALID_DRAFT", "A Fulltext link targets an unrelated or invalid page.")

    def _authored(self, key: str, kind: str, fulltext: bytes, identity: dict, note_digest: str | None) -> tuple[bytes, dict]:
        raw, meta = self._load(key, kind)
        if (meta.get("kind") != kind or meta.get("zotero_key") != key
                or meta.get("pdf_key") != identity["pdf_key"]):
            raise WorkflowError("INVALID_ARTIFACT", f"Invalid identity in the {kind}.")
        if meta.get("fulltext_sha256") != sha256(fulltext) or meta.get("note_sha256") != note_digest:
            raise WorkflowError(f"{kind.upper()}_REVIEW_REQUIRED", f"The {kind} references a previous source revision.", sha256=sha256(raw))
        _, body = unpack(raw)
        self._check_body(key, kind, body, identity)
        return raw, meta

    def record(
        self,
        key: str,
        kind: str,
        draft: Path,
        replace: str | None = None,
        *,
        topic: str | None = None,
        slug: str | None = None,
        backup_replace: bool = False,
    ) -> dict:
        with self.locked(key):
            fulltext, identity, note_digest = self._source(key, kind)
            try:
                body = draft.read_text(encoding="utf-8").strip()
            except (OSError, UnicodeError) as exc:
                raise WorkflowError("INVALID_DRAFT", "Provide a readable UTF-8 Markdown draft.") from exc
            if body.startswith("---"):
                raise WorkflowError("INVALID_DRAFT", "Pass a body-only draft. Metadata is generated by record.")
            self._check_body(key, kind, body, identity)
            path = self.artifact(key, kind, topic=topic, slug=slug)
            if path.exists():
                raw = path.read_bytes()
                try:
                    existing, _ = self._authored(key, kind, fulltext, identity, note_digest)
                    if unpack(existing)[1] == body:
                        return {"state": f"{kind.upper()}_REUSED", "path": self.relative(path), "sha256": sha256(raw)}
                except WorkflowError:
                    pass
                if backup_replace and replace is None:
                    replace = sha256(raw)
            previous = self._replaceable(path, replace)
            baseline = self._snapshot("baselines", body.encode("utf-8"))
            raw = document({
                "kind": kind, "zotero_key": key, "pdf_key": identity["pdf_key"], "title": identity["title"],
                "fulltext_sha256": sha256(fulltext), "note_sha256": note_digest, "baseline_sha256": baseline,
            }, body)
            self._publish(path, raw, previous)
            return {"state": f"{kind.upper()}_READY", "path": self.relative(path), "sha256": sha256(raw)}

    def changes(self, key: str, kind: str) -> dict:
        self.reports()
        raw, meta = self._load(key, kind)
        _, current = unpack(raw)
        digest = meta.get("baseline_sha256")
        if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise WorkflowError("BASELINE_MISSING", "No generated baseline is registered.")
        baseline = self.path(".scholarvault", "baselines", f"{digest}.md")
        if not baseline.is_file() or sha256(baseline.read_bytes()) != digest:
            raise WorkflowError("BASELINE_MISSING", "Baseline data is missing or damaged.")
        prior = baseline.read_text(encoding="utf-8")
        diff = list(unified_diff(prior.splitlines(), current.splitlines(), fromfile="generated", tofile="current", lineterm=""))
        return {"state": "EDITS_FOUND" if diff else "NO_EDITS", "diff": diff}

    def extract_visuals(
        self,
        pdf: Path,
        key: str,
        pages: list[int],
        dpi: int = 180,
        crop: tuple[float, float, float, float] | None = None,
    ) -> dict:
        self.reports()
        key = item_key(key)
        try:
            import pymupdf
        except ImportError as exc:
            raise WorkflowError("MISSING_DEPENDENCY", "Install PyMuPDF (pymupdf) to extract PDF visuals.") from exc
        if not pdf.is_file():
            raise WorkflowError("FULLTEXT_DEFERRED", "The selected local PDF cannot be read.")
        doc = pymupdf.open(str(pdf))
        try:
            rendered = []
            for pno in pages:
                if not 1 <= pno <= len(doc):
                    raise WorkflowError("INVALID_INPUT", f"Page {pno} is outside 1..{len(doc)}.")
                page = doc[pno - 1]
                clip = None
                if crop is not None:
                    r = page.rect
                    x0, y0, x1, y1 = crop
                    clip = pymupdf.Rect(
                        r.x0 + x0 * r.width,
                        r.y0 + y0 * r.height,
                        r.x0 + x1 * r.width,
                        r.y0 + y1 * r.height,
                    )
                pix = page.get_pixmap(dpi=dpi, clip=clip)
                suffix = f"-crop-{int(crop[0]*100)}_{int(crop[1]*100)}_{int(crop[2]*100)}_{int(crop[3]*100)}" if crop else ""
                out_path = self.path("_assets", key, f"page-{pno}{suffix}.png")
                out_path.parent.mkdir(parents=True, exist_ok=True)
                pix.save(str(out_path))
                rendered.append(self.relative(out_path))
        finally:
            doc.close()
        return {"state": "VISUALS_READY", "zotero_key": key, "files": rendered}

    def learn(self) -> dict:
        self.reports()
        candidates: list[Path] = []
        for folder in ("Notes", "Reports", "组会"):
            base = self.root / folder
            if base.is_dir():
                candidates.extend(sorted(base.rglob("*.md")))
        edited = []
        for path in candidates:
            if path.resolve() != path or not path.is_relative_to(self.root):
                continue
            try:
                meta, current = unpack(path.read_bytes())
            except WorkflowError:
                continue
            digest = meta.get("baseline_sha256")
            if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
                continue
            baseline = self.path(".scholarvault", "baselines", f"{digest}.md")
            if not baseline.is_file() or sha256(baseline.read_bytes()) != digest:
                continue
            prior = baseline.read_text(encoding="utf-8")
            if prior == current:
                continue
            diff = list(unified_diff(prior.splitlines(), current.splitlines(), fromfile="generated", tofile="current", lineterm=""))
            deletions = [ln[1:].strip() for ln in diff if ln.startswith("-") and not ln.startswith("---") and ln[1:].strip()]
            additions = [ln[1:].strip() for ln in diff if ln.startswith("+") and not ln.startswith("+++") and ln[1:].strip()]
            edited.append({
                "path": self.relative(path),
                "kind": meta.get("kind", "unknown"),
                "zotero_key": meta.get("zotero_key"),
                "deletions": deletions[:30],
                "additions": additions[:30],
                "diff": diff[:80],
            })
        return {
            "state": "EDITS_LEARNED" if edited else "NO_PENDING_EDITS",
            "edited_count": len(edited),
            "items": edited,
        }

    def _knowledge_page(self, key: str, name: str) -> tuple[str, str]:
        pure = PurePosixPath(name)
        if (pure.is_absolute() or ".." in pure.parts or not pure.parts or pure.parts[0] != "Knowledge"
                or pure.suffix.lower() != ".md" or "\\" in name or ":" in name):
            raise WorkflowError("INVALID_PATH", "Knowledge pages must be relative Markdown files under Knowledge/.")
        page = self.path(*pure.parts)
        if not page.is_file():
            raise WorkflowError("KNOWLEDGE_REVIEW_REQUIRED", "The specified Knowledge page does not exist.")
        data = page.read_bytes()
        text = data.decode("utf-8", errors="ignore")
        valid_links = {f"[[Notes/{key}]]"}
        note_path = self._find_note_by_key(key)
        if note_path is not None:
            rel_no_ext = self.relative(note_path)[:-3]
            valid_links.add(f"[[{rel_no_ext}]]")
            valid_links.add(f"[[{note_path.stem}]]")
        if not any(link in text for link in valid_links):
            raise WorkflowError("KNOWLEDGE_REVIEW_REQUIRED", "The Knowledge page must link to the exact source note.")
        return pure.as_posix(), sha256(data)

    def _decision_path(self, key: str) -> Path:
        return self.path(".scholarvault", "decisions", f"{item_key(key)}.json")

    def decide(self, key: str, action: str, reason: str, page: str | None) -> dict:
        with self.locked(key):
            fulltext, meta, _ = self._source(key, "note")
            note, _ = self._authored(key, "note", fulltext, meta, None)
            if action not in ("updated", "no-change") or not reason.strip() or (action == "updated") != bool(page):
                raise WorkflowError("INVALID_INPUT", "Give a reason and supply --page only for updated.")
            name, digest = self._knowledge_page(key, page) if page else (None, None)
            decision = {"decision": action, "reason": reason.strip(), "note_sha256": sha256(note),
                        "page": name, "page_sha256": digest}
            path = self._decision_path(key)
            raw = json_bytes(decision)
            if path.exists():
                if path.read_bytes() == raw:
                    return {"state": "KNOWLEDGE_UNCHANGED", "decision": action}
                self._snapshot("revisions", path.read_bytes())
                atomic_write(path, raw, replace=True)
            else:
                atomic_write(path, raw)
            return {"state": "KNOWLEDGE_RECORDED", "decision": action}

    def _decision(self, key: str, note_digest: str) -> tuple[bytes, dict]:
        path = self._decision_path(key)
        if not path.is_file():
            raise WorkflowError("KNOWLEDGE_REVIEW_REQUIRED", "Record a Knowledge decision for this note.")
        raw = path.read_bytes()
        try:
            decision = json.loads(raw)
            action = decision["decision"]
            if (action not in ("updated", "no-change") or decision["note_sha256"] != note_digest
                    or not isinstance(decision["reason"], str) or not decision["reason"].strip()):
                raise ValueError
            if action == "updated":
                _, digest = self._knowledge_page(key, decision["page"])
                if digest != decision["page_sha256"]:
                    raise ValueError
            elif decision["page"] is not None or decision["page_sha256"] is not None:
                raise ValueError
        except (ValueError, KeyError, TypeError) as exc:
            raise WorkflowError("KNOWLEDGE_REVIEW_REQUIRED", "The decision or its source changed. Review and record a new decision.") from exc
        return raw, decision

    def status(self, key: str) -> dict:
        key = item_key(key)
        reports = self.reports()
        state = {"zotero_key": key, "artifacts": {}, "personal_report": reports}
        artifacts = state["artifacts"]
        stage = "fulltext"
        try:
            fulltext, identity = self._load(key, "fulltext")
            artifacts[stage] = {"path": self.relative(self.artifact(key, stage)), "sha256": sha256(fulltext)}
            stage = "note"
            note, _ = self._authored(key, "note", fulltext, identity, None)
            artifacts[stage] = {"path": self.relative(self.artifact(key, stage)), "sha256": sha256(note)}
            if reports:
                stage = "report"
                report, _ = self._authored(key, "report", fulltext, identity, sha256(note))
                artifacts[stage] = {"path": self.relative(self.artifact(key, stage)), "sha256": sha256(report)}
            stage = "knowledge"
            raw, decision = self._decision(key, sha256(note))
            artifacts[stage] = {"sha256": sha256(raw), "decision": decision["decision"]}
        except WorkflowError as exc:
            result = {**state, **exc.result(), "stage": stage}
            if stage in FOLDERS:
                artifact = self.artifact(key, stage)
                if artifact.is_file():
                    result["path"] = self.relative(artifact)
                    result["sha256"] = sha256(artifact.read_bytes())
            return result
        fingerprint = sha256(json_bytes(artifacts))
        event = self.path(".scholarvault", "events", f"{key}-{fingerprint}.json")
        if event.is_file():
            try:
                recorded = json.loads(event.read_bytes())
                if not isinstance(recorded, dict) or any(
                    recorded.get(field) != value for field, value in (
                        ("state", "COMPLETE"), ("zotero_key", key),
                        ("artifacts", artifacts), ("fingerprint", fingerprint),
                    )
                ):
                    raise ValueError
            except (ValueError, UnicodeError):
                return {**state, "state": "EVENT_REVIEW_REQUIRED", "event": self.relative(event)}
        return {**state, "state": "ALREADY_COMPLETE" if event.is_file() else "READY_TO_FINALIZE",
                "event": self.relative(event), "fingerprint": fingerprint}

    def finish(self, key: str) -> dict:
        with self.locked(key):
            status = self.status(key)
            if status["state"] != "READY_TO_FINALIZE":
                return status
            event = self.path(*PurePosixPath(status["event"]).parts)
            record = {**status, "state": "COMPLETE", "completed_at": datetime.now(timezone.utc).isoformat()}
            atomic_write(event, json_bytes(record))
            return record
