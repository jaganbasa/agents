# FDA Local Agent (MCP + Llama + Docker)

An agentic AI system that answers questions by deciding, at runtime, whether
to read local documents from a data folder or query the FDA's public
`openFDA` API — powered by a locally-hosted Llama model and orchestrated
through a Model Context Protocol (MCP) server. Fully containerized with
Docker Compose.

## Architecture

```
┌─────────────┐        streamable-http         ┌──────────────────┐
│    agent    │ ───────────────────────────────▶│   mcp-server     │
│ (LangGraph  │   MCP tool discovery + calls     │ (FastMCP, :8000) │
│  + Llama)   │◀─────────────────────────────────│                  │
└──────┬──────┘                                  └────────┬─────────┘
       │ chat completions (Ollama API)                    │
       ▼                                          reads local files
┌─────────────┐                                   queries openFDA API
│   ollama    │                                            │
│ (llama3.1,  │                                   ┌────────▼─────────┐
│   :11434)   │                                   │  ../data folder  │
└─────────────┘                                   │  (PDFs, text)    │
                                                    └──────────────────┘
```

Three containers work together:

- **ollama** — serves the `llama3.1` model locally via an OpenAI-style chat API.
- **mcp-server** — a FastMCP server exposing tools to (a) list/read files
  from a local `data/` folder (including PDF text extraction) and (b) query
  three openFDA endpoints: drug labels, enforcement/recall reports, and the
  NDC directory.
- **agent** — a LangChain `create_agent` (v1 API) ReAct-style agent that
  connects to the MCP server, discovers its tools, and uses the local Llama
  model to decide which tool(s) to call based on the user's question.

The agentic behavior comes from the LLM reasoning over each tool's
docstring/description and choosing the right one — no hardcoded routing logic
decides "local file" vs "FDA lookup"; the model decides.

## Project Structure

```
fda_local_agent_mcp/
├── data/                          # sibling folder — your source documents
│   ├── Zenith Solutions Scenario.pdf
│   └── Complete_with_Docusign_Employee_Agreement....pdf
└── code/
    ├── Dockerfile                 # shared image for mcp-server + agent
    ├── docker-compose.yml         # orchestrates ollama, mcp-server, agent
    ├── requirements.txt
    ├── mcp_server.py              # MCP tool server
    └── agent.py                   # LangGraph/LangChain agent (CLI entrypoint)
```

`data/` sits one level above `code/`, so all bind mounts in
`docker-compose.yml` use `../data:/data`.

## Tools Exposed by the MCP Server

| Tool | Purpose |
|---|---|
| `list_local_files` | Lists all files in the mounted `data/` folder |
| `read_local_file` | Reads a file's text; auto-extracts text from PDFs via `pypdf` |
| `search_fda_drug_labels` | Queries `openFDA` `/drug/label.json` (indications, warnings, dosage) |
| `search_fda_enforcement` | Queries `openFDA` `/drug/enforcement.json` (recalls) |
| `search_fda_ndc` | Queries `openFDA` `/drug/ndc.json` (product/manufacturer directory) |

## Prerequisites

- Docker Desktop (with the `C:` drive shared, for Windows/WSL2 backend)
- ~6 GB free disk space for the `llama3.1` model
- Internet access on first run only, to pull the Ollama image and model

## Setup and First Run

```powershell
cd C:\databox\AI_ML_Learning\fda_local_agent_mcp\code
docker compose up --build
```

The first run downloads the `llama3.1` model (~4.9 GB) into a persistent
Docker volume (`ollama_data`), so subsequent runs start much faster. The
`ollama` service's healthcheck (`ollama list | grep -q llama3.1`) blocks the
`agent` service from starting until the model is fully pulled, avoiding
"model not found" race conditions.

## Running Queries

The `agent` container is a one-shot CLI script — pass your question as an
argument via `docker compose run`:

```powershell
docker compose run --rm agent python agent.py "get the details of drug for Dementia"
docker compose run --rm agent python agent.py "list the local files"
docker compose run --rm agent python agent.py "summarize Zenith Solutions Scenario.pdf"
docker compose run --rm agent python agent.py "any FDA recalls for insulin?"
```

### Example Output

```
=== AGENT ANSWER ===
Based on the tool call response, the details of the drug for Dementia are as follows:

* Brand Name: Dementia Drops 2117
* Generic Name: Dementia Drops
* Manufacturer Name: Professional Complementary Health Formulas
* Product NDC: 63083-2117
* Product Type: Human OTC Drug
...
```

## Key Implementation Notes

- **MCP transport**: `streamable-http`, not `stdio`, so the `agent` and
  `mcp-server` containers can communicate over the Docker network
  (`http://mcp-server:8000/mcp`) rather than sharing a single process.
- **Agent API**: uses `langchain.agents.create_agent` (the current v1
  replacement for the deprecated `langgraph.prebuilt.create_react_agent`).
  Note the keyword is `system_prompt=`, not `prompt=` — a common migration
  pitfall.
- **PDF support**: `read_local_file` detects `.pdf` extensions and extracts
  text via `pypdf` page-by-page; plain text files are read directly. Scanned/
  image-only PDFs return an explicit "no extractable text" message rather
  than garbage, signaling that OCR would be needed instead.
- **openFDA rate limits**: unauthenticated requests are capped around
  1,000/day; add an `api_key` parameter to `_fda_get` in `mcp_server.py` if
  you need higher volume (up to ~120,000/day with a free key).

## Troubleshooting Log (Issues Hit and Fixed During Development)

| Symptom | Root Cause | Fix |
|---|---|---|
| `failed to read dockerfile: open Dockerfile` | File saved as `Dockerfile.dockerfile` instead of `Dockerfile` | Rename to exactly `Dockerfile`, no extension |
| `model 'llama3.1' not found (404)` | Agent started before Ollama finished pulling the model | Added healthcheck (`ollama list \| grep llama3.1`) + `depends_on: condition: service_healthy` |
| `Error loading ASGI app. Could not import module "api_server"` | `docker-compose.yml`'s `agent` service `command` was set to `uvicorn api_server:app`, but no `api_server.py` exists yet | Reverted `command` to `["python", "agent.py", ...]` for one-shot CLI use |
| `create_agent() got an unexpected keyword argument 'prompt'` | `langchain.agents.create_agent` (v1 API) uses `system_prompt=`, not the older `create_react_agent`'s `prompt=` | Changed kwarg to `system_prompt=SYSTEM_PROMPT` |
| Bind mount showed no files | `docker-compose.yml` used `./data:/data` while `data/` was a sibling of `code/`, not a child | Changed to `../data:/data` |

## Planned Next Step: Persistent HTTP API

`agent.py` is already structured to be imported by a future `api_server.py`
(a small FastAPI wrapper exposing `ask()` behind a `/query` endpoint), so the
system can run as a long-lived service queried via `curl` instead of a
one-shot CLI invocation per question. `docker-compose.yml`'s `agent` service
command would then switch to:

```yaml
command: ["uvicorn", "api_server:app", "--host", "0.0.0.0", "--port", "8001"]
```

This file has not been built yet — it's the next milestone for this project.
# agents
