"""
FastAPI application entry point for the Question Wiki API.

Creates the app, enables CORS for the UI, initializes the database on startup,
exposes a health check, and registers question/answer routes.
"""


from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.wiki import wiki

# Create the FastAPI app instance (title appears in /docs and OpenAPI schema)
app = FastAPI(title="Question Wiki API")
mcp = app.mcp()
@mcp.tool
async def get_wiki_context(words):
    return await wiki.get_wiki_context(words)
# Allow the UI (and any origin) to call this API from the browser during development.
# allow_origins=["*"] is permissive; tighten for production if needed.
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)



@app.get("/api/health")
def health():
    """
    Liveness probe for Docker / load balancers / quick checks.

    Returns:
        {"status": "ok"} when the API process is up (does not verify DB or LLM).
    """
    return {"status": "ok"}

class ContextRequest(BaseModel):
    keywords: str
class ContextResponse(BaseModel):
    context: str
@app.post("/wiki", response_model = ContextResponse)
async def combined_endpoint(payload:ContextRequest):
    print("payload", payload)
    context = await get_wiki_context(payload.keywords)
    return_value: ContextResponse = {"context": context}
    return return_value