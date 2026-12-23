from app.models import Question_Request, Question_Response
from app.llm import llm
from datetime import datetime
from fastapi import HTTPException
def question_answer(app):
    @app.post("/api/question", response_model=Question_Response)
    def ask_question(qsn_input: Question_Request):
        qsn = qsn_input.question
        print("question", qsn)
        if not qsn:
            raise HTTPException(400, "Question must not be empty")
        else:
            if qsn_input.direct:
                key_validator_response = llm.validate_key()
                print(key_validator_response)
                if key_validator_response['status'] == 200:
                    connection_result = llm.connect()
                    if connection_result:
                        system_prompt = (
                            "You are a content writer whoose job is to prepare a professional content based on user provided question. "
                            "If the answer is not contained in the excerpts, say you do not have enough information."
                        )
                        result = llm.call(system_prompt, qsn)
                        response: Question_Response = {
                            "question": qsn,
                            "question_asked_on": datetime.now(),
                            "answer": result,
                            "answer_id": 0,
                            "answered_on_time": datetime.now()
                        }
                        return response
                    else:
                        response: Question_Response = {
                            "question": qsn,
                            "question_asked_on": datetime.now(),
                            "answer": "",
                            "answer_id": 0,
                            "answered_on_time": datetime.now()
                        }
                else:
                    response: Question_Response = {
                        "question": qsn,
                        "question_asked_on": datetime.now(),
                        "answer": result,
                        "answer_id": 0,
                        "answered_on_time": datetime.now()
                    }
            else:
                response: Question_Response = {
                    "question": qsn,
                    "question_asked_on": datetime.now(),
                    "answer": result,
                    "answer_id": 0,
                    "answered_on_time": datetime.now()
                }
        return response
    pass