"""Live check against the real Nace API: `pytest -m live` with NACE_API_KEY_LIVE set.

Parses the scanned PDF fixture through the whole adapter, then checks that the
account keeps neither the job nor the uploaded file.
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path

import nace_sdk
import pytest
from fastapi.testclient import TestClient

from open_webui_nace.app import create_app
from open_webui_nace.config import Settings

KEY = os.environ.get("NACE_API_KEY_LIVE")
BASE_URL = os.environ.get("NACE_BASE_URL_LIVE") or "https://console.nace.ai"
FIXTURES = Path(__file__).parent / "fixtures"
ADAPTER_KEY = "live-test-adapter-key"

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not KEY, reason="NACE_API_KEY_LIVE is not set"),
]


def _zero_retention() -> bool:
    with nace_sdk.NaceClient(api_key=KEY, base_url=BASE_URL) as nace:
        return nace.account.retrieve().data_retention == "zero_retention"


def test_zero_retention_account_refuses_to_start_without_a_workspace() -> None:
    if not _zero_retention():
        pytest.skip("standard account: standalone uploads are allowed")
    settings = Settings(adapter_api_key=ADAPTER_KEY, nace_api_key=KEY, nace_base_url=BASE_URL)
    with pytest.raises(Exception, match="NACE_WORKSPACE_ID"), TestClient(create_app(settings)):
        pass


def test_scanned_pdf_end_to_end_leaves_nothing_behind(caplog: pytest.LogCaptureFixture) -> None:
    if _zero_retention():
        pytest.skip("zero-retention account: uploads need NACE_WORKSPACE_ID (workspace test)")
    settings = Settings(adapter_api_key=ADAPTER_KEY, nace_api_key=KEY, nace_base_url=BASE_URL)
    caplog.set_level(logging.INFO, logger="open_webui_nace")
    with TestClient(create_app(settings)) as client:
        assert client.get("/health").json()["status"] == "ok"
        response = client.put(
            "/process",
            content=(FIXTURES / "inspection-scanned.pdf").read_bytes(),
            headers={
                "Authorization": f"Bearer {ADAPTER_KEY}",
                "Content-Type": "application/pdf",
                "X-Filename": "0b6cbb1e-8c1f-4f6c-9a43-2f0e0c3d9a11_inspection-scanned.pdf",
            },
        )
    assert response.status_code == 200, response.text
    entries = response.json()
    assert [e["metadata"]["page"] for e in entries] == [0, 1, 2]
    assert "Calloway Star" in entries[0]["page_content"]
    assert "18,450" in entries[1]["page_content"]
    assert "Imogen Vasquez" in entries[2]["page_content"]
    assert entries[0]["metadata"]["ndi_lane"] == "pdf"

    log = caplog.text
    file_id, _workspace_id = re.search(r"Uploaded NDI file (\S+) \(workspace (\S+)\)", log).groups()
    job_id = entries[0]["metadata"]["ndi_job_id"]
    assert f"Deleted NDI job {job_id}" in log
    assert f"Deleted NDI file {file_id}" in log
    with nace_sdk.NaceClient(api_key=KEY, base_url=BASE_URL) as nace:
        # A deleted job stays readable by id, with its result erased; it is not listed.
        job = nace.jobs.get(job_id)
        assert job.deleted_at is not None
        assert job.result is None
        assert job_id not in {item.job_id for item in nace.jobs.list(limit=50).items}


def test_workspace_upload_leaves_no_file(caplog: pytest.LogCaptureFixture) -> None:
    """With NACE_WORKSPACE_ID the uploads can be listed, so a leftover would show."""
    with nace_sdk.NaceClient(api_key=KEY, base_url=BASE_URL) as nace:
        workspace = nace.workspaces.create(name=f"open-webui-nace-live-{os.getpid()}")
        try:
            settings = Settings(
                adapter_api_key=ADAPTER_KEY,
                nace_api_key=KEY,
                nace_base_url=BASE_URL,
                workspace_id=workspace.workspace_id,
            )
            caplog.set_level(logging.INFO, logger="open_webui_nace")
            with TestClient(create_app(settings)) as client:
                response = client.put(
                    "/process",
                    content=(FIXTURES / "kestrel.pptx").read_bytes(),
                    headers={
                        "Authorization": f"Bearer {ADAPTER_KEY}",
                        "X-Filename": "0b6cbb1e-8c1f-4f6c-9a43-2f0e0c3d9a11_kestrel.pptx",
                    },
                )
            assert response.status_code == 200, response.text
            entries = response.json()
            assert [e["metadata"]["page"] for e in entries] == [0, 1, 2, 3]
            assert "Norvale Cells" in entries[3]["page_content"]
            assert f"(workspace {workspace.workspace_id})" in caplog.text
            left = nace.workspaces.files.list(
                workspace.workspace_id, path_prefix="open-webui-nace/"
            )
            assert list(left.items) == []
        finally:
            nace.workspaces.delete(workspace.workspace_id, confirm_name=workspace.name)
