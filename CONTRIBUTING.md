# Contributing

Use [GitHub Issues](https://github.com/nace-ai/open-webui-nace/issues) for bugs and proposals. Include the adapter
version, your Open WebUI version, the adapter's log line for the upload (`process ext=... status=...`), expected
behavior, and a small synthetic file that shows the problem. Never include API keys, adapter keys or real documents.
Report security problems as [SECURITY.md](SECURITY.md) describes, not in an issue.

## Local checks

Clone the repository and follow [Develop](README.md#develop). The unit tests run the adapter against recorded NDI
responses (`tests/recorded/`) and a fake NDI (`tests/fakes.py`); a passing unit test is not a live check against
NDI or Open WebUI. The live tests (`pytest -m live`) need a Nace API key and are billed; a pull request doesn't need
them. CI runs the commands in [.github/workflows/ci.yml](.github/workflows/ci.yml).

## Pull requests

Keep the change focused, explain the behavior it changes and list the checks you actually ran, including any you
skipped. Update the README when a setting, an error status or an entry's metadata changes, and add a line to
[CHANGELOG.md](CHANGELOG.md).

- Keep every upload and job deleted on every path, including errors and timeouts.
- Never log file names, file text or keys.
- `_ndi.py` and `errors.py` follow [`langchain-nace`](https://github.com/nace-ai/langchain-nace); a fix there
  usually belongs in both.
- Use synthetic fixtures. `scripts/make_fixtures.py` builds the ones in `tests/fixtures`.
