# Unified standup bot (Streamlit + Merge Agent Handler)

A minimal Streamlit app that syncs work items from **Trello**, **GitHub**, **Linear**, and **Jira** through [Merge Agent Handler](https://www.merge.dev/merge-agent-handler) (MCP), then answers standup-style questions through **[LiteLLM](https://docs.litellm.ai/docs/)**, so you can point one chat integration at **OpenAI**, **Ollama**, **Anthropic**, and other providers by changing a model string (and optional API base).

This repository is **open source** under the [MIT License](LICENSE). You are welcome to copy, modify, and learn from the code. See [CONTRIBUTING.md](CONTRIBUTING.md) for how to propose changes.

## How it works (architecture)

```mermaid
flowchart LR
  subgraph ui [Streamlit app]
    App[app.py]
  end
  subgraph core [Python modules under src/]
    MCP[merge_mcp MergeMCPClient]
    Sync[issue_sync]
    Agent[agent loop]
    Models[models WorkItem]
  end
  subgraph remote [External services]
    Merge[Merge Agent Handler MCP]
    LLM[LiteLLM routed APIs]
  end
  App --> MCP
  App --> Sync
  App --> Agent
  Sync --> MCP
  Agent --> MCP
  Agent --> LLM
  Sync --> Models
  App --> Models
  MCP --> Merge
```

1. **`MergeMCPClient`** ([`src/merge_mcp/client.py`](src/merge_mcp/client.py)) connects to Merge’s streamable HTTP MCP endpoint, lists tools, and invokes them. Helpers live in [`src/merge_mcp/util.py`](src/merge_mcp/util.py) (for example matching tool names by connector hint + suffix).
2. **`run_issue_sync`** ([`src/issue_sync.py`](src/issue_sync.py)) discovers the right MCP tools per connector, calls them, and normalizes responses into **`WorkItem`** records ([`src/models/work_item.py`](src/models/work_item.py)).
3. **`run_standup_agent_turn`** ([`src/agent/loop.py`](src/agent/loop.py)) builds a standup-oriented system prompt (including a trimmed work-item index), exposes Merge tools via OpenAI-shaped tool definitions, and runs a short tool-calling loop through **LiteLLM** so answers can stay grounded in live data while you switch models easily.

Entry point: [`app.py`](app.py) (adds `src/` to `sys.path`, loads optional `.env`, wires sidebar + chat).

## Repository layout

| Path | Role |
| --- | --- |
| [`app.py`](app.py) | Streamlit UI, session state, LLM model selection |
| [`src/merge_mcp/`](src/merge_mcp/) | MCP session client and tool serialization |
| [`src/issue_sync.py`](src/issue_sync.py) | Sync from GitHub / Linear / Trello / Jira into `WorkItem` |
| [`src/agent/loop.py`](src/agent/loop.py) | Standup chat agent with tool calling (LiteLLM) |
| [`src/llm/chat.py`](src/llm/chat.py) | Thin `litellm.acompletion` wrapper |
| [`src/models/work_item.py`](src/models/work_item.py) | Shared `WorkItem` / `WorkItemSource` model |
| [`src/ui/theme.py`](src/ui/theme.py) | Streamlit theme helpers |
| [`requirements.txt`](requirements.txt) | Runtime dependencies |
| [`.streamlit/secrets.toml.example`](.streamlit/secrets.toml.example) | Template for local secrets |

## Reusing this code in your own project

- **MCP only:** Instantiate `MergeMCPClient` with your Merge API host, tool pack id, registered user id, and API key; use `list_tool_specs` / `call_tool` with an MCP `ClientSession` the same way [`MergeMCPClient`](src/merge_mcp/client.py) does, or copy the client module into your app.
- **Sync logic only:** Import `SyncConfig` and `run_issue_sync` from `issue_sync` if your `PYTHONPATH` includes `src/` (or mirror the `sys.path` pattern from `app.py`).
- **Agent pattern:** The loop in `agent/loop.py` is a self-contained example of “LiteLLM chat + Merge MCP tools + work-item context” you can adapt to other UIs or CLIs. Switch providers by changing `LLM_MODEL` (for example `gpt-4o-mini`, `ollama/llama3.2`) and setting the matching env vars from the LiteLLM docs.

Requirements: **Python 3.11+** recommended (the project is tested with recent 3.x releases). Dependencies are listed in `requirements.txt`.

## Prerequisites

1. Merge Agent Handler account and **Production** or **Test** access key from [ah.merge.dev](https://ah.merge.dev/settings/api-keys).
2. A **Tool Pack** that includes the **Trello**, **GitHub**, **Linear**, and **Jira** connectors (enable read/list tools such as `search_issues` for Jira).
3. A **Registered User** linked to that tool pack, with each connector authenticated via Merge **Link** (OAuth) for that user.
4. LLM access for your chosen model: for example `OPENAI_API_KEY` for OpenAI models, or local **Ollama** with an OpenAI-compatible base URL (see `LLM_MODEL` / optional `LLM_API_BASE` below). Tool-calling quality depends on the model.

## Configuration

Copy [`.streamlit/secrets.toml.example`](.streamlit/secrets.toml.example) to `.streamlit/secrets.toml` and fill in:

| Key | Description |
| --- | --- |
| `MERGE_AGENT_HANDLER_API_KEY` | Merge Agent Handler API key (Bearer token) |
| `MERGE_TOOL_PACK_ID` | Tool pack UUID |
| `MERGE_REGISTERED_USER_ID` | Registered user UUID |
| `MERGE_API_HOST` | Optional. Default `https://ah-api.merge.dev` (test stacks may use `https://ah-api-develop.merge.dev`) |
| `LLM_MODEL` | LiteLLM model id, e.g. `gpt-4o-mini`, `openai/gpt-4o-mini`, `ollama/llama3.2`, `anthropic/claude-3-5-haiku-20241022` |
| `LLM_API_BASE` | Optional. Custom OpenAI-compatible base URL (local Ollama: `http://127.0.0.1:11434/v1`) |
| `OPENAI_API_KEY` | When using OpenAI or OpenAI-compatible models that expect this key (see LiteLLM provider docs) |
| `OPENAI_MODEL` | Optional legacy fallback if `LLM_MODEL` is unset |
| `OLLAMA_BASE_URL` | Optional legacy; prefills **Optional API base URL** only when the default model id starts with `ollama/` and `LLM_API_BASE` is unset |
| `OLLAMA_MODEL` | Deprecated; set `LLM_MODEL` to `ollama/<name>` instead |
| `GITHUB_OWNER` / `GITHUB_REPO` | Optional defaults for GitHub issue sync |
| `LINEAR_TEAM_ID` | Optional Linear team filter |
| `TRELLO_BOARD_IDS` | Optional comma-separated Trello board ids |
| `JIRA_PROJECT_KEY` | Optional default Jira project key (used to build `project = KEY ORDER BY updated DESC`) |
| `JIRA_JQL` | Optional Jira JQL for sync (overrides project key when set; must be a bounded query per Merge/Jira rules) |

Optional [`.env.example`](.env.example) keys can be loaded if you use `python-dotenv` outside Streamlit; the app reads **Streamlit secrets** first.

Never commit real secrets. Use `.gitignore`d files only.

## Run

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

Use the sidebar **Refresh work items** to pull issues/cards via Merge MCP. Large backlogs are capped per source (defaults shown in the UI).

## MCP URL

```
{MERGE_API_HOST}/api/v1/tool-packs/{MERGE_TOOL_PACK_ID}/registered-users/{MERGE_REGISTERED_USER_ID}/mcp
```

Tool names are discovered dynamically (Merge often prefixes tools, for example `github__get_issues`, `jira__search_issues`). The sync and agent layers match tools by **connector hint + suffix**, not hard-coded unprefixed names.

## Notes

- **Jira sync** uses **Jira JQL** or **Jira project key** when set; otherwise it defaults to issues **assigned to the linked user** (`assignee = currentUser() ORDER BY updated DESC`). The chat agent can still call Jira tools at runtime if they are enabled in your Tool Pack.
- **GitHub sync** uses **owner** and **repo** when both are set (repo-scoped issues). If either is blank, sync uses **search_issues** with `assignee:@me` when that tool exists in the pack (otherwise GitHub returns no items until owner/repo are set).
- If a connector is not linked or a source raises an error, that source is skipped (warning in logs) and other sources still sync; the Streamlit UI surfaces errors only when the whole sync fails (e.g. MCP session or listing tools).
- Ollama tool calling varies by model; prefer recent models with documented tool support. If the model ignores tools, answers may be less grounded in live data.

## License

[MIT](LICENSE).
