"""
Background (multiprocess) worker for async question answering.

When POST /api/question is called with direct=false, this module:
  1. Asks the LLM to extract Wikipedia-friendly keywords from the question
  2. Fetches Wikipedia page summaries for those keywords
  3. Asks the LLM again to write a final answer grounded in that context
  4. Stores the answer and marks the pool job COMPLETED
"""

import multiprocessing
import requests
from datetime import datetime
from psycopg2.extras import RealDictCursor

from app.llm import llm
from app.db import get_connection


def store_answer_to_db(db, question_id, answer_result_from_llm):
    """
    Insert the final LLM answer (and usage metadata) for a question.

    Mirrors the helper in question_answer.py so the child process can persist
    results on its own DB connection without sharing the parent request connection.

    Args:
        db: Open psycopg2 connection owned by this worker process.
        question_id: FK to questions.id.
        answer_result_from_llm: dict from llm.call() with text, model, tokens, cost.

    Returns:
        RealDictRow with id, created_at on success; None on failure.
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

        db.commit()
        return answer_data_from_db
    except Exception as e:
        print("error occured in storing answer to db-->", e)
        db.rollback()  # Discard the failed transaction's database changes
        return None


def update_pool_entry_status(db, pool_id):
    """
    Mark a pool job as COMPLETED after the answer has been stored.

    Clients polling GET /api/pool/{id} will then see status COMPLETED and can
    fetch the answer via GET /api/answer/by_question_d/{question_id}.

    Args:
        db: Open psycopg2 connection.
        pool_id: pool table primary key.
    """
    try:
        with db.cursor(cursor_factory=RealDictCursor) as cursor:
            print('updating pool entry')
            cursor.execute(
                """
                UPDATE pool SET status = 'COMPLETED', updated_at = %s WHERE id = %s
                """,
                (datetime.now(), pool_id),
            )

        db.commit()
        print("pool entry updated")
        return
    except Exception as e:
        print("Error occured updating pool entry")
        print(e)
        db.rollback()  # Discard the failed transaction's database changes
        return None


def get_wiki_content_from_keywords(key_words_csv: str):
    """
    Fetch Wikipedia REST summary extracts for a comma-separated keyword list.

    Args:
        key_words_csv: Comma-separated keywords produced by the first LLM call
                       (e.g. "Python,programming language,Guido van Rossum").

    Returns:
        List of dicts: [{"keyword": "...", "content": "<extract or empty>"}, ...]
    """
    # Split CSV string from the LLM into individual search terms
    key_words_list = key_words_csv.split(",")
    wiki_entries = []
    # Wikipedia REST API summary endpoint (title goes after the trailing slash)
    wiki_url = "https://en.wikipedia.org/api/rest_v1/page/summary/"
    # Wikipedia requires a descriptive User-Agent for API clients
    headers = {
        "User-Agent": "MyWikiApp/1.0 (sahasrangshu.guha@wbdcontractor.com)"
    }
    for keyword in key_words_list:
        # Query params kept for compatibility / future MediaWiki Action API use
        params = {
            "action": "query",
            "generator": "search",
            "gsrsearch": keyword,
            "gsrlimit": 1,
            "prop": "extracts",
            "exintro": 1,
            "explaintext": 1,
            "format": "json",
            "formatversion": 2,
        }
        try:
            # Build page summary URL: spaces in titles become underscores
            api = wiki_url + keyword.strip().replace(" ", "_")
            response = requests.get(
                api,
                headers=headers,
                params=params,
                timeout=15,  # Avoid hanging the worker on slow Wikipedia responses
            )
            data = response.json()
            # Prefer the 'extract' field from the summary payload; default to empty
            wiki_entries.append({"keyword": keyword, "content": data.get("extract", "")})

        except Exception as e:
            # Skip failed keywords but continue gathering the rest
            print(e)
        continue
    return wiki_entries


def prepare_context(context_list: list[dict[str, str]]):
    """
    Flatten Wikipedia keyword/extract pairs into a single context string for the LLM.

    Args:
        context_list: Output of get_wiki_content_from_keywords().

    Returns:
        Multiline string of the form:
          keyword->
          <extract>
          ...
    """
    context = ""
    for entry in context_list:
        context += entry["keyword"]
        context += "->"
        context += "\n"
        context += entry["content"]
        context += "\n"
    return context


def multi_llm_worker(user_question: str, pool_id: int, question_id: int):
    """
    Entry point for the background process that produces an enriched answer.

    Pipeline:
      validate key → connect LLM → extract keywords → Wikipedia fetch →
      final answer with context → store answer → mark pool COMPLETED.

    Args:
        user_question: Original question text from the user.
        pool_id: Pool row to update when done.
        question_id: Question row to attach the answer to.
    """
    # Child process needs its own DB connection (cannot reuse the request connection)
    db = get_connection()
    try:
        key_validator_response = llm.validate_key()
        if key_validator_response['status'] != 200:
            print("OpenRouter key validation failed")
            return

        connection_result = llm.connect()
        if not connection_result:
            print("LLM connection failed")
            return

        # First LLM call: turn the question into a short CSV of Wikipedia keywords
        system_prompt = (
            "You are a content writer whoose job is to figureout the wikipedia friendly "
            "search keywords from a question or a statement from user. The output must be "
            "a comma separated sentence of keywords. Please note for context size limitation "
            "try to limit the keyword count to max 5 which are best matching for the user's question "
            "If the answer is not contained in the excerpts, say you do not have enough information from the document."
        )
        answer_result_from_llm = llm.call(system_prompt, user_question)
        print("csv from llm -->", answer_result_from_llm['text'])

        # Fetch Wikipedia extracts for each keyword
        wikipedia_content_list = get_wiki_content_from_keywords(answer_result_from_llm['text'])
        final_context = prepare_context(wikipedia_content_list)

        # Second LLM call: write a professional answer grounded in Wikipedia context
        system_prompt = (
            "You are a content writer whoose job is to prepare a professional content "
            "based on user provided question and given contexts. "
            "If the answer is not contained in the excerpts, say you do not have enough information."
        )
        user_prompt = f"""
            Context from the Wikipedia:
            {final_context}
            Question: {user_question}
        """
        final_answer_from_llm = llm.call(system_prompt, user_prompt)
        print("result --------->", final_answer_from_llm)

        # Persist answer, then flip pool status so clients know work is done
        store_answer_to_db(db, question_id, final_answer_from_llm)
        update_pool_entry_status(db, pool_id)

    except Exception as e:
        print('error occured while running child process -->', e)
        return e
    finally:
        # Always close the worker's DB connection
        db.close()


def handle_muilti_llm_child_process(question: str, pool_id: int, question_id: int):
    """
    Spawn a non-blocking multiprocessing.Process to run multi_llm_worker.

    Called from the FastAPI request handler so the HTTP response can return
    immediately with pool_id while work continues in the background.

    Args:
        question: User question text.
        pool_id: Pool job id for status updates.
        question_id: Question id for answer storage.
    """
    print("inside child process file")
    print("name -->", __name__)
    # Only start the process when imported as a package module under the FastAPI app
    # (avoids accidental double-start in some process entry scenarios)
    if __name__ == "app.multi_llm_child_process":
        print("inside main")
        multi_llm_process = multiprocessing.Process(
            target=multi_llm_worker,
            args=(question, pool_id, question_id),
        )
        # start() returns immediately; worker runs in a separate OS process
        multi_llm_process.start()
