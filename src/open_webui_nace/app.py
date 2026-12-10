"""The HTTP service Open WebUI calls: `PUT /process` and `GET /health`."""

from __future__ import annotations

import hmac
import logging
import mimetypes
import re
import time
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any
from urllib.parse import unquote

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from open_webui_nace import _ndi
from open_webui_nace._version import __version__
from open_webui_nace.config import MEDIA_EXTENSIONS, PARSE_TEXT_EXTENSIONS, Settings
from open_webui_nace.entries import (
    EmptyDocumentError,
    Entry,
    ResultNotRetainedError,
    download_text,
    to_entries,
)
from open_webui_nace.errors import (
    NaceAPIConnectionError,
    NaceAPIError,
    NaceAPIResponseValidationError,
    NaceAPITimeoutError,
    NaceError,
)

logger = logging.getLogger("open_webui_nace")

#: Open WebUI's stored name is `{file id}_{original name}`; the id is a UUID.
_FILE_ID_PREFIX = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}_"
)
#: Characters kept in an upload path segment; anything else becomes `_`.
_UNSAFE_NAME = re.compile(r"[^\w.\- ()\[\]]+", re.UNICODE)
#: Text types Parse reads for structure; other `text/*` may stay local.
_PARSE_TEXT_TYPES = frozenset(
    {"text/markdown", "text/x-markdown", "text/html", "text/csv", "text/tab-separated-values"}
)
ZERO_RETENTION = "zero_retention"
_FAILED_JOB = re.compile(r"^NDI \w+ job \S+ (?:failed|canceled|cancelled): ([a-z_]+):")


class AdapterError(Exception):
    """An answer other than 200, with a code and a message Open WebUI shows the admin."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def _error_response(error: AdapterError) -> JSONResponse:
    return JSONResponse(
        {"error": {"code": error.code, "message": error.message}}, status_code=error.status
    )


def original_name(x_filename: str | None, content_type: str | None) -> str:
    """The upload's original name: `X-Filename` decoded, without Open WebUI's id prefix.

    The result is one path segment that always carries an extension when one is known,
    because NDI picks the reader by extension.
    """
    name = unquote(x_filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    name = _FILE_ID_PREFIX.sub("", name)
    name = _UNSAFE_NAME.sub("_", name).strip(" .") or "document"
    if "." not in name[1:]:
        guessed = mimetypes.guess_extension((content_type or "").split(";")[0].strip())
        if guessed:
            name += guessed
    return name[-200:]


def _extension(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name[1:] else name.lower()


def _media_type(content_type: str | None) -> str:
    return (content_type or "").split(";")[0].strip().lower()


def local_text(
    content: bytes, name: str, content_type: str | None, settings: Settings
) -> str | None:
    """The text of a plain-text or code file kept local, or `None` to send it to Parse."""
    ext = _extension(name)
    media = _media_type(content_type)
    if ext in PARSE_TEXT_EXTENSIONS or media in _PARSE_TEXT_TYPES:
        return None
    if ext not in settings.local_text_extensions and not media.startswith("text/"):
        return None
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def is_media(name: str, content_type: str | None) -> bool:
    """Audio or video, which NDI no longer takes."""
    media = _media_type(content_type)
    return media.startswith(("audio/", "video/")) or _extension(name) in MEDIA_EXTENSIONS


def map_error(error: Exception) -> AdapterError:
    """An NDI failure as the answer Open WebUI shows in its upload error."""
    if isinstance(error, AdapterError):
        return error
    if isinstance(error, ResultNotRetainedError):
        return AdapterError(504, "result_not_retained", str(error))
    if isinstance(error, EmptyDocumentError):
        return AdapterError(422, "empty_document", str(error))
    if isinstance(error, NaceAPITimeoutError):
        return AdapterError(504, "timeout", str(error))
    if isinstance(error, NaceAPIConnectionError):
        return AdapterError(502, "connection_error", str(error))
    if isinstance(error, NaceAPIResponseValidationError):
        return AdapterError(502, "invalid_response", str(error))
    if isinstance(error, NaceAPIError):
        code = error.code or f"http_{error.status}"
        if error.status == 422 and error.code == "unsupported_file_type":
            return AdapterError(415, code, str(error))
        if error.status in (401, 402, 403, 413, 429):
            return AdapterError(error.status, code, str(error))
        if error.status in (400, 404, 409, 422):
            return AdapterError(422, code, str(error))
        return AdapterError(502, code, str(error))
    if isinstance(error, NaceError):
        message = str(error)
        # A finished job that failed: "NDI parse job <id> failed: <code>: <message>".
        failed = _FAILED_JOB.match(message)
        code = failed.group(1) if failed else None
        if code == "unsupported_file_type":
            return AdapterError(415, code, message)
        if code in ("invalid_request", "file_unreadable", "password_required"):
            return AdapterError(422, code, message)
        return AdapterError(502, "parse_failed", message)
    return AdapterError(500, "internal_error", "The adapter failed; see its log.")


@dataclass
class Account:
    """What `GET /v1/account` said, cached for the zero-retention rules."""

    data_retention: str | None = None

    @property
    def zero_retention(self) -> bool:
        """Whether the account keeps no content."""
        return self.data_retention == ZERO_RETENTION


def check_account(ndi: _ndi.NdiClient, settings: Settings) -> Account:
    """Read the account; refuse a zero-retention account with no workspace.

    Raises:
        AdapterError: The key is refused, or the configuration can't work for the account.

    """
    try:
        account = ndi.call(lambda client: client.account.retrieve(timeout=30))
    except Exception as error:
        raise map_error(error) from None
    result = Account(data_retention=account.data_retention)
    if result.zero_retention and not settings.workspace_id:
        raise AdapterError(
            503,
            "workspace_required",
            "This Nace account is zero retention, which refuses standalone uploads. "
            "Set NACE_WORKSPACE_ID to a workspace the key can write to.",
        )
    return result


def abandon_lost_result(job: Any) -> None:
    """Stop at a zero-retention job whose result is already lost, so it is cancelled free.

    Without the 24-hour result hold, a job still running when the create wait ends
    comes back with `result_state` `not_retained`: no later read can return its
    result, yet NDI bills it once it finishes. Deleting it now cancels it uncharged.
    A result delivered to customer storage (`result_download_url`) is not lost.

    Raises:
        ResultNotRetainedError: The job's result can no longer be collected.

    """
    if getattr(job, "result_state", None) != "not_retained":
        return
    if getattr(job, "result_download_url", None):
        return
    raise ResultNotRetainedError(
        f"The NDI job {job.job_id} was still running after the 60-second create wait, and "
        "a zero-retention account does not keep its result, so the adapter cancelled it "
        "(uncharged). Turn on the 24-hour result hold (Settings > Data retention on "
        "console.nace.ai)."
    )


def parse_document(
    ndi: _ndi.NdiClient,
    settings: Settings,
    account: Account,
    content: bytes,
    file_name: str,
) -> list[Entry]:
    """Upload, parse, fetch cut-off content, clean up, and return the entries."""
    timeout = float(settings.parse_timeout_seconds)
    deadline = time.monotonic() + timeout
    body: dict[str, Any] = {
        "parse_mode": settings.parse_mode,
        "chunking": {"strategy": "page"},
        "output": {"formats": ["markdown"], "table_format": "markdown"},
    }
    idempotency_key = f"open-webui-nace-{uuid.uuid4().hex}"
    with (
        ndi.source(
            content,
            file_name=file_name,
            workspace_id=settings.workspace_id,
            keep_on_job_pending=False,
        ) as src,
        ndi.job(
            lambda client, wait, call_timeout: client.documents.parse(
                src,
                **body,
                wait_seconds=wait,
                timeout=call_timeout,
                idempotency_key=idempotency_key,
            ),
            timeout=timeout,
            abandon=abandon_lost_result if account.zero_retention else None,
        ) as job,
    ):
        return to_entries(
            job,
            fetch=download_text(ndi.download, job.job_id),
            deadline=deadline,
            zero_retention=account.zero_retention,
        )


def _bearer(header: str | None) -> str:
    if not header:
        return ""
    scheme, _, token = header.partition(" ")
    return token.strip() if scheme.lower() == "bearer" else ""


def create_app(
    settings: Settings | None = None,
    ndi_factory: Callable[[Settings], _ndi.NdiClient] | None = None,
) -> FastAPI:
    """Build the app. Tests pass `settings` and an `ndi_factory` with a fake transport."""

    def default_factory(s: Settings) -> _ndi.NdiClient:
        return _ndi.NdiClient(
            api_key=s.nace_api_key,
            base_url=s.nace_base_url,
            retry_timeout=float(s.parse_timeout_seconds),
        )

    factory = ndi_factory or default_factory

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        resolved = settings or Settings.from_env()
        ndi = factory(resolved)
        # Fail fast: a bad key or an unusable zero-retention setup stops the start-up.
        account = await run_in_threadpool(check_account, ndi, resolved)
        logger.info(
            "open-webui-nace %s ready: retention=%s workspace=%s parse_mode=%s "
            "timeout=%ss max_size=%sMB",
            __version__,
            account.data_retention,
            "set" if resolved.workspace_id else "none",
            resolved.parse_mode,
            resolved.parse_timeout_seconds,
            resolved.max_file_size_mb,
        )
        app.state.settings = resolved
        app.state.ndi = ndi
        app.state.account = account
        yield

    app = FastAPI(title="open-webui-nace", version=__version__, lifespan=lifespan)

    @app.get("/health")
    async def health(request: Request) -> JSONResponse:
        state = request.app.state
        try:
            account = await run_in_threadpool(check_account, state.ndi, state.settings)
        except AdapterError as error:
            return _error_response(error)
        state.account = account
        return JSONResponse(
            {
                "status": "ok",
                "version": __version__,
                "data_retention": account.data_retention,
                "workspace": bool(state.settings.workspace_id),
                "parse_mode": state.settings.parse_mode,
            }
        )

    @app.put("/process")
    async def process(request: Request) -> JSONResponse:
        state = request.app.state
        s: Settings = state.settings
        started = time.monotonic()
        content_type = request.headers.get("content-type")
        name = original_name(request.headers.get("x-filename"), content_type)
        ext = _extension(name)
        size = 0
        route = "parse"
        status = 200
        pages = 0
        try:
            if not hmac.compare_digest(
                _bearer(request.headers.get("authorization")).encode(),
                s.adapter_api_key.encode(),
            ):
                raise AdapterError(
                    401,
                    "unauthorized",
                    "The adapter refused the key: set EXTERNAL_DOCUMENT_LOADER_API_KEY in "
                    "Open WebUI to the adapter's ADAPTER_API_KEY.",
                )
            declared = request.headers.get("content-length")
            if declared and declared.isdigit() and int(declared) > s.max_file_bytes:
                raise AdapterError(413, "file_too_large", _too_large(s))
            chunks = []
            async for chunk in request.stream():
                size += len(chunk)
                if size > s.max_file_bytes:
                    raise AdapterError(413, "file_too_large", _too_large(s))
                chunks.append(chunk)
            content = b"".join(chunks)
            if not content:
                raise AdapterError(422, "empty_file", "The uploaded file is empty.")
            if is_media(name, content_type):
                raise AdapterError(
                    415,
                    "unsupported_file_type",
                    "NDI does not take audio or video files.",
                )
            text = local_text(content, name, content_type, s)
            if text is not None:
                route = "local"
                if not text.strip():
                    raise AdapterError(422, "empty_document", "The text file is empty.")
                entries = [
                    {
                        "page_content": text if text.endswith("\n") else text + "\n",
                        "metadata": {"ndi_lane": "local_text"},
                    }
                ]
            else:
                entries = await run_in_threadpool(
                    parse_document, state.ndi, s, state.account, content, name
                )
            pages = len(entries)
            return JSONResponse(entries)
        except Exception as error:
            mapped = map_error(error)
            status = mapped.status
            if mapped.status == 500:
                logger.exception("Unexpected failure in /process")
            return _error_response(mapped)
        finally:
            # File names and text are user content: log only the type, size and outcome.
            logger.info(
                "process ext=%s bytes=%d route=%s status=%d entries=%d seconds=%.1f",
                ext[:16],
                size,
                route,
                status,
                pages,
                time.monotonic() - started,
            )

    return app


def _too_large(settings: Settings) -> str:
    return (
        f"The file is over the adapter's {settings.max_file_size_mb} MB limit (MAX_FILE_SIZE_MB)."
    )
