"""
Question/answer HTTP routes and database persistence helpers.

Registers:
  - POST /api/question              — submit a question (direct or async pool)
  - GET  /api/pool/{id}             — poll async job status
  - GET  /api/answer/by_question_d/{id} — fetch stored answer by question id
"""

from datetime import datetime
from fastapi import HTTPException, Depends
from psycopg2.extras import RealDictCursor

from app.models import Question_Request, Question_Response, Question_Response_Pool, PoolStatusResponse
from app.llm import llm
from app.db import get_db
from app.multi_llm_child_process import handle_muilti_llm_child_process


def store_question_to_db(db, qsn):
    """
    Insert a new question row and return the created record.

    Args:
        db: Open psycopg2 connection (from get_db).
        qsn: Question text string to store.

    Returns:
        RealDictRow with id, question_text, created_at on success; None on failure.
    """
    question_data_from_db = None
    try:
        # RealDictCursor returns rows as dicts keyed by column name
        with db.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(
                """
                INSERT INTO questions (question_text, created_at)
                VALUES (%s, %s)
                RETURNING id, question_text, created_at
                """,
                (qsn, datetime.now()),
            )
            # Fetch the RETURNING row so callers have the new primary key
            question_data_from_db = cursor.fetchone()
            print('data_from_question_db', question_data_from_db)

        db.commit()  # Persist the insert
        return question_data_from_db
    except Exception as e:
        db.rollback()  # Discard the failed transaction's database changes
        return None


def make_pool_entry(db, question_id, status):
    """
    Create a pool (async job) row for a question so clients can poll status.

    Args:
        db: Open psycopg2 connection.
        question_id: FK to questions.id.
        status: Initial status string, typically 'PENDING'.

    Returns:
        RealDictRow with id and status on success; None on failure.
    """
    pool_data_from_db = None
    try:
        with db.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(
                """
                INSERT INTO pool (question_id, status, created_at, updated_at)
                VALUES (%s, %s, %s, %s)
                RETURNING id, status
                """,
                (question_id, status, datetime.now(), datetime.now()),
            )
            pool_data_from_db = cursor.fetchone()
            print('data_from_pool_db', pool_data_from_db)
        db.commit()
        return pool_data_from_db
    except Exception as e:
        db.rollback()  # Discard the failed transaction's database changes
        return None


def store_answer_to_db(db, question_id, answer_result_from_llm):
    """
    Persist an LLM answer and its usage metadata linked to a question.

    Args:
        db: Open psycopg2 connection.
        question_id: FK to questions.id.
        answer_result_from_llm: dict from llm.call() with text, model, tokens, cost.

    Returns:
        RealDictRow with id and created_at on success; None on failure.
    """
    answer_data_from_db = None
    try:
        with db.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(
                """
                INSERT INTO answers (
                    answer_text, question_id, answer_by_model, answer_cost,
                    answer_prompt_tokens, answer_completion_tokens,
                    answer_total_tokens, created_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id, created_at
                """,
                (
                    answer_result_from_llm['text'],
                    question_id,
                    answer_result_from_llm['model'],
                    answer_result_from_llm['cost'],
                    answer_result_from_llm['tokens']['prompt_tokens'],
                    answer_result_from_llm['tokens']['completion_tokens'],
                    answer_result_from_llm['tokens']['total_tokens'],
                    datetime.now(),
                ),
            )
            answer_data_from_db = cursor.fetchone()
            print('data_from_answer_db', answer_data_from_db)

        db.commit()
        return answer_data_from_db
    except Exception as e:
        db.rollback()  # Discard the failed transaction's database changes
        return None


def question_answer(app):
    """
    Attach question/answer related routes to the FastAPI `app` instance.

    Called from main.py after the app is created so routes live in this module
    without creating a circular import of the app object.
    """

    @app.post("/api/question", response_model=Question_Response | Question_Response_Pool)
    def ask_question(qsn_input: Question_Request, db=Depends(get_db)):
        """
        Submit a question for answering.

        Flow:
          1. Validate non-empty question text.
          2. Store the question in Postgres.
          3a. If direct=True: validate OpenRouter key, call LLM, store answer,
              return Question_Response immediately.
          3b. If direct=False: create a PENDING pool entry, spawn the background
              worker. That worker uses call_with_tools so the model can call
              tool_fetch_wiki_context_from_question (Wikipedia context) and
              then write the answer. Return Question_Response_Pool with pool_id.

        Request body (Question_Request):
          { "question": "<text>", "direct": false }

        Responses:
          - Question_Response when direct=true (or empty answer fields on LLM failure)
          - Question_Response_Pool when direct=false
        """
        qsn = qsn_input.question
        if not qsn:
            # Reject empty questions early with a client error
            raise HTTPException(400, "Question must not be empty")
        else:
            # --- Persist the question first (needed for both direct and async paths) ---
            question_data_from_db = None
            try:
                question_data_from_db = store_question_to_db(db, qsn)
                if question_data_from_db == None:
                    raise HTTPException(
                        status_code=500,
                        detail=f"DB error occurred",
                    )
            except Exception as e:
                raise HTTPException(
                    status_code=500,
                    detail=f"DB error occurred: {str(e)}",
                )

            if qsn_input.direct:
                # --- Synchronous path: answer in this request ---
                key_validator_response = llm.validate_key()
                if key_validator_response['status'] == 200:
                    connection_result = llm.connect()
                    if connection_result:
                        # System prompt steers the model as a content writer
                        system_prompt = (
                            "You are a content writer whoose job is to prepare a professional "
                            "content based on user provided question. "
                            "If the answer is not contained in the excerpts, say you do not have enough information."
                        )
                        answer_result_from_llm = llm.call(system_prompt, qsn)

                        # Persist the generated answer before returning to the client
                        try:
                            answer_data_from_db = store_answer_to_db(
                                db, question_data_from_db['id'], answer_result_from_llm
                            )
                            if answer_data_from_db == None:
                                raise HTTPException(
                                    status_code=500,
                                    detail=f"DB error occurred",
                                )
                        except Exception as e:
                            raise HTTPException(
                                status_code=500,
                                detail=f"DB error occurred: {str(e)}",
                            )

                        # Build full success response including token/cost metadata
                        response: Question_Response = {
                            "question_id": question_data_from_db['id'],
                            "question": question_data_from_db['question_text'],
                            "question_asked_on": question_data_from_db['created_at'],
                            "answer": answer_result_from_llm['text'],
                            "answer_id": answer_data_from_db['id'],
                            "answered_on_time": answer_data_from_db['created_at'],
                            "answer_by_model": answer_result_from_llm['model'],
                            "answer_cost": answer_result_from_llm['cost'],
                            "answer_token": answer_result_from_llm['tokens'],
                        }
                        return response
                    else:
                        # LLM client failed to connect — return empty answer shell
                        response: Question_Response = {
                            "question_id": question_data_from_db['id'],
                            "question": question_data_from_db['question_text'],
                            "question_asked_on": question_data_from_db['created_at'],
                            "answer": "",
                            "answer_id": 0,
                            "answered_on_time": datetime.now(),
                            "answer_by_model": None,
                            "answer_cost": None,
                            "answer_token": None,
                        }
                else:
                    # API key invalid — return empty answer shell (question still stored)
                    response: Question_Response = {
                        "question_id": question_data_from_db['id'],
                        "question": question_data_from_db['question_text'],
                        "question_asked_on": question_data_from_db['created_at'],
                        "answer": None,
                        "answer_id": 0,
                        "answered_on_time": datetime.now(),
                        "answer_by_model": None,
                        "answer_cost": None,
                        "answer_token": None,
                    }
            else:
                # --- Async path: enqueue work and return pool_id for polling ---
                pool_data_from_db = make_pool_entry(
                    db, question_data_from_db['id'], 'PENDING'
                )
                response: Question_Response_Pool = {
                    "question": qsn,
                    "question_id": question_data_from_db['id'],
                    "question_asked_on": question_data_from_db['created_at'],
                    "pool_id": pool_data_from_db['id'],
                }
                # Spawn a separate process. It uses the Wikipedia tool via
                # call_with_tools instead of answering from the model alone.
                print('going to child process file')
                handle_muilti_llm_child_process(
                    qsn, pool_data_from_db['id'], question_data_from_db['id']
                )
                return response
        return response

    @app.get("/api/pool/{id}", response_model=PoolStatusResponse)
    def get_pool_status(id: int, db=Depends(get_db)):
        """
        Poll the status of an async question job.

        Args:
            id: pool table primary key (returned as pool_id from POST /api/question).

        Returns:
            PoolStatusResponse with status 'PENDING' or 'COMPLETED'.

        Raises:
            HTTPException 404 if the pool id does not exist.
        """
        pool_data_from_db: PoolStatusResponse = None
        try:
            with db.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(
                    "SELECT id, question_id, status, created_at FROM pool WHERE id = %s",
                    (id,),
                )
                row = cursor.fetchone()
                if row is None:
                    raise HTTPException(404, "Not found")
                else:
                    # Map DB columns to the API response schema
                    pool_data_from_db = {
                        "pool_id": row['id'],
                        "question_id": row['question_id'],
                        "status": row['status'],
                        "created_at": row['created_at'],
                    }
        except Exception as e:
            print("error in db")
            print(e)
            # Preserve HTTPException status codes (e.g. 404); default to 500 otherwise
            raise HTTPException(
                status_code=getattr(e, "status_code", 500),
                detail=f"DB error occurred: {str(e)}",
            )
        return pool_data_from_db

    @app.get("/api/answer/by_question_d/{id}", response_model=Question_Response)
    def get_answer_by_question_id(id: int, db=Depends(get_db)):
        """
        Fetch a stored question and its answer by question primary key.

        Used after async processing completes (pool status COMPLETED) to retrieve
        the generated answer and usage metadata.

        Args:
            id: questions.id

        Returns:
            Question_Response joining questions and answers tables.

        Raises:
            HTTPException 404 if no matching question+answer row exists.
        """
        answer_data_from_db = None
        try:
            with db.cursor(cursor_factory=RealDictCursor) as cursor:
                # Join questions ↔ answers so one query returns the full payload
                cursor.execute(
                    """
                        SELECT 
                            q.id AS question_id,
                            q.question_text,
                            q.created_at AS q_created_at,
                            a.id AS answer_id,
                            a.answer_text,
                            a.created_at as a_created_at,
                            a.answer_by_model as model,
                            a.answer_cost as cost,
                            a.answer_prompt_tokens,
                            a.answer_completion_tokens,
                            a.answer_total_tokens 
                        FROM questions q
                        INNER JOIN answers a 
                            ON q.id = a.question_id
                        WHERE q.id = %s;
                    """,
                    (id,),
                )
                row = cursor.fetchone()
                if row is None:
                    raise HTTPException(404, "Not found")
                else:
                    # Nest token fields into the Token-shaped sub-object expected by the schema
                    answer_data_from_db: Question_Response = {
                        "question_id": row['question_id'],
                        "question": row['question_text'],
                        "question_asked_on": row['q_created_at'],
                        "answer": row['answer_text'],
                        "answer_id": row['answer_id'],
                        "answered_on_time": row['a_created_at'],
                        "answer_by_model": row['model'],
                        "answer_cost": row['cost'],
                        "answer_token": {
                            "prompt_tokens": row['answer_prompt_tokens'],
                            "completion_tokens": row['answer_completion_tokens'],
                            "total_tokens": row['answer_total_tokens'],
                        },
                    }
            return answer_data_from_db
        except Exception as e:
            raise HTTPException(
                status_code=getattr(e, "status_code", 500),
                detail=f"DB error occurred: {str(e)}",
            )
