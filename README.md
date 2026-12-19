# ZeroMCP

ZeroMCP is a skill registry for agents. It stores skills, searches them by meaning, measures every use, and compiles stable skills into deterministic tools.

- **Skill registry** — register a `SKILL.md` file or a ZIP bundle. Metadata lives in PostgreSQL; the bundle goes to S3 when configured, otherwise to PostgreSQL `BYTEA`.
- **Hybrid search** — PostgreSQL `pg_search` BM25 + `pgvector` cosine similarity, fused with reciprocal rank fusion (RRF). Tags are GIN-indexed and filter both retrievers.
- **Usage accounting** — skill invocations are buffered and flushed at an interval. Tool calls are cached in memory both with and without the agent id, then flushed after 5 minutes by default.
- **Skill → tool compiler** — an hourly worker finds heavily used skills, asks an LLM if the workflow is deterministic, generates and verifies a Python script, runs it in shadow mode, then publishes a tool. Published tools are audited against direct skill execution every 100 calls.
- **Dashboard** — React + Tailwind, shadcn-style components, live metrics, registry management, conversion controls, monitoring and editable configuration.

## Quick start

Requirements: Docker with Compose.

```bash
docker compose up --build
```

Open **http://localhost:8000**. API docs are at **http://localhost:8000/api/docs**.

The Compose stack starts:

- `db` — ParadeDB (`pg_search` + `pgvector` extensions) on host port `5433`
- `app` — FastAPI, background worker, and the built React dashboard on port `8000`

Demo data is enabled by default so the dashboard is useful on first run. Set `SEED_DEMO_DATA=false` for an empty install. To remove all data:

```bash
docker compose down -v
```

## Local development

Start only PostgreSQL:

```bash
docker compose up -d db
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements-dev.txt
cp .env.example .env
```

Run the API from the repository root:

```bash
cd backend
DATABASE_URL=postgresql+psycopg://zeromcp:zeromcp@localhost:5433/zeromcp \
SEED_DEMO_DATA=true \
../.venv/bin/uvicorn app.main:app --reload --port 8000
```

Run the dashboard in another terminal:

```bash
cd frontend
npm install
npm run dev
```

Vite is configured to proxy `/api` and `/health` to port `8000`.

## Enable autonomous conversion

The conversion pipeline needs an OpenAI-compatible chat API. Embeddings can stay local or use an OpenAI-compatible embeddings endpoint.

```bash
LLM_API_KEY=...
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
EMBEDDING_PROVIDER=hash        # or: openai
EMBEDDING_DIMENSION=384        # use 1536 with text-embedding-3-small
```

Direct skill execution, analysis, verification and audits are unavailable without `LLM_API_KEY`. Search, registration, shadow scripts, tool execution and all metrics still work.

## Skill pattern

A skill is a `SKILL.md` file with YAML frontmatter:

```markdown
---
name: invoice-reconciler
description: Reconcile invoice line items with purchase orders.
version: 1.2.0
tags: [finance, invoices, extraction]
author: Finance Ops
---

# Instructions

1. Read the invoice line items.
2. Match each item by SKU and quantity.
3. Return a JSON object with matches and exceptions.
```

Rules:

- `name`: lowercase letters, digits and hyphens, 1–80 characters.
- `description`: required, at most 2000 characters.
- `tags`: up to 20 strings, normalised to lowercase.
- Supporting files are optional UTF-8 text/script files under folders such as `scripts/`, `references/`, `templates/` or `assets/`.
- Bundles are deterministic ZIP files; the SHA-256 of the ZIP is the skill hash.

Register through the dashboard or API:

```bash
curl -X POST http://localhost:8000/api/v1/skills \
  -H 'content-type: application/json' \
  -d '{"skill_md":"---\nname: hello-world\ndescription: Say hello.\nversion: 1.0.0\ntags: [greeting]\n---\n\nReturn a greeting for the supplied name."}'
```

Upload a ZIP or a single `SKILL.md`:

```bash
curl -X POST http://localhost:8000/api/v1/skills/upload \
  -F file=@my-skill.zip
```

Re-registering the same name replaces the current version, invalidates its compiled tool and resets the conversion pipeline.

## Main API

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/v1/skills` | Register or update a skill from JSON |
| `POST` | `/api/v1/skills/upload` | Upload `SKILL.md` or ZIP bundle |
| `GET` | `/api/v1/skills` | List skills (`q`, `tags`, `state`, limit, offset) |
| `GET` | `/api/v1/skills/search` | Hybrid skill search |
| `GET` | `/api/v1/skills/{id}` | Skill detail, direct token stats, events, recent runs |
| `POST` | `/api/v1/skills/{id}/run` | Execute direct, shadow or published tool path |
| `POST` | `/api/v1/skills/{id}/invocations` | Record an externally executed skill run |
| `POST` | `/api/v1/skills/{id}/convert` | Analyze one skill now |
| `GET` | `/api/v1/tools` | Tool list, default 200, no pagination |
| `GET` | `/api/v1/tools/search` | Hybrid tool search, most recently used first |
| `POST` | `/api/v1/tools/{id}/invoke` | Run a tool script and record the agent call |
| `POST` | `/api/v1/tools/{id}/audit` | Compare the script with direct skill execution |
| `GET` | `/api/v1/invocations/skills` | Skill invocation history |
| `GET` | `/api/v1/invocations/tools` | Flushed tool call counters |
| `GET` | `/api/v1/llm-calls` | Every LLM call with input/output tokens |
| `GET` | `/api/v1/conversions/status` | Pipeline state, thresholds and scheduler |
| `POST` | `/api/v1/conversions/run` | Run the pipeline now (`background=true` supported) |
| `GET`/`PUT` | `/api/v1/config` | Non-secret runtime configuration |
| `GET` | `/api/v1/monitoring/*` | Queues, audits, conversion events and health |
| `GET` | `/health` | Database, extensions, LLM, storage and buffers |

### Search

Both skill and tool search do:

1. BM25 retrieval from `pg_search` (`pdb.score`) — up to 100 chunks.
2. Cosine retrieval from `pgvector` — up to 100 chunks.
3. Reciprocal rank fusion with `k=60`.
4. Grouping by skill/tool and tag filtering with GIN-indexed tags.

Tool results are ordered by most recent use first, then by fused relevance. Skill search returns the best matching chunk and its snippet.

### Tool I/O

Tools exchange one JSON object through stdin/stdout. File values are JSON objects:

```json
{
  "filename": "invoice.pdf",
  "mime_type": "application/pdf",
  "content_base64": "..."
}
```

Schemas can use `{"type": "file"}`. Scripts may use the Python standard library only and run in a temporary working directory with a CPU/file-size limit and timeout. This runner is not a hardened security sandbox. Run untrusted generated code in a separate container or microVM in production.

Example:

```bash
curl -X POST http://localhost:8000/api/v1/tools/1/invoke \
  -H 'content-type: application/json' \
  -d '{"input":{"text":"Hello, ZeroMCP World!"},"agent_id":"my-agent"}'
```

## Conversion pipeline

```
idle
 └─ hourly count >= threshold
     └─ analyzing (LLM decides scriptable + JSON schemas)
         ├─ not scriptable → terminal, never checked again
         └─ generating (script + test input, execute, direct run + LLM judge)
             ├─ up to 3 retries → still failing → not scriptable
             └─ shadow (N verified runs, default 100)
                 └─ published tool (global catalog)
                     └─ audit every N calls against direct skill execution
```

- The conversion interval is fixed at one hour.
- Use threshold, shadow target, retry count, per-cycle limit and audit interval are configurable in the dashboard.
- Direct token stats (average, min, max, p90 for input/output tokens and latency over the last 100 successful direct runs) are stored when a tool is published and refreshed on conversion cycles.
- Every LLM call writes to `llm_calls` with token counts.
- Every script execution writes aggregated counters to `tool_invocations` after the buffer flush interval.

## Storage and configuration

| Setting | Behaviour |
| --- | --- |
| `S3_BUCKET` empty | Skill bundles and scripts stored in PostgreSQL `stored_objects.data` (`BYTEA`) |
| `S3_BUCKET` set | Bundles and scripts stored through the S3-compatible interface |
| `EMBEDDING_PROVIDER=hash` | Local 384-dimensional signed feature hashing; no key required |
| `EMBEDDING_PROVIDER=openai` | OpenAI-compatible embeddings endpoint; dimension must match the database column |
| `app_config` table | All non-secret operational settings in key/value JSONB rows |

The embedding dimension is part of the database schema. Set it before the first start. Changing it later requires re-embedding all chunks and recreating the vector columns/indexes.

## Project structure

```
backend/
  app/
    api/routes/          FastAPI routers
    services/            search, conversion, tools, buffers, embeddings, LLM, config
    storage/             PostgreSQL and S3 object storage implementations
    main.py              app wiring and static dashboard serving
    models.py            SQLAlchemy 2.0 models
    worker.py            flush loops + hourly conversion cron
    seed.py              optional demo data
  tests/                 parser, chunking, schema tests
frontend/
  src/pages/             overview, skills, tools, conversions, invocations, monitoring, settings
  src/components/        shadcn-style UI and app components
docker-compose.yml
Dockerfile                Node build + Python runtime, serves SPA from FastAPI
```

## Tests

```bash
.venv/bin/pytest backend/tests
```

## Operational notes

- The in-memory buffers assume one application worker. Run one uvicorn worker per instance, or move the buffers to Redis before scaling app replicas.
- The hourly cron runs in-process. It starts 60 seconds after boot, then every hour.
- The demo seed is idempotent and only runs when the skills table is empty.
- No authentication is included: anyone who can reach the API can register skills and invoke tools. Put it behind your gateway or add auth before exposing it publicly.
