FROM python:3.13-slim

# Snapshot baked into the image. Local builds use the bge-m3 index; Azure builds pass
# --build-arg INDEX_DIR=data/index/A (1536-d text-embedding-3-small).
ARG INDEX_DIR=data/index/current

WORKDIR /app
COPY backend/pyproject.toml backend/README.md ./backend/
COPY backend/eki ./backend/eki
RUN pip install --no-cache-dir ./backend

COPY ${INDEX_DIR}/ ./data/index/current/
COPY evaluation/configs ./evaluation/configs
COPY frontend/dist ./frontend/dist

ENV EKI_INDEX_DIR=/app/data/index/current
ENV EKI_CONFIG=/app/evaluation/configs/A.yaml
ENV EKI_FRONTEND_DIR=/app/frontend/dist
ENV PYTHONUNBUFFERED=1

ENTRYPOINT ["eki"]
CMD ["--help"]
