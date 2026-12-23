import os
import time

import psycopg2


DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://postgres:postgres@localhost:5432/questionwiki",
)


def get_connection():
    url = DATABASE_URL
    if url.startswith("postgresql+psycopg2://"):
        url = url.replace("postgresql+psycopg2://", "postgresql://", 1)
    return psycopg2.connect(url)


def init_db():
    for _ in range(30):
        connection = None
        try:
            connection = get_connection()
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    CREATE TABLE questions (
                        id BIGSERIAL PRIMARY KEY,
                        question_text TEXT NOT NULL,
                        created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
                    );

                    CREATE TABLE answers (
                        id BIGSERIAL PRIMARY KEY,
                        question_id BIGINT NOT NULL,
                        answer_text TEXT NOT NULL,
                        is_correct BOOLEAN DEFAULT FALSE,
                        created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
                        CONSTRAINT fk_question
                            FOREIGN KEY (question_id)
                            REFERENCES questions(id)
                            ON DELETE CASCADE
                    );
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
