# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is an **EPAM DIAL General Purpose AI Agent** — an educational course project for building a multi-tool AI agent on the [EPAM DIAL Platform](https://epam-rail.com/). The agent runs as a standalone Python service that integrates with DIAL Core, using GPT-4o as the orchestration model with a set of pluggable tools.

**Project status:** The infrastructure (models, utils, data structures) is pre-built. Core implementation files are marked with `TODO` comments for the developer to implement following the step-by-step README guide.

## Running the Project

```bash
# Start all DIAL platform services (chat UI, core, redis, adapters, optional MCP servers)
docker-compose up

# Run the agent application (port 5030)
python -m task.app

# Access the chat at http://localhost:3000/
```

Install dependencies:
```bash
pip install -r requirements.txt
```

There are no automated tests — validation is done manually through the Chat UI at `http://localhost:3000/`.

## Architecture

```
DIAL Chat (port 3000)
    → DIAL Core (port 8080)
        → GeneralPurposeAgent (port 5030)  ← this project
            → Orchestration Model (GPT-4o via DIAL adapter)
            → Tools: FileExtraction, RAG, ImageGeneration, MCP, PythonInterpreter
```

**Request flow:**
1. Chat sends message to DIAL Core
2. Core routes to the agent at port 5030
3. `app.py` initializes tools and passes to the `GeneralPurposeAgent`
4. Agent unpacks conversation history (including tool call state from `custom_content.state`)
5. Agent calls the orchestration model in a loop, executing any tool calls until a final answer is produced
6. Response is streamed back through DIAL Core to the Chat UI

## Key Components

**`task/app.py`** — FastAPI entry point. Creates the DIAL application, initializes all tool instances, and defines the `chat_completion` handler that creates a `GeneralPurposeAgent` per request.

**`task/agent.py`** — The orchestration loop. Calls the LLM, dispatches tool calls in parallel (`asyncio.gather`), and recurses until the model returns a non-tool response.

**`task/prompts.py`** — System prompt definition.

**`task/tools/base.py`** — Abstract `BaseTool` class. All tools inherit from this and implement `_execute()`. Schema for function calling is auto-generated from the `properties` and `required` fields. Error handling is provided by the base class template method.

**`task/tools/deployment/base.py`** — Abstract base for tools that call other DIAL-hosted models (e.g., DALL-E-3). Handles auth headers and streaming from sub-model calls.

**`task/tools/mcp/`** — MCP protocol integration. `mcp_client.py` manages connections to MCP servers; `mcp_tool.py` wraps any MCP tool as a `BaseTool`. Tools are discovered dynamically at agent startup.

**`task/tools/rag/`** — Semantic search using FAISS + `all-MiniLM-L6-v2` embeddings. `document_cache.py` caches FAISS indexes per conversation+file with a 24-hour TTL and background cleanup.

**`task/utils/history.py`** — Unpacks DIAL conversation history, including restoring prior tool call results from `custom_content.state` (tool results are stored in state, not in regular message content, for privacy/security).

## Tool Plugin Pattern

To add a new tool:
1. Create a class inheriting from `BaseTool` (or `DeploymentTool` for model-backed tools)
2. Define `name`, `description`, `properties`, and `required` class attributes
3. Implement the `async _execute(params: ToolCallParams) -> str` method
4. Register the instance in the tool list in `task/app.py`

## MCP Servers

Two optional MCP servers are defined in `docker-compose.yml`:
- **DuckDuckGo search** — port 8051
- **Python interpreter** — port 8050 (stateful Jupyter kernel)

The agent connects to these on startup and exposes their tools dynamically.

## DIAL Configuration

- **`core/config.json`** — Defines DIAL applications and model deployments (which models are available to the agent)
- **`settings/settings.json`** — DIAL Core server config (port 8080, identity providers)
- The agent itself is registered in `core/config.json` as an application pointing to `http://host.docker.internal:5030`
