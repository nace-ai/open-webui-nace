"""Turn a finished Parse job into the entries Open WebUI's external loader reads.

The chunk walk and the truncated-content download follow `NaceDocumentLoader._documents`
in langchain-nace. What is new is Open WebUI's side of the contract:

- `metadata.page` is 0-based (Open WebUI shows `page + 1`); NDI's pages start at 1.
- Open WebUI overwrites `name`, `source`, `file_id` and `created_by`, so the adapter's
  own keys use other names (`ndi_job_id`, `ndi_lane`, ...).
- Full-context mode joins entries with one space, so each entry ends with a newline.
- An entry with empty text is never returned.
"""

from __future__ import annotations

import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from nace_sdk import DocumentJob

from open_webui_nace.errors import NaceAPIResponseValidationError, NaceError

TRUNCATED = "content_truncated"
#: A truncation of the whole document, or of a workbook's sheets.
DOCUMENT_TARGET = "document_content"
SPREADSHEET_TARGET = "spreadsheet_region"

Entry = dict[str, Any]
#: Downloads one job file (a `content_url`) and returns its text.
Fetch = Callable[[str, float], str]


class EmptyDocumentError(NaceError):
    """The parse succeeded but the document holds no text."""


class ResultNotRetainedError(NaceError):
    """The job succeeded but its result was not kept (zero retention without the hold)."""


def _entry(text: str, metadata: dict[str, Any]) -> Entry:
    body = text if text.endswith("\n") else text + "\n"
    return {
        "page_content": body,
        "metadata": {key: value for key, value in metadata.items() if value is not None},
    }


def _truncations(result: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        item
        for item in result.get("disclosures") or []
        if isinstance(item, dict) and item.get("code") == TRUNCATED
    ]


def _chunk_entries(document: dict[str, Any], base: dict[str, Any]) -> list[Entry]:
    entries = []
    for chunk in document.get("chunks") or []:
        if not isinstance(chunk, dict):
            continue
        text = chunk.get("content") or ""
        if not text.strip():
            continue
        metadata = dict(base)
        location = chunk.get("location")
        page = location.get("page") if isinstance(location, dict) else None
        if isinstance(page, int) and page >= 1:
            metadata["page"] = page - 1
            metadata["page_label"] = str(page)
        entries.append(_entry(text, metadata))
    return entries


def _sheet_entries(
    document: dict[str, Any], base: dict[str, Any], fetch: Fetch, deadline: float
) -> list[Entry]:
    """One entry per sheet, each sheet's full Markdown fetched from its `content_url`."""
    spreadsheet = document.get("spreadsheet")
    sheets = spreadsheet.get("sheets") if isinstance(spreadsheet, dict) else None
    entries = []
    for sheet in sheets or []:
        if not isinstance(sheet, dict):
            continue
        url = sheet.get("content_url")
        if not url:
            continue
        text = fetch(url, deadline - time.monotonic())
        if text.strip():
            entries.append(_entry(text, {**base, "ndi_sheet": sheet.get("sheet_name")}))
    if not entries:
        raise NaceError("The workbook result is truncated and no sheet has a content_url.")
    return entries


def to_entries(
    job: DocumentJob,
    *,
    fetch: Fetch,
    deadline: float,
    zero_retention: bool = False,
) -> list[Entry]:
    """The entries for one succeeded Parse job, in page order.

    Raises:
        ResultNotRetainedError: The job holds no result and the account is zero retention.
        NaceAPIResponseValidationError: The job holds no result.
        EmptyDocumentError: The document has no text at all.
        NaceError: A truncated result has no link to its full text.

    """
    result = job.result if isinstance(job.result, dict) else None
    raw_document = result.get("document") if result else None
    if not isinstance(raw_document, dict):
        if zero_retention:
            raise ResultNotRetainedError(
                f"The NDI job {job.job_id} finished after the 60-second create wait, and a "
                "zero-retention account does not keep its result. Turn on the 24-hour "
                "result hold (Settings > Data retention on console.nace.ai)."
            )
        raise NaceAPIResponseValidationError(f"The NDI job {job.job_id} has no parse result.")
    assert result is not None
    document = raw_document
    base: dict[str, Any] = {
        "page_count": document.get("page_count"),
        "ndi_job_id": job.job_id,
        "ndi_lane": result.get("lane"),
    }
    truncations = _truncations(result)
    targets = {item.get("target") for item in truncations}

    if SPREADSHEET_TARGET in targets:
        # The workbook's chunk holds only the preview; each sheet links its full text.
        entries = _sheet_entries(document, base, fetch, deadline)
    else:
        entries = _chunk_entries(document, base)
        if truncations:
            # `markdown` is a preview. Page chunks have carried the full text so far; if
            # they are shorter than the full content, use the full content instead.
            url = document.get("content_url")
            if not url:
                raise NaceError(
                    "The parse result is truncated and has no content_url for the full text."
                )
            full = fetch(url, deadline - time.monotonic())
            chunk_chars = sum(len(entry["page_content"]) for entry in entries)
            if chunk_chars < len(full.strip()) * 0.95:
                entries = [_entry(full, base)] if full.strip() else []
        elif not entries:
            # No chunks (or only empty ones): the whole document as one entry, no page.
            markdown = document.get("markdown") or document.get("text") or ""
            entries = [_entry(markdown, base)] if markdown.strip() else []

    if not entries:
        raise EmptyDocumentError("NDI found no text in this document.")
    return entries


def download_text(ndi_download: Callable[..., Path], job_id: str) -> Fetch:
    """A `Fetch` that saves one job file through the NDI client and reads it as text."""

    def fetch(url: str, timeout: float) -> str:
        with tempfile.TemporaryDirectory() as folder:
            target = ndi_download(job_id, url, Path(folder) / "content.md", timeout=timeout)
            return target.read_text(encoding="utf-8")

    return fetch
