from __future__ import annotations

from collections.abc import Iterator

import httpx
import pytest
from fastapi.testclient import TestClient

from open_webui_nace import _ndi
from open_webui_nace.app import create_app
from open_webui_nace.config import Settings
from tests.fakes import FakeNdi

ADAPTER_KEY = "adapter-secret-for-tests"
NACE_KEY = "nace_sk_FAKE_FOR_TEST"
FILE_ID = "0b6cbb1e-8c1f-4f6c-9a43-2f0e0c3d9a11"


@pytest.fixture
def ndi() -> FakeNdi:
    return FakeNdi()


def make_client(ndi: FakeNdi, **overrides: object) -> TestClient:
    settings = Settings(
        adapter_api_key=ADAPTER_KEY,
        nace_api_key=NACE_KEY,
        nace_base_url="https://ndi.test",
        **overrides,  # type: ignore[arg-type]
    )

    def factory(s: Settings) -> _ndi.NdiClient:
        return _ndi.NdiClient(
            api_key=s.nace_api_key,
            base_url=s.nace_base_url,
            http_client=httpx.Client(transport=ndi.transport()),
            retry_timeout=float(s.parse_timeout_seconds),
            max_retries=0,
        )

    return TestClient(create_app(settings, ndi_factory=factory))


@pytest.fixture
def client(ndi: FakeNdi) -> Iterator[TestClient]:
    with make_client(ndi) as test_client:
        yield test_client


def put(
    client: TestClient,
    name: str,
    content: bytes,
    content_type: str | None = None,
    key: str = ADAPTER_KEY,
) -> httpx.Response:
    headers = {"Authorization": f"Bearer {key}", "X-Filename": f"{FILE_ID}_{name}"}
    if content_type:
        headers["Content-Type"] = content_type
    return client.put("/process", content=content, headers=headers)
