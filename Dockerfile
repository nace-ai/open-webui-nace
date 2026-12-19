FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.9.26 /uv /bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.12-slim
LABEL org.opencontainers.image.source="https://github.com/nace-ai/open-webui-nace" \
      org.opencontainers.image.description="Open WebUI document extraction engine: scanned PDFs, Office files and spreadsheets to Markdown with OCR, tables and page citations" \
      org.opencontainers.image.licenses="MIT"
RUN useradd --create-home --uid 10001 adapter
COPY --from=build /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PORT=8000
USER adapter
EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=35s --start-period=20s \
  CMD python -c "import os,urllib.request;urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/health',timeout=30)"
CMD ["open-webui-nace"]
