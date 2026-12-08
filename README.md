# Horus — Architecture Diagram Studio

A self-contained Web UI & FastAPI application built on the `stack-diagram` and `export_svg.py` pipeline that lets you connect **any custom LLM provider** (in **OpenAI format** or **Anthropic format**) and produces **every output format on every request**:

- `diagram.html` — self-contained interactive HTML with inlined fonts (`Geist` + `JetBrains Mono`) and base64 icons
- `diagram.png` & `diagram-dark.png` — 2x headless Chromium renders (light & dark themes)
- `diagram.svg` & `diagram-dark.svg` — pure, self-contained vector SVGs (light & dark themes)
- `diagram.md` — structured Markdown architecture report with image previews, component table, and connection table
- `spec.json` & `bundle.zip` — editable diagram spec and one-click ZIP export
- **Iterative Memory / Refine Mode** (`v1 → v2 → v3`) — follow-up adjustment prompts automatically pass the current diagram's `spec.json` and revision prompt history to the LLM (OpenAI & Anthropic formats), preserving unaffected components while tracking full version lineage.
- **Reference Images (Multimodal Vision)** — attach up to 4 reference images (upload, drag & drop, or paste from clipboard) so vision-capable OpenAI & Anthropic models can extract or refine architectures directly from sketches or screenshots.

---

## Quick Start

```bash
# 1. Install dependencies (already synced if .venv exists)
uv sync

# 2. Optional: configure defaults in .env
cp .env.example .env

# 3. Start the studio server (default: http://127.0.0.1:8080)
./run.sh
```

Then open [http://127.0.0.1:8080](http://127.0.0.1:8080) in your browser.

---

## Run with Docker

Run Horus in a single command (includes Python, Playwright, headless Chromium, bundled fonts, and persistent `outputs/`):

```bash
# Optional: create .env for default provider/key
cp .env.example .env

# Build and start in the background
docker compose up -d --build
```

Or build and run with plain `docker`:

```bash
docker build -t horus:latest .
docker run -d --name horus --init --shm-size=1g -p 8080:8080 \
  -v "$(pwd)/outputs:/app/outputs" \
  -e LLM_PROVIDER_FORMAT=openai \
  -e LLM_BASE_URL=https://api.openai.com/v1 \
  -e LLM_API_KEY=your_key_here \
  -e LLM_MODEL=gpt-4.1-mini \
  horus:latest
```

Horus works both with `.env` / environment defaults and with any OpenAI- or Anthropic-format provider configured directly in the browser UI.

---

## Custom LLM Providers

You can configure or switch providers directly in the sidebar per request (or save multiple profiles in browser `localStorage`):

### 1. OpenAI Format (`/chat/completions`)
- **OpenAI**: `https://api.openai.com/v1` · model `gpt-4.1-mini`
- **OpenRouter**: `https://openrouter.ai/api/v1` · model `anthropic/claude-3.5-sonnet`
- **Ollama (local)**: `http://localhost:11434/v1` · model `qwen2.5-coder:14b`
- **Custom OpenAI-compatible proxy / vLLM / LiteLLM / DeepSeek / Groq**: enter your base URL (with or without `/chat/completions`), optional API key, and optional custom JSON headers.

### 2. Anthropic Format (`/v1/messages`)
- **Anthropic**: `https://api.anthropic.com` · model `claude-3-5-sonnet-latest`
- **Custom Anthropic-compatible gateway / Claude proxy / Bedrock/Vertex Anthropic proxy**: enter your base URL (supports base root, `/v1`, or full `/v1/messages`), `x-api-key`, `anthropic-version` header (`2023-06-01`), and optional extra headers.

---

## API Endpoints

- `GET /api/health` — runtime & Playwright status
- `GET /api/config/defaults` — non-secret `.env` defaults
- `POST /api/llm/test` — verify custom OpenAI or Anthropic provider connectivity
- `POST /api/generate` — generate diagram & materialize all formats (`outputs/<id>/`). Pass `parent_generation_id` (and optional `base_spec`) to refine an existing diagram with full memory context.
- `POST /api/rerender` — re-render all formats from edited `DiagramSpec` JSON without calling an LLM
- `GET /api/generations` — list generated diagrams
- `GET /api/generations/{id}` — get generation record, spec, revision history, and Markdown
- `GET /api/generations/{id}/lineage` — list all versions (`v1 → v2 → ...`) sharing the same root diagram
- `GET /api/generations/{id}/files/{filename}` — serve or download (`?download=1`) individual artifacts
- `GET /api/generations/{id}/references/{ref_name}` — serve saved reference images attached to a generation
- `GET /api/generations/{id}/bundle.zip` — download all artifacts as a ZIP archive
- `DELETE /api/generations/{id}` — delete a generation folder

---

## Running Tests

```bash
uv run pytest -v tests/test_pipeline.py
```
