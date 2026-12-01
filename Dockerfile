# Stage 1: frontend (Vite + React) -> /src/frontend/dist
FROM node:24-alpine AS frontend
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# Stage 2: API + CLI, index snapshot baked in, frontend served from the same process
FROM python:3.13-slim

# Snapshot baked into the image. Local builds use the bge-m3 index; Azure builds pass
# --build-arg INDEX_DIR=data/index/A (1536-d text-embedding-3-small).
ARG INDEX_DIR=data/index/current

WORKDIR /app
COPY backend/pyproject.toml backend/README.md ./backend/
COPY backend/eki ./backend/eki
RUN pip install --no-cache-dir ./backend

# Experiment configs reference ../providers/<profile>.yaml relative to the config file.
COPY evaluation/configs ./evaluation/configs
COPY evaluation/providers ./evaluation/providers

# Read-only index snapshot (§3.2): build it first with
#   python ingestion/build_index.py --config evaluation/configs/A.yaml --out data/index/current
# (add --providers evaluation/providers/local.yaml for an Ollama image; the API refuses a
# snapshot whose embedding model differs from the active provider profile).
COPY ${INDEX_DIR}/ ./data/index/current/
COPY --from=frontend /src/frontend/dist ./frontend/dist

ENV EKI_INDEX_DIR=/app/data/index/current \
    EKI_CONFIG=/app/evaluation/configs/production.yaml \
    EKI_PROVIDERS=/app/evaluation/providers/azure.yaml \
    EKI_FRONTEND_DIR=/app/frontend/dist \
    EKI_ENV=prod \
    PYDANTIC_AI_NO_BANNER=1

EXPOSE 8000
# EKI_JWT_SECRET (and EKI_DEMO_PASSWORD_*) must come from the environment / Key Vault.
ENTRYPOINT ["eki"]
CMD ["serve", "--host", "0.0.0.0", "--port", "8000"]
