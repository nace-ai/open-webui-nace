"""Settings, read once from the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _extensions(raw: str) -> frozenset[str]:
    parts = raw.replace(",", " ").split()
    return frozenset(part.strip().lower().lstrip(".") for part in parts if part.strip())


#: Plain text and source code: returned as one entry without calling NDI.
DEFAULT_LOCAL_TEXT_EXTENSIONS = (
    "txt log text rst tex py pyi ipynb js mjs cjs ts tsx jsx java kt kts scala groovy c h cc "
    "cpp cxx hpp hh cs go rs rb php pl pm swift m mm dart lua r jl sh bash zsh fish ps1 bat "
    "cmd sql graphql gql proto yaml yml toml ini cfg conf properties env css scss sass less "
    "vue svelte astro xml xsd svg dockerfile makefile mk gradle cmake tf hcl diff patch"
)
#: Types Parse reads for structure even though they are text: never kept local.
PARSE_TEXT_EXTENSIONS = frozenset(
    {"md", "markdown", "html", "htm", "json", "csv", "tsv", "eml", "msg", "mbox"}
)
#: NDI no longer takes new audio or video; refused with 415 before any upload.
MEDIA_EXTENSIONS = _extensions(
    "mp3 wav m4a aac flac ogg oga opus wma aiff amr mp4 m4v mov avi mkv webm wmv flv mpeg mpg 3gp"
)

PARSE_MODES = ("low", "medium", "high")


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    value = int(raw)
    if value <= 0:
        raise ValueError(f"{name} must be a positive integer.")
    return value


@dataclass(frozen=True)
class Settings:
    """Adapter settings. `from_env` is the only constructor the app uses."""

    adapter_api_key: str
    nace_api_key: str | None = None
    nace_base_url: str | None = None
    workspace_id: str | None = None
    parse_mode: str = "low"
    parse_timeout_seconds: int = 300
    max_file_size_mb: int = 64
    local_text_extensions: frozenset[str] = field(
        default_factory=lambda: _extensions(DEFAULT_LOCAL_TEXT_EXTENSIONS)
    )

    @property
    def max_file_bytes(self) -> int:
        """The size limit in bytes."""
        return self.max_file_size_mb * 1024 * 1024

    @classmethod
    def from_env(cls) -> Settings:
        """Read and check the settings.

        Raises:
            ValueError: A required setting is missing or a value is invalid.

        """
        adapter_key = os.environ.get("ADAPTER_API_KEY", "").strip()
        if not adapter_key:
            raise ValueError(
                "ADAPTER_API_KEY is required: Open WebUI sends it as "
                "EXTERNAL_DOCUMENT_LOADER_API_KEY."
            )
        mode = os.environ.get("NACE_PARSE_MODE", "low").strip().lower() or "low"
        if mode not in PARSE_MODES:
            raise ValueError(f"NACE_PARSE_MODE must be one of {', '.join(PARSE_MODES)}.")
        local = os.environ.get("LOCAL_TEXT_EXTENSIONS")
        return cls(
            adapter_api_key=adapter_key,
            nace_api_key=os.environ.get("NACE_API_KEY"),
            nace_base_url=os.environ.get("NACE_BASE_URL"),
            workspace_id=os.environ.get("NACE_WORKSPACE_ID", "").strip() or None,
            parse_mode=mode,
            parse_timeout_seconds=_int("PARSE_TIMEOUT_SECONDS", 300),
            max_file_size_mb=_int("MAX_FILE_SIZE_MB", 64),
            local_text_extensions=(
                _extensions(local)
                if local is not None
                else _extensions(DEFAULT_LOCAL_TEXT_EXTENSIONS)
            ),
        )
