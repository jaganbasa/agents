"""
Persistent HTTP API for the agent, so you don't have to spin up a new
container for every question. Run this as a long-lived service and
query it with curl/Postman/browser instead of `docker compose run`.

Endpoints:
  GET  /health         -> simple liveness check
  POST /ask {"query": "..."}  -> runs the agent and returns its answer
"""

from fastapi import FastAPI
from pydantic import BaseModel
import agent as agent_module

app = FastAPI(title="FDA Local Agent API")


class AskRequest(BaseModel):
    query: str


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/ask")
async def ask_endpoint(payload: AskRequest):
    answer = await agent_module.ask(payload.query)
    return {"query": payload.query, "answer": answer}
