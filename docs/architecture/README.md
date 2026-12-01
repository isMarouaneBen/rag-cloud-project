# Architecture Diagram — Enterprise Knowledge Intelligence

This directory contains the full architecture diagram generated with the `stack-diagram` skill.

## Files
- `eki-rag-architecture.html` — self‑contained HTML source (includes light and dark themes, title, legend, footer). Generated via `.agents/skills/stack-diagram/scripts/build.py`.
- `eki-rag-architecture.png` — light‑theme full‑page render (4200 × 3374 px, scale 2).
- `eki-rag-architecture-dark.png` — dark‑theme full‑page render.

## How the diagram was built
1. The HTML template was copied from `.agents/skills/stack-diagram/assets/template.html` and filled with groups, nodes, edges and legend using `%%ICON_*%%` tokens from `/tmp/opencode/eki-arch/icons/`.
2. Icons were fetched with `.agents/skills/stack-diagram/scripts/fetch_icons.py` (devicon / lucide / Azure Architecture Icons).
3. The HTML was built with `.agents/skills/stack-diagram/scripts/build.py` (base64‑encoded fonts and data‑URI icons).
4. PNGs were rendered with `.agents/skills/stack-diagram/scripts/render_png.py` (Playwright + Chromium, `--full-page --scale 2`).

## Diagram overview
The diagram visualises the end‑to‑end request flow, ingestion, evaluation pipeline, IaC/deployment and Azure services for the **Enterprise Knowledge Intelligence** RAG system. It covers:
- Client → Nginx → FastAPI → JWT‑auth / ACL‑first hybrid retrieval → FAISS + BM25 → RRF → LLM rerank → context packing → QA with citations → Azure OpenAI.
- Ingestion: corpus → parsers → chunker → embedder → FAISS per scope + manifest/report.
- Evaluation: configs A/B, golden set 30 questions, RAGAS + deterministic metrics, quality gate, GitHub Actions CI.
- Deployment: Terraform + Ansible on Azure VM, Docker containers, nginx reverse‑proxy, Azure OpenAI (chat & embeddings), Key Vault, Blob Storage, Monitor, ACR, Container Apps.
- Branch / env constraints, reranker fallback behaviour, etc.

The diagram is deliberately split into light and dark themes; the HTML toggles between them. The PNGs are single‑theme full‑page captures.

## Regenerating
```bash
# 1. Install Playwright + fonts (already in .venv)
# 2. Build HTML
python3 .agents/skills/stack-diagram/scripts/build.py docs/architecture/architecture.draft.html /tmp/opencode/eki-arch/icons docs/architecture/eki-rag-architecture.html --fonts .agents/skills/stack-diagram/assets/fonts
# 3. Render PNGs (light + dark)
.venv/bin/python .agents/skills/stack-diagram/scripts/render_png.py docs/architecture/eki-rag-architecture.html docs/architecture/eki-rag-architecture.png --scale 2 --full-page
.venv/bin/python .agents/skills/stack-diagram/scripts/render_png.py docs/architecture/eki-rag-architecture.html docs/architecture/eki-rag-architecture-dark.png --scale 2 --full-page --single
```
(Replace `architecture.draft.html` with the actual draft file name you edit.)

## Source
The raw draft that was edited is at `/tmp/opencode/eki-arch/architecture.draft.html` (not committed).
