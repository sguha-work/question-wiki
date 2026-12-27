"""
Application settings loaded from environment variables and optional .env file.

Used by db.py (Postgres credentials) and llm.py (OpenRouter API key).
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Central configuration object for the API.

    Values are read from environment variables (Docker Compose / shell) or from
    a local .env file during development. Docker-injected env vars take priority.
    """

    # OpenRouter API key used by the LLM client to call chat completions
    OPENROUTER_KEY: str

    # PostgreSQL credentials and connection details
    POSTGRES_USER: str
    POSTGRES_PASSWORD: str
    POSTGRES_DB: str
    DB_HOST: str
    DB_PORT: str

    # Loads local .env during development; Docker env vars override these automatically.
    # extra="ignore" skips unknown keys so unrelated env vars do not cause validation errors.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


# Single shared instance imported by other modules (db, llm, etc.)
settings = Settings()
