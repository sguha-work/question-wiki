"""
Pydantic models defining the shape of API request bodies and response payloads.

FastAPI uses these for validation, OpenAPI docs, and JSON serialization.
"""

from pydantic import BaseModel, ConfigDict, Field
from datetime import datetime, timezone


class QuestionIn(BaseModel):
    """Input body for creating/updating a question-answer pair (legacy CRUD shape)."""

    question: str
    answer: str = ""  # Optional; defaults to empty string when not provided


class QuestionOut(QuestionIn):
    """Output model for a stored question, including its database primary key."""

    # Allow construction from ORM / dict-like objects (e.g. RealDictCursor rows)
    model_config = ConfigDict(from_attributes=True)
    id: int


class AskIn(BaseModel):
    """Minimal input for a simple ask endpoint (legacy / sample)."""

    question: str


class AskOut(BaseModel):
    """Minimal output containing only the generated answer text (legacy / sample)."""

    answer: str


class Question_Request(BaseModel):
    """
    Request body for POST /api/question.

    - question: the user's question text (required)
    - direct: if True, answer synchronously via LLM with no tools;
      if False, enqueue async processing that uses the Wikipedia tool
      (`tool_fetch_wiki_context_from_question`) before writing the answer
    """

    question: str
    direct: bool = False  # Default: async (pool) path


class Token(BaseModel):
    """Token usage breakdown returned by the LLM provider (may be null on failure paths)."""

    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None


class Question_Response(BaseModel):
    """
    Full answer payload returned when a question is answered (direct mode or later fetch).

    Includes question metadata, answer text, model name, cost, and token usage.
    """

    question: str
    question_id: int = 0
    question_asked_on: datetime
    answer: str
    answer_by_model: str | None
    answer_cost: int | None
    answer_token: Token | None
    answer_id: int = 0
    answered_on_time: datetime


class Question_Response_Pool(BaseModel):
    """
    Immediate response when a question is submitted in async (non-direct) mode.

    Clients poll GET /api/pool/{pool_id} until status becomes COMPLETED, then
    fetch the answer via GET /api/answer/by_question_d/{question_id}.
    """

    question: str
    question_id: int = 0
    question_asked_on: datetime
    pool_id: int  # ID of the pool row used for status polling


class PoolStatusResponse(BaseModel):
    """Response for GET /api/pool/{id}: current processing status of an async job."""

    pool_id: int
    question_id: int
    status: str  # Expected values: 'PENDING' | 'COMPLETED'
    created_at: datetime
