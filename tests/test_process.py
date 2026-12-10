"""`PUT /process` against a fake NDI that answers with recorded parse results."""

from __future__ import annotations

import copy

import pytest

from open_webui_nace.app import original_name
from tests.conftest import ADAPTER_KEY, FILE_ID, NACE_KEY, make_client, put
from tests.fakes import NDI_FILE_ID, NDI_WS_ID, FakeNdi, error, recorded

PDF = b"%PDF-1.4 fake bytes"
#: Keys Open WebUI overwrites or drops; the adapter must never rely on them.
OVERWRITTEN = {"name", "source", "file_id", "created_by", "content", "pages"}


def ndi_routes(ndi: FakeNdi) -> list[str]:
    """Routes after the start-up account check."""
    routes = ndi.routes()
    assert routes[0] == "account"
    return routes[1:]


def test_scanned_pdf_gives_one_entry_per_page_with_0_based_pages(client, ndi: FakeNdi) -> None:
    response = put(client, "Inspection report.pdf", PDF, "application/pdf")
    assert response.status_code == 200
    entries = response.json()
    assert [e["metadata"]["page"] for e in entries] == [0, 1, 2]
    assert [e["metadata"]["page_label"] for e in entries] == ["1", "2", "3"]
    assert "Imogen Vasquez" in entries[2]["page_content"]
    job_id = recorded("scanned-pdf")["job_id"]
    for entry in entries:
        assert entry["page_content"].endswith("\n")
        assert entry["metadata"]["ndi_job_id"] == job_id
        assert entry["metadata"]["ndi_lane"] == "pdf"
        assert entry["metadata"]["page_count"] == 3
        assert not OVERWRITTEN & entry["metadata"].keys()
    # Upload, parse, then delete the job and the uploaded file.
    assert ndi_routes(ndi) == ["grant", "upload", "parse", "job_delete", "file_delete"]


def test_parse_request_settings_and_identity(client, ndi: FakeNdi) -> None:
    put(client, "Inspection report.pdf", PDF, "application/pdf")
    grant = ndi.bodies[ndi.routes().index("grant")]
    # The file-id prefix is gone; each request gets its own folder.
    assert grant["path"].startswith("open-webui-nace/")
    assert grant["path"].endswith("/Inspection report.pdf")
    parse_index = ndi.routes().index("parse")
    parse = ndi.bodies[parse_index]
    assert parse["parse_mode"] == "low"
    assert parse["chunking"] == {"strategy": "page"}
    assert parse["output"] == {"formats": ["markdown"], "table_format": "markdown"}
    request = ndi.requests[parse_index]
    assert request.headers["idempotency-key"].startswith("open-webui-nace-")
    assert request.headers["x-nace-client"].startswith("open-webui-nace/")
    assert request.headers["user-agent"].startswith("open-webui-nace/")
    # The Nace key goes to NDI; the adapter's own key never leaves the adapter.
    assert request.headers["authorization"] == f"Bearer {NACE_KEY}"
    assert all(ADAPTER_KEY not in str(r.headers) for r in ndi.requests)
    # A second upload of the same file gets a new path and a new idempotency key.
    put(client, "Inspection report.pdf", PDF, "application/pdf")
    grants = [b["path"] for b, r in zip(ndi.bodies, ndi.routes(), strict=True) if r == "grant"]
    assert len(set(grants)) == 2


def test_slide_deck_cites_each_slide(ndi: FakeNdi) -> None:
    ndi.job = recorded("pptx")
    with make_client(ndi) as client:
        entries = put(client, "kestrel.pptx", b"PK fake").json()
    assert [e["metadata"]["page"] for e in entries] == [0, 1, 2, 3]
    assert "EUR 2.3 million" in entries[1]["page_content"]
    assert entries[0]["metadata"]["ndi_lane"] == "presentation"


def test_spreadsheet_without_pages_is_one_entry_with_no_page(ndi: FakeNdi) -> None:
    ndi.job = recorded("xlsx")
    with make_client(ndi) as client:
        [entry] = put(client, "company.xlsx", b"PK fake").json()
    assert "page" not in entry["metadata"]
    assert "page_label" not in entry["metadata"]
    assert entry["metadata"]["ndi_lane"] == "spreadsheet"
    assert "| Talia Brenner | Controller | Lisbon |" in entry["page_content"]


def test_truncated_workbook_fetches_each_sheet(ndi: FakeNdi) -> None:
    ndi.job = recorded("csv-truncated")
    full = "| id | name |\n|---|---|\n" + "".join(f"| {i} | n{i} |\n" for i in range(5000))
    ndi.files["spreadsheet-content"] = full
    with make_client(ndi) as client:
        [entry] = put(client, "big.csv", b"id,name\n1,a\n", "text/csv").json()
    assert entry["page_content"] == full
    assert entry["metadata"]["ndi_sheet"] == "Sheet"
    routes = ndi_routes(ndi)
    assert routes.count("job_file") == 1
    assert routes[-2:] == ["job_delete", "file_delete"]


def test_truncated_document_keeps_page_chunks_that_hold_the_full_text(ndi: FakeNdi) -> None:
    ndi.job = recorded("md-truncated")
    chunk = ndi.job["result"]["document"]["chunks"][0]["content"]
    ndi.files["document-content"] = chunk
    with make_client(ndi) as client:
        [entry] = put(client, "big.md", b"# big\n", "text/markdown").json()
    assert entry["page_content"] == chunk + "\n"


def test_truncated_document_with_short_chunks_uses_the_full_content(ndi: FakeNdi) -> None:
    ndi.job = recorded("md-truncated")
    ndi.files["document-content"] = "# Full\n" + "x" * 20000
    with make_client(ndi) as client:
        [entry] = put(client, "big.md", b"# big\n", "text/markdown").json()
    assert entry["page_content"].startswith("# Full\n")
    assert len(entry["page_content"]) > 20000


def test_empty_pages_are_dropped_and_a_document_with_no_text_is_422(ndi: FakeNdi) -> None:
    job = copy.deepcopy(recorded("scanned-pdf"))
    job["result"]["document"]["chunks"][1]["content"] = "  \n"
    ndi.job = job
    with make_client(ndi) as client:
        entries = put(client, "a.pdf", PDF).json()
        assert [e["metadata"]["page"] for e in entries] == [0, 2]
        empty = copy.deepcopy(job)
        empty["result"]["document"]["chunks"] = []
        empty["result"]["document"]["markdown"] = ""
        ndi.job = empty
        response = put(client, "a.pdf", PDF)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "empty_document"
    assert ndi.routes()[-2:] == ["job_delete", "file_delete"]


def test_no_chunks_falls_back_to_the_whole_markdown(ndi: FakeNdi) -> None:
    job = copy.deepcopy(recorded("scanned-pdf"))
    job["result"]["document"]["chunks"] = []
    ndi.job = job
    with make_client(ndi) as client:
        [entry] = put(client, "a.pdf", PDF).json()
    assert entry["page_content"].startswith("--- Page 1 ---")
    assert "page" not in entry["metadata"]


@pytest.mark.parametrize(
    ("name", "content_type"),
    [("sample.py", "text/x-python"), ("notes.txt", "text/plain"), ("data.weird", "text/plain")],
)
def test_text_and_code_stay_local(client, ndi: FakeNdi, name: str, content_type: str) -> None:
    source = "MAX_ATTEMPTS = 7\n"
    response = put(client, name, source.encode(), content_type)
    assert response.status_code == 200
    assert response.json() == [{"page_content": source, "metadata": {"ndi_lane": "local_text"}}]
    assert ndi_routes(ndi) == []


@pytest.mark.parametrize(
    ("name", "content", "content_type"),
    [
        ("readme.md", b"# Title\n", "text/markdown"),
        ("page.html", b"<p>x</p>", "text/html"),
        ("rows.csv", b"a,b\n1,2\n", "text/csv"),
        ("data.json", b'{"a": 1}', "application/json"),
        ("latin1.py", b"caf\xe9 = 1\n", "text/x-python"),
    ],
)
def test_structured_text_and_non_utf8_go_to_parse(
    client, ndi: FakeNdi, name: str, content: bytes, content_type: str
) -> None:
    assert put(client, name, content, content_type).status_code == 200
    assert "parse" in ndi_routes(ndi)


def test_wrong_adapter_key_is_401_without_calling_ndi(client, ndi: FakeNdi) -> None:
    response = put(client, "a.pdf", PDF, key="nope")
    assert response.status_code == 401
    assert "EXTERNAL_DOCUMENT_LOADER_API_KEY" in response.json()["error"]["message"]
    response = client.put("/process", content=PDF, headers={"X-Filename": "a.pdf"})
    assert response.status_code == 401
    assert ndi_routes(ndi) == []


def test_file_over_the_size_limit_is_413(ndi: FakeNdi) -> None:
    with make_client(ndi, max_file_size_mb=1) as client:
        response = put(client, "a.pdf", b"x" * (1024 * 1024 + 1))
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"
    assert ndi_routes(ndi) == []


@pytest.mark.parametrize(
    ("name", "content_type"), [("call.mp3", "audio/mpeg"), ("clip.bin", "video/mp4")]
)
def test_audio_and_video_are_415_without_calling_ndi(
    client, ndi: FakeNdi, name: str, content_type: str
) -> None:
    response = put(client, name, b"\x00\x01", content_type)
    assert response.status_code == 415
    assert ndi_routes(ndi) == []


@pytest.mark.parametrize(
    ("reply", "status", "code"),
    [
        (error(401, "Invalid API key", code="invalid_api_key"), 401, "invalid_api_key"),
        (error(402, "Insufficient credit", code="insufficient_credit"), 402, "insufficient_credit"),
        (error(413, "File too large", code="file_too_large"), 413, "file_too_large"),
        (error(422, "Unsupported", code="unsupported_file_type"), 415, "unsupported_file_type"),
        (error(422, "Bad body", code="invalid_request"), 422, "invalid_request"),
    ],
)
def test_ndi_errors_keep_their_code_and_the_upload_is_deleted(
    client, ndi: FakeNdi, reply, status: int, code: str
) -> None:
    ndi.queue("parse", reply)
    response = put(client, "a.pdf", PDF)
    assert response.status_code == status
    body = response.json()["error"]
    assert body["code"] == code
    assert body["message"].startswith(f"NDI returned {reply[0]}")
    assert ndi_routes(ndi) == ["grant", "upload", "parse", "file_delete"]


def test_failed_job_is_502_and_cleaned_up(client, ndi: FakeNdi) -> None:
    failed = {
        **recorded("scanned-pdf"),
        "status": "failed",
        "result": None,
        "error": {"code": "conversion_failed", "message": "The file could not be read."},
    }
    ndi.queue("parse", (200, {}, failed))
    response = put(client, "a.pdf", PDF)
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "parse_failed"
    assert ndi_routes(ndi)[-2:] == ["job_delete", "file_delete"]


def test_failed_job_with_an_input_error_is_422(client, ndi: FakeNdi) -> None:
    failed = {
        **recorded("scanned-pdf"),
        "status": "failed",
        "result": None,
        "error": {
            "code": "invalid_request",
            "message": "Cannot bound this funded input: the file could not be read",
        },
    }
    ndi.queue("parse", (200, {}, failed))
    response = put(client, "big.xlsx", b"PK fake")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"
    assert "could not be read" in response.json()["error"]["message"]


def test_job_past_the_deadline_is_cancelled_and_answers_504(ndi: FakeNdi) -> None:
    queued = {"job_id": recorded("scanned-pdf")["job_id"], "kind": "parse", "status": "queued"}
    ndi.queue("parse", (202, {}, queued))
    for _ in range(10):
        ndi.queue("job", (200, {}, queued))
    with make_client(ndi, parse_timeout_seconds=2) as client:
        response = put(client, "a.pdf", PDF)
    assert response.status_code == 504
    assert response.json()["error"]["code"] == "timeout"
    assert ndi_routes(ndi)[-2:] == ["job_delete", "file_delete"]


def test_job_pending_still_deletes_the_upload(client, ndi: FakeNdi) -> None:
    ndi.queue("parse", error(503, "Job pending", code="job_pending"))
    response = put(client, "a.pdf", PDF)
    assert response.status_code == 502
    assert ndi_routes(ndi)[-1] == "file_delete"


def test_zero_retention_needs_a_workspace(ndi: FakeNdi) -> None:
    ndi.data_retention = "zero_retention"
    with pytest.raises(Exception, match="NACE_WORKSPACE_ID"), make_client(ndi):
        pass


def test_zero_retention_uploads_into_the_workspace_and_explains_a_lost_result(
    ndi: FakeNdi,
) -> None:
    ndi.data_retention = "zero_retention"
    with make_client(ndi, workspace_id=NDI_WS_ID) as client:
        assert client.get("/health").json()["data_retention"] == "zero_retention"
        assert put(client, "a.pdf", PDF).status_code == 200
        grant = ndi.bodies[ndi.routes().index("grant")]
        assert grant["workspace_id"] == NDI_WS_ID
        # Past the create wait, a zero-retention job comes back without its result.
        ndi.queue("parse", (200, {}, {**recorded("scanned-pdf"), "result": None}))
        response = put(client, "a.pdf", PDF)
    assert response.status_code == 504
    assert response.json()["error"]["code"] == "result_not_retained"
    assert "24-hour result hold" in response.json()["error"]["message"]
    # A named workspace's file is deleted through /v1/workspaces (the documents route
    # serves only the account's own upload workspace).
    assert ndi.routes()[-2:] == ["job_delete", "workspace_file_delete"]
    assert ndi.requests[-1].url.path == f"/v1/workspaces/{NDI_WS_ID}/files/{NDI_FILE_ID}"
    assert "file_delete" not in ndi.routes()


def test_health_reads_the_account_and_reports_a_bad_key(client, ndi: FakeNdi) -> None:
    assert client.get("/health").json()["status"] == "ok"
    ndi.queue("account", error(401, "Invalid API key", code="invalid_api_key"))
    response = client.get("/health")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_api_key"
    assert NACE_KEY not in response.text


def test_bad_key_stops_the_start_up(ndi: FakeNdi) -> None:
    ndi.queue("account", error(401, "Invalid API key", code="invalid_api_key"))
    with pytest.raises(Exception, match="401"), make_client(ndi):
        pass


@pytest.mark.parametrize(
    ("header", "content_type", "expected"),
    [
        (f"{FILE_ID}_Annual%20report%202026.pdf", None, "Annual report 2026.pdf"),
        (f"{FILE_ID}.pdf", None, f"{FILE_ID}.pdf"),
        (f"{FILE_ID}_%D0%BE%D1%82%D1%87%D0%B5%D1%82.docx", None, "отчет.docx"),
        (f"{FILE_ID}_scan", "image/png", "scan.png"),
        ("../../etc/passwd.txt", None, "passwd.txt"),
        (None, "application/pdf", "document.pdf"),
    ],
)
def test_original_name(header: str | None, content_type: str | None, expected: str) -> None:
    assert original_name(header, content_type) == expected


def test_zero_retention_cancels_a_job_whose_result_is_already_lost(ndi: FakeNdi) -> None:
    """Without the hold, a job past the create wait is billed when it finishes; cancel it."""
    ndi.data_retention = "zero_retention"
    running = {**recorded("scanned-pdf"), "status": "running", "result": None}
    ndi.queue("parse", (202, {}, {**running, "result_state": "not_retained"}))
    with make_client(ndi, workspace_id=NDI_WS_ID) as client:
        response = put(client, "a.pdf", PDF)
    assert response.status_code == 504
    assert response.json()["error"]["code"] == "result_not_retained"
    assert "cancelled it (uncharged)" in response.json()["error"]["message"]
    # Cancelled at once: no read of the job, then the job and the upload are deleted.
    assert "job" not in ndi.routes()
    assert ndi.routes()[-2:] == ["job_delete", "workspace_file_delete"]


@pytest.mark.parametrize(
    ("retention", "extra"),
    [
        ("zero_retention", {}),  # the 24-hour hold keeps the result: no result_state yet
        ("zero_retention", {"result_state": "not_retained", "result_download_url": "/r.json"}),
        ("standard", {"result_state": "not_retained"}),
    ],
)
def test_a_running_job_whose_result_is_kept_is_waited_for(
    ndi: FakeNdi, retention: str, extra: dict
) -> None:
    ndi.data_retention = retention
    running = {**recorded("scanned-pdf"), "status": "running", "result": None, **extra}
    ndi.queue("parse", (202, {}, running))
    with make_client(ndi, workspace_id=NDI_WS_ID) as client:
        response = put(client, "a.pdf", PDF)
    assert response.status_code == 200, response.text
    assert "job" in ndi.routes()
