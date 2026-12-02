"""Read specified items through Zotero's loopback REST API."""

import ipaddress
import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener, url2pathname

from .vault import Paper, WorkflowError, item_key


class NoRedirect(HTTPRedirectHandler):
    """Do not follow a redirect away from the selected Zotero endpoint."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class LocalZotero:
    def __init__(self, base_url: str = "http://127.0.0.1:23119"):
        try:
            parsed = urlsplit(base_url)
            host = parsed.hostname
            if (parsed.scheme != "http" or not host or parsed.username is not None
                    or parsed.password is not None or parsed.path not in ("", "/")
                    or parsed.query or parsed.fragment):
                raise ValueError
            if host != "localhost" and not ipaddress.ip_address(host).is_loopback:
                raise ValueError
            # Normalize localhost to prevent DNS or proxy configuration redirecting local reads.
            address = "127.0.0.1" if host == "localhost" else host
            netloc = f"[{address}]" if ":" in address else address
            port = parsed.port or 80
        except ValueError as exc:
            raise WorkflowError("INVALID_INPUT", "Use an HTTP loopback Zotero URL.") from exc
        self.base = f"http://{netloc}:{port}/api/users/0/items"
        self.opener = build_opener(ProxyHandler({}), NoRedirect())

    def _get(self, endpoint: str, accept: str = "application/json") -> bytes:
        request = Request(
            f"{self.base}/{endpoint}",
            headers={"Accept": accept, "Zotero-API-Version": "3"},
        )
        try:
            with self.opener.open(request, timeout=8) as response:
                return response.read()
        except HTTPError as exc:
            if exc.code == 403:
                raise WorkflowError("ZOTERO_UNAVAILABLE", "Enable local API access in Zotero Settings → Advanced.") from exc
            if exc.code == 404 and endpoint.endswith("/file/view/url"):
                raise WorkflowError("FULLTEXT_DEFERRED", "The selected attachment file is not available locally.") from exc
            if exc.code == 404:
                raise WorkflowError("IDENTITY_NOT_FOUND", "The specified Zotero item was not found.") from exc
            raise WorkflowError("ZOTERO_UNAVAILABLE", f"Zotero returned HTTP {exc.code}.") from exc
        except (URLError, TimeoutError) as exc:
            raise WorkflowError("ZOTERO_UNAVAILABLE", "Start Zotero Desktop and check local API access.") from exc

    def _json(self, endpoint: str):
        try:
            return json.loads(self._get(endpoint))
        except (ValueError, UnicodeError) as exc:
            raise WorkflowError("ZOTERO_UNAVAILABLE", "The local API returned invalid JSON.") from exc

    @staticmethod
    def _data(response: dict) -> dict:
        if isinstance(response, dict) and isinstance(response.get("data"), dict):
            return response["data"]
        raise WorkflowError("ZOTERO_UNAVAILABLE", "The local API returned an unexpected item structure.")

    def resolve(self, key: str, pdf_key: str | None) -> Paper:
        key = item_key(key)
        parent = self._data(self._json(key))
        if parent.get("key") != key or parent.get("parentItem") or parent.get("itemType") in (None, "attachment", "note"):
            raise WorkflowError("IDENTITY_MISMATCH", "Use the parent bibliographic item key.")
        children = self._json(f"{key}/children")
        if not isinstance(children, list):
            raise WorkflowError("ZOTERO_UNAVAILABLE", "Unexpected response for item children.")
        attachments = [self._data(child) for child in children]
        pdf_attachments = [
            child for child in attachments
            if child.get("itemType") == "attachment" and child.get("parentItem") == key
            and child.get("contentType") == "application/pdf" and "key" in child
        ]
        candidates = sorted({item_key(child["key"]) for child in pdf_attachments})
        if pdf_key is not None:
            pdf_key = item_key(pdf_key)
            if pdf_key not in candidates:
                raise WorkflowError("IDENTITY_MISMATCH", "The requested PDF is not attached to this item.", candidates=candidates)
        elif not candidates:
            raise WorkflowError("FULLTEXT_DEFERRED", "Attach or download an original PDF in Zotero.")
        elif len(candidates) != 1:
            translated_markers = ("dual", "mono", "no_watermark", "pdf2zh", "中文", ".zh-cn.")
            originals = sorted({
                item_key(child["key"]) for child in pdf_attachments
                if not any(
                    marker in (str(child.get("filename") or "") + " " + str(child.get("title") or "")).lower()
                    for marker in translated_markers
                )
            })
            if len(originals) == 1:
                pdf_key = originals[0]
            else:
                raise WorkflowError("PDF_SELECTION_REQUIRED", "Choose the original attachment with --pdf-key.", candidates=candidates)
        else:
            pdf_key = candidates[0]
        return Paper.create(key, pdf_key, parent.get("title"), parent.get("DOI", ""), "zotero")

    def pdf_path(self, pdf_key: str) -> Path:
        payload = self._get(f"{item_key(pdf_key)}/file/view/url", "text/plain")
        try:
            parsed = urlsplit(payload.decode("utf-8").strip())
            if (parsed.scheme != "file" or parsed.netloc not in ("", "localhost")
                    or parsed.query or parsed.fragment):
                raise ValueError
            path = Path(url2pathname(parsed.path))
            if not path.is_absolute():
                raise ValueError
        except (ValueError, UnicodeError) as exc:
            raise WorkflowError("FULLTEXT_DEFERRED", "Zotero did not return a local PDF path.") from exc
        return path
