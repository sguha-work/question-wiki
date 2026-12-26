import os
import time

import psycopg2
from psycopg2 import OperationalError, ProgrammingError, Error as PsycopgError
from app.settings import settings

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://postgres:postgres@localhost:5432/questionwiki",
)

question_table_create_statement = """ 
    CREATE TABLE IF NOT EXISTS questions (
        id BIGSERIAL PRIMARY KEY,
        question_text TEXT NOT NULL,
        created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
    );
"""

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
    DB_NAME = settings.POSTGRES_DB
    DB_USER = settings.POSTGRES_USER
    DB_PASSWORD = settings.POSTGRES_PASSWORD
    DB_HOST = 'postgres' if settings.DB_HOST == 'localhost' else settings.DB_HOST  # or your server IP / hostname
    DB_PORT = settings.DB_PORT
    print("",DB_NAME,DB_HOST, DB_USER, DB_PASSWORD, DB_PORT)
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
            with conn.cursor() as cur:
                cur.execute("SELECT version();")
                row = cur.fetchone()
                if row:
                    return conn
                return None

    except KeyError as e:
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
    for _ in range(30):
        connection = None
        try:
            connection = get_connection()
            with connection.cursor() as cursor:
                cursor.execute(f"""
                    {question_table_create_statement}
                    {answer_table_create_statement}
                    {pool_table_create_statement}
                    """
                )
            connection.commit()
            return
        except psycopg2.OperationalError:
            if connection is not None:
                connection.close()
            time.sleep(2)
    raise RuntimeError("Database not reachable")

def get_db():
    connection = get_connection()
    try:
        yield connection
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
