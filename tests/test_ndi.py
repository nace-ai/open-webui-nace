"""`NdiClient.source()` on its own: the kept-file message after a `503 job_pending`."""

from __future__ import annotations

import httpx
import pytest

from open_webui_nace import _ndi
from open_webui_nace.errors import NaceAPIError
from tests.conftest import NACE_KEY
from tests.fakes import NDI_FILE_ID, NDI_WS_ID, FakeNdi, error


@pytest.mark.parametrize(
    ("workspace_id", "delete_call"),
    [(None, "documents.delete_file"), (NDI_WS_ID, "workspaces.files.delete")],
)
def test_job_pending_keeps_the_upload_and_names_its_delete_call(
    ndi: FakeNdi, workspace_id: str | None, delete_call: str
) -> None:
    # A file in a named workspace cannot be deleted through the documents route (it
    # serves only the account's own upload workspace), so the message must name the
    # workspace route for it.
    ndi.queue("parse", error(503, "Job pending", code="job_pending"))
    client = _ndi.NdiClient(
        api_key=NACE_KEY,
        base_url="https://ndi.test",
        http_client=httpx.Client(transport=ndi.transport()),
        max_retries=0,
    )
    with (
        pytest.raises(NaceAPIError) as excinfo,
        client.source(b"%PDF-1.4", file_name="a.pdf", workspace_id=workspace_id) as src,
    ):
        client.call(lambda sdk: sdk.documents.parse(src, idempotency_key="key-1"))
    assert f"client.{delete_call}({NDI_WS_ID!r}, {NDI_FILE_ID!r})" in str(excinfo.value)
    assert "file_delete" not in ndi.routes()
    assert "workspace_file_delete" not in ndi.routes()
