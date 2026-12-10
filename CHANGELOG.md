# Changelog

## 0.2.0

The first public release. Behavior is the same as the last 0.1.0 build; the version moves so public builds can be
told apart from earlier private ones in the `X-Nace-Client` header.

- A zero-retention job still running when the 60-second create wait ends, with no 24-hour result hold, is deleted at
  once, which cancels it uncharged, and the adapter answers `504` (`result_not_retained`). Before, NDI billed the job
  once it finished although its result could not be read. A result delivered to your own storage
  (`result_download_url`) is still waited for.
- When NDI answers `503` (`job_pending`) and the upload has to be kept, the message names the call that deletes a
  file in a named workspace (`workspaces.files.delete`), as `langchain-nace` 0.2.1 does.
- Docs: a quickstart for Docker and Docker Compose at the top of the README, and CONTRIBUTING.md, SECURITY.md and this
  changelog.

## 0.1.0

The first release, built privately.

- A FastAPI service for Open WebUI's External content extraction engine (`PUT /process`, `GET /health`), tested with
  Open WebUI v0.14.0.
- Uploads each file to Nace's document service, parses it with page chunking and Markdown tables, downloads the full
  text of truncated results, and deletes the job and the upload on every path.
- One entry per page with a 0-based `metadata.page`, so Open WebUI cites the right page. Plain text and code stay
  local, with no NDI call.
- Audio and video are refused with `415`; NDI's errors keep their code.
- Zero retention: `NACE_WORKSPACE_ID` is required and checked at start-up.
- A container image, `ghcr.io/nace-ai/open-webui-nace`, published from version tags.
