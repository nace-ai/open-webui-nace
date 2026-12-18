<p align="center">
  <a href="https://nace.ai"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/nace-logo-white.svg"><img src="docs/assets/nace-logo-black.svg" alt="Nace" height="40"></picture></a>
</p>

<h1 align="center">open-webui-nace</h1>

<p align="center"><b>Page-accurate document parsing for Open WebUI, powered by Nace Document Intelligence.</b></p>

<p align="center">
  <a href="https://github.com/nace-ai/open-webui-nace/actions/workflows/ci.yml"><img src="https://github.com/nace-ai/open-webui-nace/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="MIT license"></a>
</p>

Use [Nace Document Intelligence](https://console.nace.ai/docs/perception/parse) (NDI) Parse as the document
extraction engine of [Open WebUI](https://github.com/open-webui/open-webui).

## What it does

Open WebUI's **External** engine sends every upload to one HTTP endpoint. This adapter is that endpoint.

- It parses each upload with NDI and answers with **one entry per page**, so a citation opens the file on the page
  an answer came from (with [Preload files](#three-things-to-know) on).
- NDI reads scanned and digital PDFs, Word, spreadsheets (including CSV and Parquet), presentations, images, HTML,
  email, Visio, Markdown and JSON.
- Plain text and source code are not sent to NDI: the adapter returns them as they are, free.
- Every upload and job is deleted from Nace before the adapter answers.

Tested with **Open WebUI v0.14.0**. The external-engine contract can change between Open WebUI releases.

[Quickstart](#quickstart) · [Settings](#settings) · [How it works](#how-it-works) · [Errors](#errors) ·
[Limits and timing](#size-limit-and-timeouts) · [Cost](#cost) · [Data retention](#data-retention) ·
[Develop](#develop)

## Use it for

- [Convert scanned PDFs to Markdown with OCR, keeping dense tables as Markdown tables and every block's page](https://console.nace.ai/docs/tasks/scanned-pdf-to-markdown),
  so Open WebUI can answer from scans and cite the page

The same Nace API key also works outside Open WebUI:

- [Extract invoice fields (vendor, dates, totals, line items) from PDFs into JSON, with the page and region each value came from](https://console.nace.ai/docs/tasks/extract-invoice-data)
- [Give Claude Code, Cursor or Codex an MCP server that parses PDFs to Markdown and extracts structured data into a JSON Schema](https://console.nace.ai/docs/tasks/mcp-server-pdf-parsing)

## Quickstart

You need a Nace API key from [console.nace.ai](https://console.nace.ai) and an adapter key: a long random string
that Open WebUI sends to the adapter, for example `openssl rand -hex 32`. Your Nace API key stays inside the adapter
and never goes into Open WebUI.

### Docker

```sh
docker run -d --name open-webui-nace -p 8000:8000 \
  -e NACE_API_KEY=nace_sk_... \
  -e ADAPTER_API_KEY=<the adapter key> \
  ghcr.io/nace-ai/open-webui-nace:0.2.3
```

Then point Open WebUI at it. In **Admin Settings › Documents**, set **Content Extraction Engine** to **External**,
the URL to the adapter (`http://open-webui-nace:8000` on a shared Docker network) and the API key to the adapter
key. Or set the environment variables:

```sh
CONTENT_EXTRACTION_ENGINE=external
EXTERNAL_DOCUMENT_LOADER_URL=http://open-webui-nace:8000
EXTERNAL_DOCUMENT_LOADER_API_KEY=<the adapter key>
```

### Docker Compose

[`examples/docker-compose.yml`](examples/docker-compose.yml) runs Open WebUI and the adapter together, already
wired, with Preload files on. Put `NACE_API_KEY` and `ADAPTER_API_KEY` in a `.env` file next to it, then:

```sh
docker compose -f examples/docker-compose.yml up -d
```

Open WebUI is then at http://localhost:3000.

### Check it

Upload a PDF of a few pages in a chat and ask about something on its second page. Click the citation next to the
answer: the file opens on page 2. The citation's label shows the file name, not the page. The adapter logs one line
per upload (`process ext=pdf ... route=parse status=200 entries=N`); no line means Open WebUI did not call it. If the
file opens on page 1, check that Preload files is on.

### Three things to know

- **Save the key, or nothing happens.** Open WebUI sends uploads to the adapter only when **both** the URL and the
  API key are saved. If the engine is set to External but no key is saved, Open WebUI silently falls back to its
  built-in loaders and never calls the adapter. The adapter reads the key as `ADAPTER_API_KEY`; Open WebUI sends it
  as `EXTERNAL_DOCUMENT_LOADER_API_KEY`.
- **Page citations for short files.** Open WebUI v0.14.0 puts a file whose text is 50,000 characters or less into
  the prompt whole (`RAG_FULL_TEXT_THRESHOLD`, default `50000`), and then cites only the file name, without a page.
  The answer is still drawn from the parsed text. To get page citations for short files too, set
  `RAG_FULL_TEXT_THRESHOLD` to `0` (**Admin Settings › Documents**, or the environment variable). The Compose
  example does this.
- **Turn on Preload files, or a citation can open on page 1.** In v0.14.0 a model reads uploaded files with Open
  WebUI's built-in file tools unless its **Preload files** capability is on. Their citations carry no page by default:
  a `view_file` citation never has one, and a `query_chat_files` citation keeps it only when `page` is listed in
  Open WebUI's `RETRIEVAL_SOURCE_METADATA_KEYS`, which is empty by default. Without a page, the citation opens the
  file on page 1. With Preload files on, Open WebUI retrieves the pages before the model answers, each source keeps
  its page, and the model keeps its other tools. Turn it on in **Admin Settings › Models ›
  Model Defaults › Model Capabilities › Features** and click **Save**. The switch can look on before it has ever been
  saved; if it does, switch it off and on again, then save. A model whose own capabilities were saved keeps its own
  value. On a new instance, `DEFAULT_MODEL_METADATA='{"capabilities": {"file_context": true}}'` does the same; Open
  WebUI reads it on the first start only. The Compose example sets it. Function Calling set to **Legacy** (**Model
  Defaults › Model Parameters**) also gives page citations, but moves every tool to prompt-based calling.

The adapter checks the Nace key at start-up (`GET /v1/account`) and exits if it is refused. `GET /health` repeats
that check without parsing anything.

## Settings

| Variable | Default | What it does |
| --- | --- | --- |
| `NACE_API_KEY` | required | Your Nace API key. |
| `ADAPTER_API_KEY` | required | The key Open WebUI must send (`EXTERNAL_DOCUMENT_LOADER_API_KEY`). |
| `NACE_PARSE_MODE` | `low` | Parse effort: `low`, `medium` or `high`. Higher effort costs more per page. |
| `NACE_WORKSPACE_ID` | unset | Upload into this workspace instead of the account's upload space. Required on a zero-retention account. |
| `PARSE_TIMEOUT_SECONDS` | `300` | Deadline for one document: upload, parse and download. Past it the job is cancelled (uncharged) and Open WebUI gets `504`. |
| `MAX_FILE_SIZE_MB` | `64` | Larger uploads are refused with `413` before anything is sent to Nace. See [Size limit](#size-limit-and-timeouts). |
| `LOCAL_TEXT_EXTENSIONS` | plain text and code | Space- or comma-separated extensions returned as they are, without NDI. The default covers `txt`, `py`, `js`, `ts`, `java`, `go`, `rs`, `sql`, `yaml`, `xml` and about 90 more ([`config.py`](src/open_webui_nace/config.py)). |
| `NACE_BASE_URL` | `https://console.nace.ai` | API root. |
| `HOST`, `PORT`, `LOG_LEVEL` | `0.0.0.0`, `8000`, `INFO` | Server settings. |

## How it works

What happens to an upload:

1. The adapter checks Open WebUI's key and the size limit.
2. **Plain text and code stay local.** A file whose extension is in `LOCAL_TEXT_EXTENSIONS`, or any other `text/*`
   file that is valid UTF-8, comes back as one entry and costs nothing. Markdown, HTML, JSON, CSV, TSV and email
   always go to Parse, which reads their structure and tables. Audio and video are refused with `415`: NDI no longer
   takes them.
3. **Upload.** The file goes straight to Nace's document service under `open-webui-nace/<random>/<original name>`.
4. **Parse** at `NACE_PARSE_MODE`, one chunk per page, tables as Markdown.
5. **Full text of large results.** A result over 1 MiB comes back from Parse as a preview. The adapter downloads the
   full text before answering: a workbook's sheets one by one, a document's full content when its page chunks are
   shorter than it.
6. **Clean up, always.** The job and the uploaded file are deleted before the adapter answers, also after an error
   or a timeout.
7. **Answer.** One entry per page, in order. Empty pages are dropped; a document with no text at all is `422`.

Each entry's `metadata` holds `page` (0-based: Open WebUI's viewer opens on `page + 1`), `page_label` (1-based, as
text), `page_count`, `ndi_job_id` and `ndi_lane`. A truncated workbook's entries also carry `ndi_sheet`. Each entry
ends with a newline, so pages stay apart when Open WebUI joins them in full-context mode.

### Which files get page citations

With page chunking, as of 2026-12-09:

| NDI lane | Files | Entries |
| --- | --- | --- |
| `pdf` | PDF, digital or scanned | One per page |
| `document` | Word | One per page |
| `presentation` | PowerPoint | One per slide |
| `image` | PNG, JPEG and other images | One per page (one for a single image) |
| `spreadsheet` | Excel, CSV, Parquet | One for the whole workbook, no page. Large workbooks: one per sheet, no page |
| `html`, `email`, `markdown`, `json` | | One, no page |

## Errors

Open WebUI shows the adapter's answer in its upload error. The body is `{"error": {"code": ..., "message": ...}}`,
with NDI's code and message when NDI refused the file.

| Status | When |
| --- | --- |
| `401` | Open WebUI sent the wrong adapter key, or NDI refused the Nace key. |
| `402` | The Nace account is out of credit. |
| `413` | The file is over `MAX_FILE_SIZE_MB`, or over NDI's own limit. |
| `415` | Audio or video, or a type NDI does not read (`unsupported_file_type`). |
| `422` | NDI could not read the file, or it has no text. |
| `502` | NDI failed or could not be reached. |
| `504` | The document took longer than `PARSE_TIMEOUT_SECONDS`, or a zero-retention result was not kept (see [Data retention](#data-retention)). |

## Size limit and timeouts

Time for one document as Open WebUI waits for it: upload, parse, any full-text download and clean-up. Timed on
2026-12-09 against console.nace.ai at `low` effort, one run per file, each file with unique content so no result
came from cache. Times vary with load.

| File | Size | Time |
| --- | --- | --- |
| Digital PDF, 1 page | 2 KB | 6.5 s |
| Digital PDF, 10 pages | 19 KB | 7.3 s |
| Digital PDF, 100 pages | 182 KB | 11.6 s |
| Digital PDF, 400 pages | 0.7 MB | 21.4 s |
| Digital PDF, 1,000 pages | 1.8 MB | 41.4 s |
| Scanned PDF, 1 page | 0.5 MB | 6.0 s |
| Scanned PDF, 20 pages | 9.1 MB | 10.0 s |
| Scanned PDF, 50 pages | 22.8 MB | 13.2 s |
| Scanned PDF, 100 pages | 45.5 MB | 19.9 s |
| Scanned PDF, 150 pages | 68.4 MB | 26.0 s |
| PowerPoint, 5 slides | 32 KB | 9.6 s |
| PowerPoint, 100 slides | 127 KB | 30.7 s |
| PowerPoint, 300 slides | 327 KB | 71.8 s |
| Excel, 10,000 rows | 0.3 MB | 7.9 s |
| Excel, 25,000 rows | 0.7 MB | 10.9 s |
| Excel, 40,000 rows | 1.1 MB | fails in NDI (`422`) |

All rows: [`measurements/parse-times.csv`](measurements/parse-times.csv), made by
[`scripts/measure.py`](scripts/measure.py).

The page or slide count sets the time, not the byte size: about 0.03 s per digital PDF page, 0.13 s per scanned
page and 0.21 s per slide, after about 6 s of fixed cost.

- **Size limit.** `MAX_FILE_SIZE_MB` defaults to 64: every file measured up to 68 MB finished in under 30 s.
  Larger files are likely to work too (files of 32 MiB or more are uploaded in parts), but they were not measured. Open
  WebUI's own limits (`FILE_MAX_SIZE`, `KNOWLEDGE_MAX_FILE_SIZE`) apply first.
- **Excel workbooks over about 1 MB** (between 25,000 and 40,000 rows of five columns) currently fail inside NDI
  with `invalid_request: Cannot bound this funded input: the file could not be read`. A 1.6 MB CSV with 30,000 rows
  parsed.
- **Proxies.** Open WebUI v0.14.0 waits for the adapter without a timeout of its own, and processes uploads in the
  background, so the browser is not kept waiting. A reverse proxy *between Open WebUI and the adapter* usually has
  one: nginx's `proxy_read_timeout` is 60 s, which the 300-slide deck exceeded. Set it to at least
  `PARSE_TIMEOUT_SECONDS` (300 s). Without a proxy there is nothing to raise.

## Cost

Parse bills per page, at the effort you choose. At `low`, the default, the jobs above were billed $0.0035 per page
(pricing version `retail-2026-11-16-v3`). Spreadsheets are billed by size, not by sheet: a 1.6 MB CSV was billed 301
units ($1.05). Current prices are on the [pricing page](https://console.nace.ai/docs/perception/pricing). Failed,
cancelled and timed-out jobs are free, and text and code files kept local cost nothing.

Once the External engine is set, every upload by every user goes through Parse. To limit what is parsed, set Open
WebUI's `ALLOWED_FILE_EXTENSIONS` (for example `pdf,docx,pptx,xlsx`).

## Data retention

The adapter deletes each upload and job before it answers. A deleted job stays readable by id as a record without
its result; the file and the result are gone. Read Nace's
[data retention page](https://console.nace.ai/docs/perception/data-retention) for what is kept and for how long.

**Zero retention** works with two settings:

- `NACE_WORKSPACE_ID` is required. A zero-retention account refuses uploads that name no workspace, so the adapter
  refuses to start without one. The upload is deleted from that workspace after each parse.
- Turn on the 24-hour result hold (**Settings › Data retention** on console.nace.ai). Without it, a zero-retention
  result comes back only in the create response, which waits up to 60 seconds. A document that takes longer can't
  be returned: the adapter cancels its job at once, so it is not charged, and answers `504` (`result_not_retained`)
  saying to turn on the hold. A job left to finish would be billed although nobody gets its result. On 2026-12-09
  a 400-slide deck took 92 s and came back `504`; of the files in [the timing table](#size-limit-and-timeouts),
  every PDF (up to 1,000 digital or 150 scanned pages) and decks up to 100 slides finished inside the wait; the
  300-slide deck (72 s) did not.

The adapter logs one line per upload with the file's extension, size, outcome and time, and the ids of the Nace file
and job it created and deleted. It never logs file names or text.

## Develop

```sh
uv sync
uv run pytest                                        # unit tests, on recorded NDI responses
NACE_API_KEY_LIVE=nace_sk_... uv run pytest -m live  # against console.nace.ai (billed, a few cents)
uv run ruff check . && uv run ruff format --check .
docker build -t open-webui-nace .
```

The NDI client (upload, parse, wait, cut-off content, clean-up) shares its code with
[`langchain-nace`](https://github.com/nace-ai/langchain-nace)'s `NaceDocumentLoader`: `_ndi.py` and `errors.py`
stay close to that package's, so fixes can move between the two.

`scripts/owui_exit_check.py` drives a running Open WebUI: it uploads the files in `tests/fixtures`, asks one
question per file and prints the answers and the pages Open WebUI cites.

See [CONTRIBUTING.md](CONTRIBUTING.md) to report a bug or send a change, [SECURITY.md](SECURITY.md) to report a
vulnerability, and [CHANGELOG.md](CHANGELOG.md) for releases.

## License

[MIT](LICENSE)
