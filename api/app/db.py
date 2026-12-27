"""
Database helpers for PostgreSQL.

Provides connection creation, schema initialization (questions / answers / pool),
and a FastAPI dependency (`get_db`) that yields a connection per request.
"""

import os
import time

import psycopg2
from psycopg2 import OperationalError, ProgrammingError, Error as PsycopgError
from app.settings import settings

# Fallback DATABASE_URL if needed by tooling; primary connection uses settings fields below
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://postgres:postgres@localhost:5432/questionwiki",
)

# DDL: stores each submitted question text and when it was created
question_table_create_statement = """ 
    CREATE TABLE IF NOT EXISTS questions (
        id BIGSERIAL PRIMARY KEY,
        question_text TEXT NOT NULL,
        created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
    );
"""

# DDL: stores LLM answers linked to a question, plus model/cost/token metadata
answer_table_create_statement = """
    CREATE TABLE IF NOT EXISTS answers (
        id BIGSERIAL PRIMARY KEY,
        question_id BIGINT NOT NULL,
        answer_text TEXT NOT NULL,
        answer_by_model TEXT DEFAULT '',
        created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
        answer_cost BIGINT DEFAULT 0,
        answer_prompt_tokens BIGINT DEFAULT 0,
        answer_completion_tokens BIGINT DEFAULT 0,
        answer_total_tokens BIGINT DEFAULT 0,
        CONSTRAINT fk_question
            FOREIGN KEY (question_id)
            REFERENCES questions(id)
            ON DELETE CASCADE
    );
"""

# DDL: async job tracker; clients poll this until status becomes COMPLETED
pool_table_create_statement = """
    CREATE TABLE IF NOT EXISTS pool (
        id BIGSERIAL PRIMARY KEY,
        question_id BIGINT NOT NULL,
        status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
        created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
        CHECK (status IN ('PENDING', 'COMPLETED'))
    );
"""


def get_connection():
    """
    Open a PostgreSQL connection using credentials from Settings.

    Inside Docker Compose, host 'localhost' is remapped to the 'postgres' service
    name so the API container can reach the DB on the compose network.

    Returns:
        An open psycopg2 connection on success, or None if the version probe fails.
    Raises:
        KeyError, OperationalError, ProgrammingError, or PsycopgError on failure.
    """
    DB_NAME = settings.POSTGRES_DB
    DB_USER = settings.POSTGRES_USER
    DB_PASSWORD = settings.POSTGRES_PASSWORD
    # Compose DNS: use service name 'postgres' when settings say localhost
    DB_HOST = 'postgres' if settings.DB_HOST == 'localhost' else settings.DB_HOST
    DB_PORT = settings.DB_PORT
    print("", DB_NAME, DB_HOST, DB_USER, DB_PASSWORD, DB_PORT)
    conn = None
    try:
        # connect_timeout prevents the app from hanging if the DB is unreachable
        with psycopg2.connect(
            dbname=DB_NAME,
            user=DB_USER,
            password=DB_PASSWORD,
            host=DB_HOST,
            port=DB_PORT,
            connect_timeout=5,
        ) as conn:
            # Lightweight connectivity check: fetch server version
            with conn.cursor() as cur:
                cur.execute("SELECT version();")
                row = cur.fetchone()
                if row:
                    return conn
                return None

    except KeyError as e:
        # Missing env var referenced during settings/access
        print("Missing required environment variable: %s", e)
        raise
    except OperationalError as e:
        # Network issues, wrong password, DB down, or timeout
        print("Database connection failed: %s", e)
        raise
    except ProgrammingError as e:
        # Syntax errors, missing table/column, or permission issues
        print("SQL query error: %s", e)
        raise
    except PsycopgError as e:
        # Catch-all for any other psycopg-specific errors
        print("Unexpected database error: %s", e)
        raise
    return None


def init_db():
    """
    Ensure schema tables exist, retrying while Postgres becomes ready.

    Called once on FastAPI startup. Retries up to 30 times with a 2s delay
    between attempts so the API can start before Postgres is fully healthy.

    Raises:
        RuntimeError if the database remains unreachable after all retries.
    """
    for _ in range(30):
        connection = None
        try:
            connection = get_connection()
            with connection.cursor() as cursor:
                # Create questions, answers, and pool tables if they do not exist yet
                cursor.execute(f"""
                    {question_table_create_statement}
                    {answer_table_create_statement}
                    {pool_table_create_statement}
                    """
                )
            connection.commit()
            return  # Schema ready; exit retry loop
        except psycopg2.OperationalError:
            # DB not ready yet — close and wait before next attempt
            if connection is not None:
                connection.close()
            time.sleep(2)
    raise RuntimeError("Database not reachable")


def get_db():
    """
    FastAPI dependency that yields a DB connection for the lifetime of a request.

    On error, rolls back the transaction. Always closes the connection in finally.
    Usage: `db=Depends(get_db)` on route handlers.
    """
    connection = get_connection()
    try:
        yield connection  # Hand connection to the route handler
    except Exception:
        connection.rollback()  # Undo any partial writes on failure
        raise
    finally:
        connection.close()  # Always release the connection back to the server
