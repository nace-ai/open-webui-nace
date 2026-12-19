# Changelog

## 0.2.4

No change to the adapter's behavior; the version moves so the image carries the new description (CON-625).

- The image's `org.opencontainers.image.description` label and the package description lead with the task: an Open
  WebUI document extraction engine that turns scanned PDFs, Office files and spreadsheets into Markdown with OCR,
  tables and page citations.

## 0.2.3

No change to the adapter's behavior; the version moves so the image matches the docs that ship with it.

- Docs: corrects the 0.2.2 entry. A `query_chat_files` citation keeps the page only when `page` is listed in Open
  WebUI's `RETRIEVAL_SOURCE_METADATA_KEYS`, which is empty by default: its chunks go through `filter_source_metadata`
  (`tools/builtin.py`, the same in v0.14.0 and v0.14.1). So by default neither file tool's citation has a page, as
  0.2.1 said. The advice to turn on Preload files is unchanged.

## 0.2.2

No change to the adapter's behavior; the version moves so the image matches the docs that ship with it.

- Docs: narrower reason for the Preload files step. Of Open WebUI's file tools, a `query_chat_files` citation keeps
  the page; a `view_file` citation has none and opens the file on page 1 (`utils/middleware.py`,
  `get_citation_source_from_tool_result`, the same in v0.14.0 and `dev`). The 0.2.1 entry below said all their
  sources carry no page. The advice is unchanged.

## 0.2.1

No change to the adapter's behavior; the version moves so the image matches the docs that ship with it.

- Docs: in Open WebUI v0.14.0 a citation opens the file on its page only when the model's **Preload files**
  capability is on; otherwise the model searches files with Open WebUI's file tools, whose sources carry no page. The
  README says how to turn it on, and `examples/docker-compose.yml` sets it with `DEFAULT_MODEL_METADATA`. The adapter
  is unchanged.

## 0.2.0

The first public release.

- A FastAPI service for Open WebUI's External content extraction engine (`PUT /process`, `GET /health`), tested with
  Open WebUI v0.14.0, and a container image, `ghcr.io/nace-ai/open-webui-nace`.
- Uploads each file to Nace's document service, parses it with page chunking and Markdown tables, downloads the full
  text of truncated results, and deletes the job and the upload on every path.
- One entry per page with a 0-based `metadata.page`, so Open WebUI cites the right page. Plain text and code stay
  local, with no NDI call.
- Audio and video are refused with `415`; NDI's errors keep their code.
- Zero retention: `NACE_WORKSPACE_ID` is required and checked at start-up. A job still running when the 60-second
  create wait ends, with no 24-hour result hold, is deleted at once, which cancels it uncharged, and the adapter
  answers `504` (`result_not_retained`). A result delivered to your own storage (`result_download_url`) is still
  waited for.
- When NDI answers `503` (`job_pending`) and the upload has to be kept, the message names the call that deletes it,
  including `workspaces.files.delete` for a file in a named workspace, as `langchain-nace` 0.2.1 does.

## 0.1.0

Not released. Private development builds identified themselves as `open-webui-nace/0.1.0` in the `X-Nace-Client`
header; 0.2.0 moves the version so public builds can be told apart from them.
