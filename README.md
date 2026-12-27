# Question Wiki

Q&A app: React (Vite) UI, FastAPI API, PostgreSQL, ChromaDB.

Questions can be answered **directly** via OpenRouter LLM, or **asynchronously**. The async path uses an LLM **tool** so the model fetches Wikipedia context before it writes the answer.

| Service  | URL / Port             |
|----------|------------------------|
| UI       | http://localhost:3000  |
| API docs | http://localhost:8000/docs |
| Postgres | localhost:5432 (credentials from `api/app/.env`) |
| Chroma   | http://localhost:8001  |

---

## Start the application (Docker)

From the project root:

```bash
docker compose up -d --build --force-recreate --remove-orphans
```

| Flag | Purpose |
|------|---------|
| `-d` | Run containers in the background (detached) |
| `--build` | Rebuild images before starting |
| `--force-recreate` | Recreate containers even if config looks unchanged |
| `--remove-orphans` | Remove containers for services no longer in the compose file |

Stop with:

```bash
docker compose down
```

Add `-v` to also wipe named volumes (Postgres / Chroma data): `docker compose down -v`.

Interactive API docs (Swagger): http://localhost:8000/docs

---

## API reference

Base URL: `http://localhost:8000`

### 1. Health check

**`GET /api/health`**

Liveness probe. Does not verify database or LLM connectivity.

**Request:** none (no body)

**Response `200`:**

```json
{
  "status": "ok"
}
```

**Example:**

```bash
curl http://localhost:8000/api/health
```

---

### 2. Submit a question

**`POST /api/question`**

Stores the question, then either answers immediately (`direct: true`, no tools) or enqueues the background worker (`direct: false`, default). The worker calls `llm.call_with_tools()`, which lets the model invoke `tool_fetch_wiki_context_from_question` to load Wikipedia excerpts and then write the answer from that tool result.

**Request body:**

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `question` | string | yes | Question text (must not be empty) |
| `direct` | boolean | no | `true` = sync LLM answer; `false` = async pool (default) |

```json
{
  "question": "What is photosynthesis?",
  "direct": false
}
```

#### Response when `direct` is `false` (async) — `Question_Response_Pool`

```json
{
  "question": "What is photosynthesis?",
  "question_id": 1,
  "question_asked_on": "2026-03-27T06:00:00.000000+00:00",
  "pool_id": 1
}
```

Poll `GET /api/pool/{pool_id}` until `status` is `COMPLETED`, then fetch the answer with `GET /api/answer/by_question_d/{question_id}`.

#### Response when `direct` is `true` (sync) — `Question_Response`

On success (LLM key valid and call succeeded):

```json
{
  "question": "What is photosynthesis?",
  "question_id": 1,
  "question_asked_on": "2026-03-27T06:00:00.000000+00:00",
  "answer": "Photosynthesis is the process by which...",
  "answer_by_model": "openrouter/free",
  "answer_cost": 0,
  "answer_token": {
    "prompt_tokens": 120,
    "completion_tokens": 80,
    "total_tokens": 200
  },
  "answer_id": 1,
  "answered_on_time": "2026-03-27T06:00:05.000000+00:00"
}
```

If the OpenRouter key is invalid or the LLM client fails to connect, the question is still stored and answer fields may be empty/`null` (`answer_id` may be `0`).

**Errors:**

| Status | When |
|--------|------|
| `400` | Empty `question` |
| `500` | Database error while storing question or answer |

**Examples:**

```bash
# Async: background worker uses the Wikipedia tool via call_with_tools
curl -X POST http://localhost:8000/api/question \
  -H "Content-Type: application/json" \
  -d '{"question":"What is photosynthesis?","direct":false}'

# Direct (synchronous LLM answer)
curl -X POST http://localhost:8000/api/question \
  -H "Content-Type: application/json" \
  -d '{"question":"What is photosynthesis?","direct":true}'
```

---

### 3. Poll async job status

**`GET /api/pool/{id}`**

Returns the processing status for a job created by `POST /api/question` with `direct: false`.

**Path parameter:**

| Name | Type | Description |
|------|------|-------------|
| `id` | integer | `pool_id` from the submit-question response |

**Response `200` — `PoolStatusResponse`:**

```json
{
  "pool_id": 1,
  "question_id": 1,
  "status": "PENDING",
  "created_at": "2026-03-27T06:00:00.000000+00:00"
}
```

`status` is `"PENDING"` while the worker runs, then `"COMPLETED"` after the answer is stored.

**Errors:**

| Status | When |
|--------|------|
| `404` | Unknown pool id |
| `500` | Database error |

**Example:**

```bash
curl http://localhost:8000/api/pool/1
```

---

### 4. Get answer by question id

**`GET /api/answer/by_question_d/{id}`**

Returns the stored question and its answer (join of `questions` and `answers`). Use after async pool status is `COMPLETED`, or after a successful direct answer.

**Path parameter:**

| Name | Type | Description |
|------|------|-------------|
| `id` | integer | `question_id` |

**Response `200` — `Question_Response`:**

```json
{
  "question": "What is photosynthesis?",
  "question_id": 1,
  "question_asked_on": "2026-03-27T06:00:00.000000+00:00",
  "answer": "Photosynthesis is the process by which...",
  "answer_by_model": "openrouter/free",
  "answer_cost": 0,
  "answer_token": {
    "prompt_tokens": 120,
    "completion_tokens": 80,
    "total_tokens": 200
  },
  "answer_id": 1,
  "answered_on_time": "2026-03-27T06:00:05.000000+00:00"
}
```

**Errors:**

| Status | When |
|--------|------|
| `404` | No question+answer pair for that id |
| `500` | Database error |

**Example:**

```bash
curl http://localhost:8000/api/answer/by_question_d/1
```

---

## How the Wikipedia tool is used

The objective of the async path is an answer grounded in Wikipedia, not only the model's prior knowledge. The app does not hard-code the Wikipedia lookup in the worker. It exposes one function tool and lets the model call it.

Tool name: `tool_fetch_wiki_context_from_question`

| Piece | Role |
|-------|------|
| Tool schema in `api/app/llm.py` | Tells the model the tool exists, that it takes `qsn` (the user question), and that it returns Wikipedia context |
| `call_with_tools()` | First completion may return a tool call. The app runs the tool, appends the result as a `role: "tool"` message, then calls the model again so it can write the final answer |
| Tool implementation | 1) `get_wiki_search_keywords` asks the model for up to 5 Wikipedia keywords. 2) `wiki.get_wiki_content_from_keywords` loads page summaries. 3) `wiki.prepare_context` flattens them into the string returned to the model |
| `multi_llm_worker` | Validates the OpenRouter key, connects, calls `call_with_tools`, stores the answer, and sets the pool row to `COMPLETED` |

`direct: true` uses `llm.call()` and does not offer this tool. `direct: false` is the path that uses it.

```text
POST /api/question (direct=false)
  → store question + PENDING pool row
  → background process
       → call_with_tools
            → model requests tool_fetch_wiki_context_from_question
            → keywords → Wikipedia summaries → context string
            → model writes the answer from that tool result
  → store answer, pool status COMPLETED
  → client polls GET /api/pool/{id}, then GET /api/answer/by_question_d/{question_id}
```

---

## Typical async flow

```bash
# 1. Submit question → receive pool_id and question_id
curl -X POST http://localhost:8000/api/question \
  -H "Content-Type: application/json" \
  -d '{"question":"What is photosynthesis?","direct":false}'

# 2. Poll until status is COMPLETED
curl http://localhost:8000/api/pool/1

# 3. Fetch the answer
curl http://localhost:8000/api/answer/by_question_d/1
```

---

## PostgreSQL

```bash
docker compose exec postgres psql -U postgres -d questionwiki
```

Tables created on API startup: `questions`, `answers`, `pool`.

Or from the host (adjust user/db to match `api/app/.env`):

```bash
psql postgresql://postgres:postgres@localhost:5432/questionwiki
```

---

## ChromaDB

Chroma exposes an HTTP API on port 8001. Quick health check:

```bash
curl http://localhost:8001/api/v2/heartbeat
```

Python client example:

```bash
pip install chromadb-client
```

```python
import chromadb
client = chromadb.HttpClient(host="localhost", port=8001)
col = client.get_or_create_collection("questions")
col.add(ids=["1"], documents=["What is Chroma?"], metadatas=[{"answer": "A vector DB"}])
print(col.get(ids=["1"]))
```

---

## Local development without Docker

- API: `cd api && pip install -r requirements.txt && uvicorn app.main:app --reload` (needs Postgres; e.g. `docker compose up postgres`). Ensure `api/app/.env` has OpenRouter and DB settings.
- UI: `cd ui && npm install && npm run dev` (proxies `/api` to port 8000).
