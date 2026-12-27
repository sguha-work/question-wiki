"""
FastAPI application entry point for the Question Wiki API.

Creates the app, enables CORS for the UI, initializes the database on startup,
exposes a health check, and registers question/answer routes.
"""

from typing import List

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
# from psycopg2.extras import RealDictCursor  # Used by commented legacy CRUD routes

from app.db import get_db, init_db
from app.models import AskIn, AskOut, QuestionIn
from app.question_answer import question_answer

# Create the FastAPI app instance (title appears in /docs and OpenAPI schema)
app = FastAPI(title="Question Wiki API")

# Allow the UI (and any origin) to call this API from the browser during development.
# allow_origins=["*"] is permissive; tighten for production if needed.
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)


@app.on_event("startup")
def startup():
    """
    Runs once when the API process starts.

    Ensures Postgres is reachable and creates questions / answers / pool tables
    if they do not already exist (with retries while Postgres boots).
    """
    init_db()


@app.get("/api/health")
def health():
    """
    Liveness probe for Docker / load balancers / quick checks.

    Returns:
        {"status": "ok"} when the API process is up (does not verify DB or LLM).
    """
    return {"status": "ok"}


# Register POST /api/question, GET /api/pool/{id}, GET /api/answer/by_question_d/{id}
question_answer(app)

# ---------------------------------------------------------------------------
# Legacy / sample routes (kept commented for reference; not active)
# ---------------------------------------------------------------------------

# @app.post("/api/ask", response_model=AskOut)
# def ask(body: AskIn):
#     """Sample stateless Q&A endpoint. No context is kept between calls."""
#     q = body.question.strip()
#     if not q:
#         raise HTTPException(400, "Question must not be empty")
#     return AskOut(
#         answer=f'This is a sample response to: "{q}". '
#         "Replace this handler with a real answering engine."
#     )


# @app.post("/api/questions", response_model=QuestionOut, status_code=201)
# def create(item: QuestionIn, db=Depends(get_db)):
#     with db.cursor(cursor_factory=RealDictCursor) as cursor:
#         cursor.execute(
#             """
#             INSERT INTO questions (question, answer)
#             VALUES (%s, %s)
#             RETURNING id, question, answer
#             """,
#             (item.question, item.answer),
#         )
#         row = cursor.fetchone()
#     db.commit()
#     return row


# @app.get("/api/questions", response_model=List[QuestionOut])
# def list_all(db=Depends(get_db)):
#     with db.cursor(cursor_factory=RealDictCursor) as cursor:
#         cursor.execute("SELECT id, question, answer FROM questions ORDER BY id")
#         return cursor.fetchall()


# @app.get("/api/questions/{qid}", response_model=QuestionOut)
# def get_one(qid: int, db=Depends(get_db)):
#     with db.cursor(cursor_factory=RealDictCursor) as cursor:
#         cursor.execute(
#             "SELECT id, question, answer FROM questions WHERE id = %s",
#             (qid,),
#         )
#         row = cursor.fetchone()
#     if row is None:
#         raise HTTPException(404, "Not found")
#     return row


# @app.put("/api/questions/{qid}", response_model=QuestionOut)
# def update(qid: int, item: QuestionIn, db=Depends(get_db)):
#     with db.cursor(cursor_factory=RealDictCursor) as cursor:
#         cursor.execute(
#             """
#             UPDATE questions
#             SET question = %s, answer = %s
#             WHERE id = %s
#             RETURNING id, question, answer
#             """,
#             (item.question, item.answer, qid),
#         )
#         row = cursor.fetchone()
#     if row is None:
#         raise HTTPException(404, "Not found")
#     db.commit()
#     return row


# @app.delete("/api/questions/{qid}", status_code=204)
# def delete(qid: int, db=Depends(get_db)):
#     with db.cursor() as cursor:
#         cursor.execute("DELETE FROM questions WHERE id = %s", (qid,))
#         deleted = cursor.rowcount
#     if deleted == 0:
#         raise HTTPException(404, "Not found")
#     db.commit()
