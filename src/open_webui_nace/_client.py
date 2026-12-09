"""Client identity and endpoint rules for the NDI client.

Ported from langchain-nace (`langchain_nace/classifier.py`): the constants, the base
URL checks and the User-Agent hook that `_ndi.py` imports. The hook's parts that serve
only the classifier (captured error headers, batch dispatch locks) are left out.
"""

from __future__ import annotations

from urllib.parse import urlsplit

import httpx

from open_webui_nace._version import __version__

CLIENT_NAME = f"open-webui-nace/{__version__}"
MIN_TIMEOUT = 60.0
DEFAULT_BASE_URL = "https://console.nace.ai"
NACE_HOSTS = frozenset({"console.nace.ai", "drex.nace.ai"})


def _is_nace_destination(base_url: str | None) -> bool:
    url = urlsplit(base_url or DEFAULT_BASE_URL)
    return (
        url.scheme == "https"
        and (url.hostname or "").removesuffix(".") in NACE_HOSTS
        and url.port in (None, 443)
    )


def _is_openrouter(base_url: str | None) -> bool:
    if not base_url:
        return False
    return (urlsplit(base_url).hostname or "").removesuffix(".") == "openrouter.ai"


def _blank_base_url_is_default(base_url: str | None) -> str | None:
    # An empty NACE_BASE_URL (common in CI and .env files) means "use the default".
    value = base_url.strip() or None if base_url is not None else None
    if value is not None:
        parsed = urlsplit(value)
        if parsed.username is not None or parsed.password is not None:
            message = "base_url must not contain userinfo; pass credentials using api_key."
            raise ValueError(message)
    return value


def _set_user_agent(request: httpx.Request) -> None:
    request.headers["User-Agent"] = CLIENT_NAME
    origin = (
        request.url.scheme,
        request.url.host.removesuffix("."),
        request.url.port,
    )
    # HTTPX carries extensions to redirect requests. Bind credentials to the
    # first request's origin, including HTTPS upgrades and other Nace hosts.
    original_origin = request.extensions.setdefault("open_webui_nace.original_origin", origin)
    if origin != original_origin:
        request.headers.pop("Authorization", None)
        request.headers.pop("Cookie", None)
        request.headers.pop("x-vercel-protection-bypass", None)
        request.headers.pop("x-vercel-set-bypass-cookie", None)
    # Check the final request URL, including redirected requests and custom clients.
    # Older nace-sdk versions add this environment token for every destination.
    if not _is_nace_destination(str(request.url)):
        request.headers.pop("x-vercel-protection-bypass", None)
        request.headers.pop("x-vercel-set-bypass-cookie", None)
