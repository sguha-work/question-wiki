"""
Question Wiki API package.

This package contains the FastAPI application and supporting modules:
- main.py: FastAPI app entry point, CORS, health check, and route registration
- settings.py: Environment-based configuration (OpenRouter, Postgres)
- models.py: Pydantic request/response schemas
- db.py: PostgreSQL connection helpers and schema initialization
- llm.py: OpenRouter client, plus the Wikipedia tool used by call_with_tools
- wiki.py: Wikipedia fetch helpers invoked by that tool
- question_answer.py: Question/answer HTTP routes and DB persistence helpers
- multi_llm_child_process.py: Background worker that answers via the Wikipedia tool
"""
