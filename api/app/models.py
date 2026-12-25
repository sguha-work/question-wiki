from pydantic import BaseModel, ConfigDict, Field
from datetime import datetime, timezone

class QuestionIn(BaseModel):
    question: str
    answer: str = ""


class QuestionOut(QuestionIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class AskIn(BaseModel):
    question: str


class AskOut(BaseModel):
    answer: str

class Question_Request(BaseModel):
    question: str
    direct: bool = False

class Token(BaseModel):
    prompt_tokens: int|None
    completion_tokens: int|None
    total_tokens: int|None
class Question_Response(BaseModel):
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
    question: str
    question_id: int = 0
    question_asked_on: datetime
    pool_id: int

class PoolStatusResponse(BaseModel):
    pool_id: int
    question_id: int
    status: str
    created_at: datetime