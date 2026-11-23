FROM python:3.13-slim

WORKDIR /app
COPY backend/pyproject.toml backend/README.md ./backend/
COPY backend/eki ./backend/eki
RUN pip install --no-cache-dir ./backend

# Read-only index snapshot baked into the image (built beforehand with `eki ingest`, §3.2 of the CdC)
COPY data/index/current ./data/index/current
ENV EKI_INDEX_DIR=/app/data/index/current

ENTRYPOINT ["eki"]
CMD ["--help"]
