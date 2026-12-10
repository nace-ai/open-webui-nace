"""Open WebUI external document loader backed by Nace Document Intelligence (NDI) Parse."""

from open_webui_nace._version import __version__
from open_webui_nace.app import create_app

__all__ = ["__version__", "create_app"]
