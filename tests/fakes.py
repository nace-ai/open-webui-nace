"""A fake NDI document service for unit tests.

Ported from langchain-nace's `tests/fakes.py` (`FakeNdi`), with the account route and
parse jobs loaded from `tests/recorded/` (real responses, recorded 2026-12-09).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

Reply = tuple[int, dict[str, str], Any]

RECORDED = Path(__file__).parent / "recorded"
NDI_WS_ID = "2b3c4d5e-6f7a-4b8c-9d0e-1f2a3b4c5d6e"
NDI_FILE_ID = "3c4d5e6f-7a8b-4c9d-0e1f-2a3b4c5d6e7f"
NDI_UPLOAD_URL = "https://upload.ndi.test/uploads"


def recorded(name: str) -> dict[str, Any]:
    """A recorded parse job (`tests/recorded/<name>.json`)."""
    job = json.loads((RECORDED / f"{name}.json").read_text())
    job.pop("_note", None)
    return job


def error(status: int, message: str, *, code: str | None = None) -> Reply:
    """An NDI error body."""
    payload: dict[str, Any] = {
        "error": {"type": "invalid_request_error", "message": message},
        "request_id": "req_err",
    }
    if code:
        payload["error"]["code"] = code
    return status, {}, payload


@dataclass
class FakeNdi:
    """Records each request and answers by route; `queue` overrides a route's answers."""

    job: dict[str, Any] = field(default_factory=lambda: recorded("scanned-pdf"))
    data_retention: str = "standard"
    files: dict[str, str] = field(default_factory=dict)
    """Job file bodies by the last segment of their URL path's route (`document-content`...)."""
    replies: dict[str, list[Reply | Callable[[dict[str, Any]], Reply]]] = field(
        default_factory=dict
    )
    requests: list[httpx.Request] = field(default_factory=list)
    bodies: list[dict[str, Any]] = field(default_factory=list)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)

    def queue(self, route: str, reply: Reply | Callable[[dict[str, Any]], Reply]) -> None:
        self.replies.setdefault(route, []).append(reply)

    def routes(self) -> list[str]:
        return [self._route(r.method, r.url.path) for r in self.requests]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body: dict[str, Any] = {}
        if request.content and request.headers.get("content-type", "").startswith(
            "application/json"
        ):
            parsed = json.loads(request.content)
            if isinstance(parsed, dict):
                body = parsed
        self.requests.append(request)
        self.bodies.append(body)
        route = self._route(request.method, request.url.path)
        queue = self.replies.get(route)
        reply = queue.pop(0) if queue else self._default(route, request)
        if callable(reply):
            reply = reply(body)
        status, headers, payload = reply
        base_headers = {"x-request-id": "req_test", **headers}
        if payload is None:
            return httpx.Response(status, headers=base_headers)
        if isinstance(payload, str):
            return httpx.Response(
                status,
                text=payload,
                headers={**base_headers, "content-type": "text/markdown; charset=utf-8"},
            )
        return httpx.Response(status, json=payload, headers=base_headers)

    def _route(self, method: str, path: str) -> str:
        parts = [part for part in path.split("/") if part]
        if parts == ["v1", "account"]:
            return "account"
        if parts[:3] == ["v1", "documents", "jobs"] and len(parts) >= 4:
            if len(parts) == 4 and method == "GET":
                return "job"
            if len(parts) == 4 and method == "DELETE":
                return "job_delete"
            if method == "GET":
                return "job_file"
        if method == "POST" and parts == ["v1", "documents", "upload-grants"]:
            return "grant"
        if method == "POST" and parts == ["uploads"]:
            return "upload"
        if method == "POST" and parts == ["v1", "documents", "parse"]:
            return "parse"
        if method == "DELETE" and parts[:2] == ["v1", "workspaces"] and parts[3:4] == ["files"]:
            return "workspace_file_delete"
        if (
            method == "DELETE"
            and parts[:3] == ["v1", "documents", "workspaces"]
            and parts[4:5] == ["files"]
        ):
            return "file_delete"
        return "unknown"

    def _default(self, route: str, request: httpx.Request) -> Reply:
        if route == "account":
            return (
                200,
                {},
                {
                    "object": "account",
                    "id": "acct_test",
                    "data_retention": self.data_retention,
                    "as_of": "2026-12-09T00:00:00Z",
                },
            )
        if route == "grant":
            return (
                200,
                {},
                {
                    "workspace_id": NDI_WS_ID,
                    "upload_url": NDI_UPLOAD_URL,
                    "token": "upl_FAKE_FOR_TEST",
                    "expires_at": "2026-12-09T12:00:00Z",
                },
            )
        if route == "upload":
            return (
                200,
                {},
                {
                    "job_id": "upload-job",
                    "kind": "file_upload",
                    "status": "succeeded",
                    "result": {
                        "file": {"workspace_id": NDI_WS_ID, "file_id": NDI_FILE_ID, "path": "x"}
                    },
                },
            )
        if route in ("parse", "job"):
            return 200, {}, self.job
        if route == "job_delete":
            return 204, {}, None
        if route == "file_delete":
            return (
                200,
                {},
                {
                    "object": "file_deletion",
                    "workspace_id": NDI_WS_ID,
                    "file_id": NDI_FILE_ID,
                    "status": "deleted",
                },
            )
        if route == "workspace_file_delete":
            return (
                200,
                {},
                {
                    "job_id": "file-delete-job",
                    "kind": "file_delete",
                    "status": "succeeded",
                    "result": {
                        "result_type": "file_delete",
                        "file_id": NDI_FILE_ID,
                        "verified": True,
                    },
                },
            )
        if route == "job_file":
            kind = request.url.path.split("/")[5]
            return 200, {}, self.files.get(kind, "")
        return 404, {}, {"error": {"type": "not_found", "message": f"no fake route {route}"}}
