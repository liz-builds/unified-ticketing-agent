# Unified standup bot (Streamlit + Merge Agent Handler)

A minimal Streamlit app that syncs work items from **Trello**, **GitHub**, **Linear**, and **Jira** through [Merge Agent Handler](https://www.merge.dev/merge-agent-handler) (MCP), then answers standup-style questions with **OpenAI** or an **OpenAI-compatible** local model (for example **Ollama**).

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
    LLM[OpenAI or Ollama API]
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
3. **`run_standup_agent_turn`** ([`src/agent/loop.py`](src/agent/loop.py)) builds a standup-oriented system prompt (including a trimmed work-item index), exposes Merge tools to the model via the OpenAI SDK, and runs a short tool-calling loop so answers can stay grounded in live data.

Entry point: [`app.py`](app.py) (adds `src/` to `sys.path`, loads optional `.env`, wires sidebar + chat).

## Repository layout

| Path | Role |
| --- | --- |
| [`app.py`](app.py) | Streamlit UI, session state, provider selection |
| [`src/merge_mcp/`](src/merge_mcp/) | MCP session client and tool serialization |
| [`src/issue_sync.py`](src/issue_sync.py) | Sync from GitHub / Linear / Trello / Jira into `WorkItem` |
| [`src/agent/loop.py`](src/agent/loop.py) | Standup chat agent with tool calling |
| [`src/models/work_item.py`](src/models/work_item.py) | Shared `WorkItem` / `WorkItemSource` model |
| [`src/ui/theme.py`](src/ui/theme.py) | Streamlit theme helpers |
| [`requirements.txt`](requirements.txt) | Runtime dependencies |
| [`.streamlit/secrets.toml.example`](.streamlit/secrets.toml.example) | Template for local secrets |

## Reusing this code in your own project

- **MCP only:** Instantiate `MergeMCPClient` with your Merge API host, tool pack id, registered user id, and API key; use `list_tool_specs` / `call_tool` with an MCP `ClientSession` the same way [`MergeMCPClient`](src/merge_mcp/client.py) does, or copy the client module into your app.
- **Sync logic only:** Import `SyncConfig` and `run_issue_sync` from `issue_sync` if your `PYTHONPATH` includes `src/` (or mirror the `sys.path` pattern from `app.py`).
- **Agent pattern:** The loop in `agent/loop.py` is a self-contained example of “OpenAI-compatible chat + Merge MCP tools + work-item context” you can adapt to other UIs or CLIs.

Requirements: **Python 3.11+** recommended (the project is tested with recent 3.x releases). Dependencies are listed in `requirements.txt`.

## Prerequisites

1. Merge Agent Handler account and **Production** or **Test** access key from [ah.merge.dev](https://ah.merge.dev/settings/api-keys).
2. A **Tool Pack** that includes the **Trello**, **GitHub**, **Linear**, and **Jira** connectors (enable read/list tools such as `search_issues` for Jira).
3. A **Registered User** linked to that tool pack, with each connector authenticated via Merge **Link** (OAuth) for that user.
4. For OpenAI: an API key. For local OSS: Ollama (or similar) exposing `POST /v1/chat/completions` with tool calling support on your chosen model.

## Configuration

Copy [`.streamlit/secrets.toml.example`](.streamlit/secrets.toml.example) to `.streamlit/secrets.toml` and fill in:

| Key | Description |
| --- | --- |
| `MERGE_AGENT_HANDLER_API_KEY` | Merge Agent Handler API key (Bearer token) |
| `MERGE_TOOL_PACK_ID` | Tool pack UUID |
| `MERGE_REGISTERED_USER_ID` | Registered user UUID |
| `MERGE_API_HOST` | Optional. Default `https://ah-api.merge.dev` (test stacks may use `https://ah-api-develop.merge.dev`) |
| `OPENAI_API_KEY` | Required when using OpenAI provider |
| `OPENAI_MODEL` | e.g. `gpt-4o-mini` |
| `OLLAMA_BASE_URL` | e.g. `http://127.0.0.1:11434/v1` |
| `OLLAMA_MODEL` | e.g. `llama3.2` |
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

- **Jira sync** only runs when you set **Jira JQL** or **Jira project key** in the sidebar (or secrets); otherwise it is skipped. The chat agent can still call Jira tools at runtime if they are enabled in your Tool Pack.
- If a connector is not linked for the registered user, Merge tool calls may fail; the UI surfaces the error text.
- Ollama tool calling varies by model; prefer recent models with documented tool support. If the model ignores tools, answers may be less grounded in live data.

## License

[MIT](LICENSE).
