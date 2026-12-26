from datetime import datetime
from fastapi import HTTPException, Depends
from psycopg2.extras import RealDictCursor

from app.models import Question_Request, Question_Response, Question_Response_Pool,PoolStatusResponse
from app.llm import llm
from app.db import get_db
from app.multi_llm_child_process import handle_muilti_llm_child_process

def store_question_to_db(db, qsn):
    question_data_from_db = None
    try:
        with db.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(
                """
                INSERT INTO questions (question_text, created_at)
                VALUES (%s, %s)
                RETURNING id, question_text, created_at
                """,
                (qsn, datetime.now()),
            )
            question_data_from_db = cursor.fetchone()
            print('data_from_question_db', question_data_from_db)
            
        db.commit()
        return question_data_from_db
    except Exception as e:
        db.rollback()  # Discard the failed transaction's database changes.
        return None

def make_pool_entry(db, question_id, status):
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
        db.rollback()  # Discard the failed transaction's database changes.
        return None

def store_answer_to_db(db, question_id, answer_result_from_llm):
    answer_data_from_db = None
    try:
        with db.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(
                """
                INSERT INTO answers (answer_text, question_id, answer_by_model, answer_cost, answer_prompt_tokens, answer_completion_tokens, answer_total_tokens, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id, created_at
                """,
                (answer_result_from_llm['text'], question_id, answer_result_from_llm['model'], answer_result_from_llm['cost'], answer_result_from_llm['tokens']['prompt_tokens'],answer_result_from_llm['tokens']['completion_tokens'], answer_result_from_llm['tokens']['total_tokens'],  datetime.now()),
            )
            answer_data_from_db = cursor.fetchone()
            print('data_from_answer_db', answer_data_from_db)
            
        db.commit()
        return answer_data_from_db
    except Exception as e:
        db.rollback()  # Discard the failed transaction's database changes.
        return None
    
def question_answer(app):
    @app.post("/api/question", response_model=Question_Response|Question_Response_Pool)
    def ask_question(qsn_input: Question_Request, db=Depends(get_db)):
        qsn = qsn_input.question
        if not qsn:
            raise HTTPException(400, "Question must not be empty")
        else:
            # storing qution to db
            question_data_from_db = None
            try:
                question_data_from_db = store_question_to_db(db, qsn)
                if question_data_from_db == None:
                    raise HTTPException(
                        status_code=500,  # Indicate an internal server error.
                        detail=f"DB error occurred"  # Include the underlying error message in the response.
                    )    
            except Exception as e:
                raise HTTPException(
                    status_code=500,  # Indicate an internal server error.
                    detail=f"DB error occurred: {str(e)}"  # Include the underlying error message in the response.
                )
            if qsn_input.direct:
                key_validator_response = llm.validate_key()
                if key_validator_response['status'] == 200:
                    connection_result = llm.connect()
                    if connection_result:
                        system_prompt = (
                            "You are a content writer whoose job is to prepare a professional content based on user provided question. "
                            "If the answer is not contained in the excerpts, say you do not have enough information."
                        )
                        answer_result_from_llm = llm.call(system_prompt, qsn)
                        # storing answer to db
                        try:
                            answer_data_from_db = store_answer_to_db(db, question_data_from_db['id'], answer_result_from_llm)
                            if answer_data_from_db == None:
                                raise HTTPException(
                                    status_code=500,  # Indicate an internal server error.
                                    detail=f"DB error occurred"  # Include the underlying error message in the response.
                                )    
                        except Exception as e:
                            raise HTTPException(
                                status_code=500,  # Indicate an internal server error.
                                detail=f"DB error occurred: {str(e)}"  # Include the underlying error message in the response.
                            )
                        response: Question_Response = {
                            "question_id": question_data_from_db['id'],
                            "question": question_data_from_db['question_text'],
                            "question_asked_on": question_data_from_db['created_at'],
                            "answer": answer_result_from_llm['text'],
                            "answer_id": answer_data_from_db['id'],
                            "answered_on_time": answer_data_from_db['created_at'],
                            "answer_by_model": answer_result_from_llm['model'],
                            "answer_cost": answer_result_from_llm['cost'],
                            "answer_token": answer_result_from_llm['tokens']
                        }
                        return response
                    else:
                        response: Question_Response = {
                            "question_id": question_data_from_db['id'],
                            "question": question_data_from_db['question_text'],
                            "question_asked_on": question_data_from_db['created_at'],
                            "answer": "",
                            "answer_id": 0,
                            "answered_on_time": datetime.now(),
                            "answer_by_model": None,
                            "answer_cost": None,
                            "answer_token": None
                        }
                else:
                    response: Question_Response = {
                        "question_id": question_data_from_db['id'],
                        "question": question_data_from_db['question_text'],
                        "question_asked_on": question_data_from_db['created_at'],
                        "answer": None,
                        "answer_id": 0,
                        "answered_on_time": datetime.now(),
                        "answer_by_model": None,
                        "answer_cost": None,
                        "answer_token": None
                    }
            else:
                # making an entry to pool db table and returning the id for pooling
                pool_data_from_db = make_pool_entry(db, question_data_from_db['id'], 'PENDING')
                response: Question_Response_Pool = {
                    "question": qsn,
                    "question_id": question_data_from_db['id'],
                    "question_asked_on": question_data_from_db['created_at'],
                    "pool_id": pool_data_from_db['id']
                }
                # initiating the child process for the question processing and generating answer
                print('going to child process file')
                handle_muilti_llm_child_process(qsn, pool_data_from_db['id'], question_data_from_db['id'])
                return response
                # in this section we are going to call llm multiple times and call wiki api to gather data
                # response: Question_Response = {
                #     "question_id": question_data_from_db['id'],
                #     "question": question_data_from_db['question_text'],
                #     "question_asked_on": question_data_from_db['created_at'],
                #     "answer": answer_result_from_llm,
                #     "answer_id": 0,
                #     "answered_on_time": datetime.now(),
                #     "answer_by_model": None,
                #     "answer_cost": None,
                #     "answer_token": None
                # }
        return response

    @app.get("/api/pool/{id}", response_model=Question_Response|PoolStatusResponse)
    def get_pool_status(id:int, db=Depends(get_db)):
        pool_data_from_db: PoolStatusResponse = None
        try:
            with db.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(
                    "SELECT id, question_id, status, created_at FROM pool WHERE id = %s",
                    (id,)
                )
                row = cursor.fetchone()
                if row is None:
                    raise HTTPException(404, "Not found")
                else:
                    pool_data_from_db = {
                        "pool_id": row['id'],
                        "question_id": row['question_id'],
                        "status": row['status'],
                        "created_at": row['created_at']
                    }
        except Exception as e:
            print("error in db")
            print(e)
            raise HTTPException(
                status_code=getattr(e, "status_code", 500),
                detail=f"DB error occurred: {str(e)}"  # Include the underlying error message in the response.
            )
        if pool_data_from_db['status'] == 'PENDING':
            return pool_data_from_db
        else:
            # as the pool status is set to COMPLETED the answer is stored to answer db, so returning answer
            answer_data_from_db = None
            try:
                with db.cursor(cursor_factory=RealDictCursor) as cursor:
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
                        (pool_data_from_db['question_id'],)
                    )
                    row = cursor.fetchone()
                    if row is None:
                        raise HTTPException(404, "Not found")
                    else:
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
                                "total_tokens": row['answer_total_tokens']
                            }
                        }
                return answer_data_from_db
            except Exception as e:
                raise HTTPException(
                    status_code=getattr(e, "status_code", 500),
                    detail=f"DB error occurred: {str(e)}"  # Include the underlying error message in the response.
                )

        
        pass
