"""
MCP Server: exposes tools to read local data files and to query the
openFDA public API (drug labels, enforcement reports, NDC directory).

Run standalone for testing:
    python mcp_server.py
Runs on streamable-http transport so the agent container can reach it
over the docker network at http://mcp-server:8000/mcp
"""

import os
import json
import requests
from mcp.server.fastmcp import FastMCP

DATA_DIR = os.environ.get("DATA_DIR", "/data")
FDA_BASE_URL = "https://api.fda.gov"

mcp = FastMCP(
    name="FDA-Local-Data-Server",
    host="0.0.0.0",
    port=8000,
)


# ---------- LOCAL FOLDER TOOLS ----------

@mcp.tool()
def list_local_files() -> list[str]:
    """
    List all files available in the local data folder mounted into
    this container. Use this first to discover what local documents
    exist before reading one.
    """
    if not os.path.isdir(DATA_DIR):
        return []
    return sorted(os.listdir(DATA_DIR))


@mcp.tool()
def read_local_file(filename: str, max_chars: int = 8000) -> str:
    """
    Read the text content of a specific file from the local data folder.
    Args:
        filename: exact name of the file as returned by list_local_files.
        max_chars: truncate content to this many characters to protect
                   the LLM context window.
    """
    path = os.path.join(DATA_DIR, filename)
    if not os.path.abspath(path).startswith(os.path.abspath(DATA_DIR)):
        return "Error: path traversal outside data directory is not allowed."
    if not os.path.isfile(path):
        return f"Error: file '{filename}' not found in {DATA_DIR}."
    with open(path, "r", errors="ignore") as f:
        content = f.read(max_chars)
    return content


# ---------- FDA API TOOLS (openFDA) ----------

def _fda_get(endpoint: str, search: str, limit: int) -> dict:
    url = f"{FDA_BASE_URL}{endpoint}"
    params = {"search": search, "limit": limit}
    try:
        resp = requests.get(url, params=params, timeout=15)
        resp.raise_for_status()
        return resp.json()
    except requests.exceptions.HTTPError as e:
        return {"error": str(e), "status_code": resp.status_code}
    except Exception as e:
        return {"error": str(e)}


@mcp.tool()
def search_fda_drug_labels(drug_name: str, limit: int = 5) -> str:
    """
    Search FDA drug labeling data (indications, warnings, dosage) for a
    given drug name using the openFDA /drug/label endpoint.
    Args:
        drug_name: brand or generic drug name, e.g. "donepezil" or "aricept".
        limit: max number of records to return (default 5).
    """
    search = f'openfda.brand_name:"{drug_name}" OR openfda.generic_name:"{drug_name}"'
    data = _fda_get("/drug/label.json", search, limit)
    return json.dumps(data)[:8000]


@mcp.tool()
def search_fda_enforcement(drug_name: str, limit: int = 5) -> str:
    """
    Search FDA drug enforcement (recall) reports for a given drug name
    using the openFDA /drug/enforcement endpoint.
    Args:
        drug_name: product description keyword, e.g. "insulin".
        limit: max number of records to return (default 5).
    """
    search = f'product_description:"{drug_name}"'
    data = _fda_get("/drug/enforcement.json", search, limit)
    return json.dumps(data)[:8000]


@mcp.tool()
def search_fda_ndc(drug_name: str, limit: int = 5) -> str:
    """
    Search the FDA National Drug Code (NDC) directory for product,
    dosage form, and manufacturer information.
    Args:
        drug_name: brand or generic drug name.
        limit: max number of records to return (default 5).
    """
    search = f'brand_name:"{drug_name}" OR generic_name:"{drug_name}"'
    data = _fda_get("/drug/ndc.json", search, limit)
    return json.dumps(data)[:8000]


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
