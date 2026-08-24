"""
Core agent logic: builds a LangGraph agent wired to the MCP server's
tools and a local Llama model served by Ollama.

Can be used two ways:
1. CLI one-off: python agent.py "your question"
2. Imported by api_server.py to serve persistent HTTP requests.
"""

import asyncio
import sys

from langchain_ollama import ChatOllama
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain.agents import create_agent  # replaces deprecated langgraph.prebuilt.create_react_agent

OLLAMA_BASE_URL = "http://ollama:11434"
OLLAMA_MODEL = "llama3.1"
MCP_SERVER_URL = "http://mcp-server:8000/mcp"

SYSTEM_PROMPT = (
    "You are a research assistant with access to two kinds of tools: "
    "(1) tools to list/read files from a local data folder, and "
    "(2) tools to query the FDA's public openFDA database for drug "
    "labels, enforcement/recall reports, and NDC directory entries. "
    "Always call list_local_files first if the user references a local "
    "document and you don't know its exact filename. Never write out a "
    "tool call as plain text (e.g. do not output JSON describing a call) "
    "- you must use the actual tool-calling mechanism provided to you. "
    "If a tool doesn't exist for what's asked, say so plainly instead of "
    "inventing one. Always cite which tool you used and summarize "
    "findings clearly and concisely."
)

_agent_cache = None
_agent_lock = asyncio.Lock()


async def build_agent():
    """Builds (once) and returns the LangGraph agent, connected to the
    MCP tool server and the local Ollama model."""
    global _agent_cache
    async with _agent_lock:
        if _agent_cache is not None:
            return _agent_cache

        client = MultiServerMCPClient(
            {
                "fda_local_tools": {
                    "url": MCP_SERVER_URL,
                    "transport": "streamable_http",
                }
            }
        )
        tools = await client.get_tools()

        llm = ChatOllama(
            model=OLLAMA_MODEL,
            base_url=OLLAMA_BASE_URL,
            temperature=0,
        )

        # NOTE: langchain.agents.create_agent uses `system_prompt`,
        # not `prompt` (that kwarg belongs to the deprecated
        # langgraph.prebuilt.create_react_agent).
        _agent_cache = create_agent(llm, tools, system_prompt=SYSTEM_PROMPT)
        return _agent_cache


async def ask(query: str) -> str:
    agent = await build_agent()
    result = await agent.ainvoke({"messages": [{"role": "user", "content": query}]})
    return result["messages"][-1].content


async def _run_cli(query: str):
    answer = await ask(query)
    print("\n=== AGENT ANSWER ===")
    print(answer)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print('Usage: python agent.py "your question here"')
        sys.exit(1)
    user_query = " ".join(sys.argv[1:])
    asyncio.run(_run_cli(user_query))
