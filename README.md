# Question Wiki

Stateless Q&A app: React (Vite) UI, FastAPI API, PostgreSQL, ChromaDB.

| Service  | URL / Port             |
|----------|------------------------|
| UI       | http://localhost:3000  |
| API docs | http://localhost:8000/docs |
| Postgres | localhost:5432 (postgres/postgres, db `questionwiki`) |
| Chroma   | http://localhost:8001  |

## Run everything

```
docker compose up --build
```
Stop with `docker compose down` (add `-v` to wipe data).

## API (CRUD on `questions`)

```
curl -X POST localhost:8000/api/questions -H "Content-Type: application/json" -d '{"question":"What is X?","answer":"Y"}'
curl localhost:8000/api/questions
curl -X PUT localhost:8000/api/questions/1 -H "Content-Type: application/json" -d '{"question":"q","answer":"a"}'
curl -X DELETE localhost:8000/api/questions/1
```
`POST /api/ask` is the sample endpoint used by the UI.

## PostgreSQL: read / write

```
docker compose exec postgres psql -U postgres -d questionwiki
```
```sql
INSERT INTO questions (question, answer) VALUES ('What is Postgres?', 'A relational database');
SELECT * FROM questions;
UPDATE questions SET answer = 'updated' WHERE id = 1;
DELETE FROM questions WHERE id = 1;
```
Or from the host: `psql postgresql://postgres:postgres@localhost:5432/questionwiki`.

## ChromaDB: read / write

Chroma exposes an HTTP API on port 8001 (no shell in the container). Use the Python client from the host:

```
pip install chromadb-client
```
```python
import chromadb
client = chromadb.HttpClient(host="localhost", port=8001)
col = client.get_or_create_collection("questions")

# write
col.add(ids=["1"], documents=["What is Chroma?"], metadatas=[{"answer": "A vector DB"}])

# read
print(col.get(ids=["1"]))
print(col.query(query_texts=["vector database"], n_results=1))

# delete
col.delete(ids=["1"])
```
Quick health check: `curl http://localhost:8001/api/v2/heartbeat`

## Local development without Docker

- API: `cd api && pip install -r requirements.txt && uvicorn app.main:app --reload` (needs Postgres on localhost:5432; run `docker compose up postgres`).
- UI: `cd ui && npm install && npm run dev` (proxies `/api` to port 8000).