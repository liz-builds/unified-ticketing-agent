# Unified standup bot (Streamlit + Merge Agent Handler)

Most agent prototypes break at the same point: connecting an LLM to real tools safely and reliably. The hardest parts are usually connector sprawl, per-user auth, and keeping tool access scoped correctly.

This project is a minimal Streamlit app that answers standup-style questions through **[LiteLLM](https://docs.litellm.ai/docs/)** while the assistant calls **Merge Agent Handler** (MCP) tools for live data from **Trello**, **GitHub**, **Linear**, **Jira**, **Slack**, and other connectors in your tool pack.

Merge Agent Handler provides one MCP surface for tool discovery and execution, so you can avoid hand-writing and maintaining separate API wrappers for each SaaS product.

This repository is **open source** under the [MIT License](LICENSE). You are welcome to copy, modify, and learn from the code. See [CONTRIBUTING.md](CONTRIBUTING.md) for how to propose changes.

## Using this repo to learn

Suggested reading order:

1. [`app.py`](app.py) — Streamlit UI, secrets, wiring into the agent and optional Slack relay.
2. [`src/merge_mcp/client.py`](src/merge_mcp/client.py) — MCP session, listing tools, calling tools.
3. [`src/agent/loop.py`](src/agent/loop.py) — system prompt, tool schemas, tool-calling loop.
4. [`src/llm/chat.py`](src/llm/chat.py) — LiteLLM completion wrapper.

Good first experiments: change the LLM model and API keys, point at your own tool pack and registered user, set optional `DEFAULT_*` connector hints for your boards/repos, and adjust the suggestion chips in `app.py`.

## Core approach

This app:

- connects once with a tool pack + registered user
- discovers available tools dynamically at runtime
- passes those tools to the model for native tool-calling
- executes selected tool calls and feeds results back into the chat turn

Core flow in [`src/agent/loop.py`](src/agent/loop.py):

```python
specs = await client.list_tool_specs(session)
tools = tool_specs_to_openai_functions(specs)

completion = await chat_completion(
    model=llm_model,
    messages=msgs,
    tools=tools,
    tool_choice="auto",
    api_base=api_base,
)

raw = await session.call_tool(name, call_args)
content = serialize_tool_result(raw)
```

## How it works (architecture)

```mermaid
flowchart LR
  subgraph ui [Streamlit app]
    App[app.py]
  end
  subgraph core [Python modules under src/]
    MCP[merge_mcp MergeMCPClient]
    Agent[agent loop]
    Slack[slack_mcp optional relay]
  end
  subgraph remote [External services]
    Merge[Merge Agent Handler MCP]
    LLM[LiteLLM routed APIs]
  end
  App --> MCP
  App --> Agent
  App --> Slack
  Agent --> MCP
  Agent --> LLM
```

1. **`MergeMCPClient`** ([`src/merge_mcp/client.py`](src/merge_mcp/client.py)) connects to Merge’s streamable HTTP MCP endpoint, lists tools, and invokes them.
2. **`run_standup_agent_turn`** ([`src/agent/loop.py`](src/agent/loop.py)) builds the system prompt, exposes Merge tools via OpenAI-shaped tool definitions, and runs a short tool-calling loop through **LiteLLM**.
3. **`send_chat_turn_to_slack_via_merge`** ([`src/slack_mcp.py`](src/slack_mcp.py)) optionally posts to Slack when the user opted in with a trigger phrase (see [`src/slack_opt_in.py`](src/slack_opt_in.py)) and a supported Slack message tool exists in the pack. By default the app forwards the user’s message text (triggers stripped); for phrases like “post that message to Slack,” it forwards the previous assistant reply.

Entry point: [`app.py`](app.py). Merge, LLM, and optional Slack settings are read from **Streamlit secrets** (and can also be provided via environment variables).

## Repository layout

| Path | Role |
| --- | --- |
| [`app.py`](app.py) | Streamlit UI, session state, Merge client + LLM settings from secrets |
| [`src/merge_mcp/`](src/merge_mcp/) | MCP session client and tool serialization |
| [`src/agent/loop.py`](src/agent/loop.py) | Standup chat agent with tool calling (LiteLLM) |
| [`src/llm/chat.py`](src/llm/chat.py) | Thin `litellm.acompletion` wrapper |
| [`src/slack_mcp.py`](src/slack_mcp.py) | Optional Slack forwarding via Merge tools |
| [`src/slack_opt_in.py`](src/slack_opt_in.py) | Trigger phrases for when to forward Q/A to Slack |
| [`src/ui/theme.py`](src/ui/theme.py) | Streamlit theme helpers |
| [`requirements.txt`](requirements.txt) | Runtime dependencies |
| [`.streamlit/secrets.toml.example`](.streamlit/secrets.toml.example) | Template for local secrets |

Requirements: **Python 3.11+** recommended.

## Prerequisites

1. Merge Agent Handler account and **Production** or **Test** access key from [ah.merge.dev](https://ah.merge.dev/settings/api-keys).
2. A **Tool Pack** with the connectors/tools you want the assistant to use.
3. A **Registered User** linked to that tool pack, with connectors authenticated via Merge **Link**.
4. LLM access for your chosen model: `ANTHROPIC_API_KEY` for Claude (`anthropic/...` model ids), `OPENAI_API_KEY` for OpenAI, or a local OpenAI-compatible endpoint for Ollama.

## Best practices and suggestions

This repo intentionally keeps the implementation small. If you adapt it for production, these are recommended improvements based on Merge Agent Handler docs:

- Create **one Registered User per end user** (instead of relying on one static `MERGE_REGISTERED_USER_ID`) to preserve credential isolation.
- Handle **`authenticate_*` tool calls** by extracting the returned `linkToken` and launching Merge Link during chat when a connector is not authenticated.
- Keep Tool Packs **least privilege** by enabling only connectors and tools required for the specific agent workflow.
- Configure and test **Security Rules** (`warn`, `redact`, `block`) and make sure the app clearly explains blocked/redacted outcomes to users.
- Use consistent **custom `X-*` request headers** (for example chat session/workflow IDs) to improve auditability and debugging in Merge logs.
- Run **tool-call evaluations** against representative prompts before production to catch wrong tool selection, bad arguments, and unsafe edge cases.

## Configuration

Copy [`.streamlit/secrets.toml.example`](.streamlit/secrets.toml.example) to `.streamlit/secrets.toml` and fill in:

| Key | Description |
| --- | --- |
| `MERGE_AGENT_HANDLER_API_KEY` | Merge Agent Handler API key (Bearer token) |
| `MERGE_TOOL_PACK_ID` | Tool pack UUID |
| `MERGE_REGISTERED_USER_ID` | Registered user UUID |
| `MERGE_API_HOST` | Optional. Default `https://ah-api.merge.dev` |
| `LLM_MODEL` | LiteLLM model id for your provider (see [LiteLLM docs](https://docs.litellm.ai/docs/)); if empty, the app uses `OPENAI_MODEL` from the environment or an internal default |
| `LLM_API_BASE` | Optional custom OpenAI-compatible base URL |
| `ANTHROPIC_API_KEY` | Required for Claude when `LLM_MODEL` uses the `anthropic/` prefix (copied into the process environment at startup) |
| `OPENAI_API_KEY` | Required for OpenAI (or OpenAI-compatible) models when using OpenAI model ids |
| `SLACK_FORWARD_TRIGGERS` | Optional. Comma/newline-separated string or TOML string array of opt-in phrases; if unset or empty, built-in phrases apply—see [`src/slack_opt_in.py`](src/slack_opt_in.py) |
| `SLACK_WORKSPACE` | Optional Slack workspace/team context |
| `SLACK_CHANNEL` | Optional Slack channel id/name for forwarded Slack messages |
| `SLACK_APP_NAME` | Optional message label (default `Unified standup assistant`) |
| `DEFAULT_TRELLO_BOARD_ID` | Optional. Trello short id or full board URL (`…/b/BOARD_ID/…`); default board when the user does not name another |
| `DEFAULT_GITHUB_REPO` | Optional. Short repo name or `owner/repo`. If unset, no default repository is injected into the prompt or tool arguments |
| `DEFAULT_GITHUB_OWNER` | Optional. GitHub user/org when using a short repo name. If unset, the app may infer owner from `git remote get-url origin` when the short repo name matches the clone (hosts without `.git` cannot use this) |

If GitHub tools report the repository was not found, set `DEFAULT_GITHUB_REPO` to the full `owner/repo` string, or set `DEFAULT_GITHUB_OWNER`. Streamlit Cloud and other deploys without a `.git` folder cannot infer the owner from git.

Never commit real secrets. Use `.gitignore`d files only.

## Run

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

## MCP URL

```
{MERGE_API_HOST}/api/v1/tool-packs/{MERGE_TOOL_PACK_ID}/registered-users/{MERGE_REGISTERED_USER_ID}/mcp
```

Tool names are discovered dynamically (Merge often prefixes tools, for example `github__get_issues`, `jira__search_issues`).

## Notes

- Chat errors are shown as a generic message in UI; detailed errors are written to logs (`logger.exception`).
- Ollama tool-calling quality varies by model; prefer recent models with documented tool support.

## License

[MIT](LICENSE).
