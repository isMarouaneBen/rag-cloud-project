# Stage 1: frontend (Vite + React) -> /src/frontend/dist
# Base images are pinned by digest (Dependabot keeps them current, see .github/dependabot.yml).
# Runtime versions match CI and the locks (Python 3.13, Node 24): change them in all three at once.
FROM node:24-alpine@sha256:c20202e30389495313c0525dea9595a486ff2b09dda6bdf40bf95706e2498a54 AS frontend
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# Stage 2: API + CLI, index snapshot baked in, frontend served from the same process
FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

# Snapshot baked into the image; the Azure deployment passes --build-arg INDEX_DIR=data/index/A.
ARG INDEX_DIR=data/index/current

# Debian security fixes published after the pinned base image (e.g. OpenSSL), so the image
# scan does not wait for an upstream rebuild. Upgrades only: no new packages, lists removed.
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
# Third-party dependencies from the hashed lock (any tampered or unlisted wheel fails the build),
# then the eki package itself without dependency resolution.
COPY backend/requirements.lock ./backend/
RUN pip install --no-cache-dir --require-hashes -r backend/requirements.lock
COPY backend/pyproject.toml backend/README.md ./backend/
COPY backend/eki ./backend/eki
RUN pip install --no-cache-dir --no-deps ./backend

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
    PYDANTIC_AI_NO_BANNER=1 \
    PYTHONUNBUFFERED=1

# Unprivileged runtime user: the code, configs and snapshot stay root-owned and read-only to it.
RUN useradd --system --uid 10001 --create-home --shell /usr/sbin/nologin eki
USER 10001

EXPOSE 8000
# Liveness only (the process answers); readiness is /health/ready, checked by the deploy script.
HEALTHCHECK --interval=30s --timeout=3s --start-period=60s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=2)"]
# EKI_JWT_SECRET (and EKI_DEMO_PASSWORD_*) must come from the environment / Key Vault.
ENTRYPOINT ["eki"]
CMD ["serve", "--host", "0.0.0.0", "--port", "8000"]
