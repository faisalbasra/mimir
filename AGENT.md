# Mimir — Agent Reference

> Read this before writing any code. It covers every layer of the system so you don't have to guess.

---

## What Mimir Is

A self-hosted, AI-powered second brain. It **captures** anything (notes, URLs, files, email, voice, clipboard), **processes** it through a 7-stage pipeline, **links** ideas automatically, and **resurfaces** relevant knowledge proactively. It is NOT a chatbot — there is no conversation loop. The agent runs on a schedule.

---

## Deployment Target

**Raspberry Pi 5 (ARM64) via Portainer.** No local GPU, no Ollama. All AI goes through external APIs:
- **LLM (extract/reason)**: OpenRouter (`https://openrouter.ai/api/v1`)
- **Embeddings (primary)**: OpenRouter free model `nvidia/nemotron-3-embed-1b:free`
- **Embeddings (fallback)**: NVIDIA Build (`https://integrate.api.nvidia.com/v1`) — same model ID, triggered automatically if OpenRouter embed fails

---

## Ports

| Service | Internal | External |
|---------|----------|----------|
| Backend (FastAPI) | 8000 | 3080 |
| Frontend (nginx) | 80 | 3081 |
| Ollama | — | removed |

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend | Python 3.12+, FastAPI, httpx, APScheduler |
| Frontend | React + TypeScript + Vite, served by nginx |
| Vector DB | ChromaDB (embedded, no server) |
| Relational DB | SQLite + sqlite-vec |
| AI harness | Provider-agnostic abstraction (openai/anthropic/ollama) |
| Deployment | Docker Compose → Portainer |
| TUI | Textual (Python) |
| Chrome extension | Manifest V3 |

---

## Environment Variables (`.env`)

```env
# Core paths
DATA_PATH=./data
OLLAMA_MODELS_PATH=./ollama-models      # legacy, unused in openrouter preset

# Models
LLM_MODEL=openrouter/free               # or any OpenRouter model ID
EMBEDDING_MODEL=nvidia/nemotron-3-embed-1b:free

# OpenRouter (primary for both LLM and embeddings)
OPENAI_API_KEY=sk-or-v1-...            # OpenRouter key goes here
OPENAI_BASE_URL=https://openrouter.ai/api/v1

# NVIDIA Build (fallback for embeddings only)
NVIDIA_API_KEY=nvapi-...
NVIDIA_BASE_URL=https://integrate.api.nvidia.com/v1

# Active preset — drives the whole harness
HARNESS_PRESET=openrouter

# Optional
ANTHROPIC_API_KEY=
GOOGLE_API_KEY=
API_KEY=                                # protects the backend API
BRIEF_TIME=07:00                        # daily brief generation time
```

---

## AI Harness (`backend/src/harness/`)

### Key Files
- `__init__.py` — `AIOperation` enum: `embed`, `extract`, `reason`, `transcribe`
- `router.py` — `ProviderConfig`, `HarnessConfig`, `PRESETS`, `HarnessRouter`
- `providers/openai.py` — OpenAI-compatible provider (used for OpenRouter + NVIDIA Build)
- `providers/anthropic.py` — Anthropic native API
- `providers/ollama.py` — Ollama local API

### HarnessConfig Dataclass
```python
@dataclass
class HarnessConfig:
    embed: ProviderConfig       # primary embedding provider
    extract: ProviderConfig     # entity/concept extraction LLM
    reason: ProviderConfig      # Q&A / daily brief LLM
    transcribe: ProviderConfig  # voice transcription
    fallback_embed: Optional[ProviderConfig] = None  # used if embed fails
```

### openrouter Preset (current)
- All LLM ops → OpenRouter via `OpenAIProvider`
- Embed primary → OpenRouter `nvidia/nemotron-3-embed-1b:free`
- Embed fallback → NVIDIA Build (same model) if `NVIDIA_API_KEY` is set
- Fallback is triggered automatically in `HarnessRouter.embed()` on any exception

### Adding a New Preset
Add a lambda to the `PRESETS` dict in `router.py`. It receives the `Settings` object.

### Hot-Reload
Call `harness.reload(new_config)` — no restart needed. The settings API endpoint does this.

---

## Processing Pipeline (`backend/src/processing/`)

7 idempotent stages run in sequence for every captured item:

```
normalize → chunk → extract → embed → link → synthesize → index
```

| Stage | File | What it does |
|-------|------|--------------|
| normalize | `normalizer.py` | Clean text, strip HTML, detect content type |
| chunk | `chunker.py` | 400-token chunks, 50-token overlap |
| extract | `extractor.py` | LLM → entities + concepts (JSON output) |
| embed | `embedder.py` | Vector embeddings per chunk via harness |
| link | `linker.py` | Find connections to existing notes |
| synthesize | `synthesizer.py` | Generate note summary |
| index | `pipeline.py` | Store to SQLite + ChromaDB |

All stages are async. The dispatcher queues items; pipeline runs them in the background via APScheduler.

---

## Knowledge Store (`backend/src/knowledge/`)

- `database.py` — async SQLite via aiosqlite. Tables: `notes`, `concepts`, `entities`, `connections`, `tags`, `resurface_queue`, `agent_log`, `settings`
- `vector_store.py` — ChromaDB wrapper. **Critical**: embedding dimension is fixed at collection creation. Switching embedding models requires deleting `data/chroma/` and re-embedding everything.
- `document_store.py` — raw file storage in `data/documents/`
- `models.py` — Pydantic models for all entities

### Embedding Dimension Warning
`nvidia/nemotron-3-embed-1b` produces **4096-dim** vectors. If you had data from `nomic-embed-text` (768-dim), delete `data/chroma/` before first run.

---

## Agent Runtime (`backend/src/agent/`)

Scheduled jobs via APScheduler (in-process, no Redis/RabbitMQ):

| Job | File | Schedule |
|-----|------|----------|
| Daily brief | `daily_brief.py` | `BRIEF_TIME` (default 07:00) |
| Connection deep scan | `connection_finder.py` | Every 6 hours |
| Resurface engine | `resurface.py` | On trigger (5 types) |
| Interest signals | `signals.py` | Continuous, 7-day decay half-life |
| Taxonomy evolution | `taxonomy.py` | Weekly merge/prune |
| Notifications | `notifications.py` | Post-brief webhook (Mattermost/Slack/Discord/ntfy) |

Resurface trigger types: `strong_connection`, `concept_cluster`, `entity_recurrence`, `spaced_repetition`, `follow_up`

---

## Capture Gateway (`backend/src/capture/`)

REST endpoints at `/api/capture/*`. All return < 500ms; processing is background-queued.

| Endpoint | Content type |
|----------|-------------|
| `/api/capture/note` | Plain text / markdown |
| `/api/capture/url` | URL → fetches + extracts |
| `/api/capture/file` | Upload file |
| `/api/capture/clipboard` | Clipboard text |
| `/api/capture/voice` | Audio file → transcribe |
| `/api/capture/email` | Email message |
| `/api/capture/highlight` | Text selection + source URL |
| `/api/capture/batch` | Multiple items |

Plus background watchers:
- `email_watcher.py` — IMAP polling (configured via `IMAP_*` env vars)
- `file_watcher.py` — watchdog on `data/inbox/`

---

## Search Engine (`backend/src/search/`)

Hybrid search: vector similarity + FTS + graph traversal, fused via reciprocal rank fusion.

**Ask mode**: Q&A over the knowledge base — LLM generates an answer citing specific notes. Triggered by `?ask=true` on the search endpoint.

---

## API Routes (`backend/src/api/`)

| Router | Prefix | Purpose |
|--------|--------|---------|
| `search_router.py` | `/api/search` | Search + Ask mode |
| `browse_router.py` | `/api/browse` | Notes/concepts/entities listing |
| `agent_router.py` | `/api/agent` | Trigger agent jobs, view log |
| `settings_router.py` | `/api/settings` | Harness config, API keys, preset |
| `export_router.py` | `/api/export` | JSON backup, markdown zip |
| `import_router.py` | `/api/import` | Bulk import |
| `capture/router.py` | `/api/capture` | All capture endpoints |

Health check: `GET /api/health`

---

## Frontend (`frontend/src/`)

React + TypeScript + Vite. Served by nginx on port 3081. Proxies `/api` to backend on 3080.

Pages:
- `Dashboard.tsx` — daily brief + resurface queue
- `Search.tsx` — search with Ask mode toggle
- `Browse.tsx` — notes / concepts tree / entities tabs
- `Connections.tsx` — force-directed knowledge graph
- `ConceptPage.tsx`, `EntityPage.tsx` — detail pages
- `Settings.tsx` — harness config, activity log, export
- `Capture.tsx` — mobile capture page at `/capture`
- `Chat.tsx` — (exists but not the primary interface)

Persistent `CaptureBar.tsx` is always visible. API client: `lib/api.ts`.

---

## Chrome Extension (`extensions/chrome/`)

Manifest V3. Popup for quick note + save page URL. Context menu "Save to Mimir". Content script for text selection. Configurable server URL + API key in popup.

---

## TUI (`tui/`)

Full Textual terminal app. Run with `mimir` (after `pip install -e .`).

Screens (switch with 1–6 keys): Dashboard, Search, Browse, NoteDetail, Capture (modal), Connections, Agent, Settings.
`mimir setup` runs a 4-step wizard: Ollama connection (skip for openrouter), AI harness preset, data paths, capture sources.

---

## Messaging Bridge (`backend/src/bridge/`)

Webhook-based capture from chat apps. Supported: Telegram, WhatsApp, Mattermost, Discord, Slack, Signal, SMS.
- `router.py` — incoming webhook endpoints
- `intent.py` — detects capture vs query intent
- `dispatcher.py` — routes to capture or search
- `security.py` — HMAC validation per platform

---

## Build & Run

```bash
# Full stack (Docker Compose)
docker compose up --build
# Backend: http://localhost:3080
# Frontend: http://localhost:3081
# No Ollama — uses OpenRouter + NVIDIA Build

# Backend dev (local)
cd backend
python -m venv venv && source venv/bin/activate
pip install -e .
python -m uvicorn src.main:app --host 0.0.0.0 --port 8000 --reload

# Frontend dev
cd frontend
npm install && npm run dev   # Vite on :3081

# Tests
cd backend && pytest
```

---

## Common Pitfalls

| Problem | Cause | Fix |
|---------|-------|-----|
| Embed 404 / dimension mismatch | Old ChromaDB data from different model | Delete `data/chroma/`, restart |
| OpenRouter 402 | Account out of credits | Top up or use `:free` model |
| OpenRouter embed returns 404 | Wrong model ID or non-embedding model | Use `nvidia/nemotron-3-embed-1b:free` |
| NVIDIA fallback not triggered | `NVIDIA_API_KEY` not set | Add to `.env` |
| Docker build fails on ARM64 | Base image has no ARM build | Check image tags; FastAPI/ChromaDB are fine |
| `openrouter/free` LLM | Wildcard — OpenRouter picks cheapest free model | Fine for dev; set explicit model for prod |

---

## Data Directory Structure

```
data/
  mimir.db          # SQLite — all relational data
  chroma/           # ChromaDB vector store
  documents/        # raw uploaded files
  inbox/            # file watcher drop folder
```

---

## Key Design Decisions

- **No Ollama in openrouter preset** — docker-compose has `ollama` service removed
- **SQLite not Postgres** — single-file, zero config, sufficient for single-user
- **ChromaDB embedded** — no separate vector DB server
- **APScheduler in-process** — no Redis/RabbitMQ
- **Agent-driven taxonomy** — concepts auto-generated by LLM, not user-defined
- **No chat interface** — resurfacing is proactive, not query-driven
- **Fallback embed** — `HarnessConfig.fallback_embed` is tried on any exception from primary; only populated when `NVIDIA_API_KEY` is set
