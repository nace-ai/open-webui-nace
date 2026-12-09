"""Run the adapter: `python -m open_webui_nace` (or the `open-webui-nace` script)."""

from __future__ import annotations

import logging
import os

import uvicorn


def main() -> None:
    """Start uvicorn on HOST:PORT (default 0.0.0.0:8000)."""
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    uvicorn.run(
        "open_webui_nace.app:create_app",
        factory=True,
        host=os.environ.get("HOST", "0.0.0.0"),  # noqa: S104 - a container service
        port=int(os.environ.get("PORT", "8000")),
        log_level=os.environ.get("LOG_LEVEL", "info").lower(),
        access_log=False,
    )


if __name__ == "__main__":
    main()
