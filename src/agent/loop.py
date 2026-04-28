from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from llm.chat import chat_completion
from merge_mcp.client import MergeMCPClient, ToolSpec, tool_specs_to_openai_functions, serialize_tool_result
from merge_mcp.tool_args import build_mcp_tool_arguments, effective_input_schema

CHAT_SYSTEM_BASE = """You are a helpful assistant with access to tools for connected systems (GitHub, Jira, Trello, Linear, and others listed in the tool definitions).

Rules:
- Ground answers in tool results when the user asks about data in those systems; call tools as needed.
- If information is missing after tools, say so briefly.
- When citing items, include titles and URLs when available.
- Keep answers concise and scannable (short paragraphs or bullet lists).
- Do not use emojis.
- Do not tell the user to connect or relink accounts unless a tool result explicitly reports an authentication or permission error. Empty tool results usually mean no matching data for the query, not missing linkage.

Slack:
- When the user asks to post, send, or forward text to Slack, this **application** (not you) delivers their message to a configured Slack channel after your reply. You do not need to invoke Slack tools for that relay.
- If the user says "that message" / "previous response" with a Slack-forward request, the app posts your previous assistant reply instead of the user text.
- Do **not** say you lack the ability to post to Slack, and do not tell the user to copy-paste into Slack instead. Answer any substantive question in their message; if the only ask was to forward to Slack, reply with a short confirmation that the app will post it.

Jira:
- Prefer the pack's issue search tool (often suffixed like `search_issues`). Use bounded JQL for open work, e.g. `assignee = currentUser() AND resolution IS EMPTY ORDER BY updated DESC` or `project = KEY AND statusCategory != Done ORDER BY updated DESC` when the user names a project. Use non-zero pagination limits when the schema requires them.

Trello:
- When a default board id appears in "User connector defaults" below, use that board for any Trello question that does not name a different board (cards, lists, labels, members, etc.); skip listing all boards unless the user asks which boards exist or asks to pick among boards.
- If no default board is configured, call a boards-list tool if available, pick the matching board id, then call board-scoped tools (e.g. `get_board_cards`) with that `board_id` and an appropriate filter (often `open`).
- **Archived lists:** Trello archived lists are **closed** lists. Unless the user explicitly asks for archived or closed lists, exclude them: use tool parameters such as `filter=open`, `lists=open`, or booleans like `include_closed=false` / `include_archived=false` when the schema supports them. Do not surface tasks as belonging to archived lists unless the user asked to include them; when summarizing board layout, omit closed lists.

GitHub:
- When a default repository appears in "User connector defaults" below, use it for issues, pull requests, and other repo-scoped GitHub questions unless the user names another repository.
- GitHub tools almost always need `owner` and `repo` (or a single `owner/repo` string). When defaults list both owner and short repo, pass them explicitly; do not call repo-scoped tools with only the repo name.
"""


@dataclass(frozen=True)
class AgentConnectorDefaults:
    """Optional defaults merged into the system prompt and tool arguments when tools omit board/repo."""

    trello_board_id: str = ""
    github_repo: str = ""
    github_owner: str = ""


def _defaults_context_block(d: AgentConnectorDefaults) -> str:
    lines: list[str] = []
    tb = (d.trello_board_id or "").strip()
    gr = (d.github_repo or "").strip()
    go = (d.github_owner or "").strip()
    if tb:
        lines.append(f"- Trello default board id: `{tb}` (use this as `board_id` / `idBoard` when the user does not specify another board).")
    if gr:
        if go:
            lines.append(
                f"- GitHub default repository: `{go}/{gr}`. Prefer `owner` = `{go}` and `repo` = `{gr}` (or `repository` / `full_name` = `{go}/{gr}`) for all GitHub repo tools unless the user names another repo."
            )
        else:
            lines.append(
                f"- GitHub default repository short name: `{gr}` (no owner configured—discover `owner` via a GitHub list/search tool for this repo, or ask the user to set DEFAULT_GITHUB_OWNER or DEFAULT_GITHUB_REPO=owner/repo in app secrets)."
            )
    if not lines:
        return ""
    return "User connector defaults:\n" + "\n".join(lines)


def build_chat_system_prompt(connector_defaults: AgentConnectorDefaults | None = None) -> str:
    d = connector_defaults or AgentConnectorDefaults()
    block = _defaults_context_block(d)
    if not block:
        return CHAT_SYSTEM_BASE
    return f"{CHAT_SYSTEM_BASE}\n\n{block}"


def _trello_tool_targets_board_lists(tool_name_lower: str) -> bool:
    """True when the tool likely fetches board lists (where filter=open drops archived/closed lists)."""
    if "trello" not in tool_name_lower or "checklist" in tool_name_lower:
        return False
    # Card-only tools use `filter` for card visibility, not list archive state.
    if "card" in tool_name_lower and "list" not in tool_name_lower:
        return False
    if any(w in tool_name_lower for w in ("lists", "lane", "column")):
        return True
    return "list" in tool_name_lower


def _prop_allows_enum_value(prop: Any, value: str) -> bool:
    if not isinstance(prop, dict):
        return True
    ev = prop.get("enum")
    if isinstance(ev, list):
        return value in ev
    for opt in prop.get("anyOf") or []:
        if isinstance(opt, dict) and isinstance(opt.get("enum"), list):
            if value in opt["enum"]:
                return True
    # No enum: unconstrained string parameter
    return True


def _inject_trello_archived_list_prefs(
    tool_name_lower: str,
    out: dict[str, Any],
    props: dict[str, Any],
) -> dict[str, Any]:
    """Prefer API parameters that omit closed (archived) lists when the schema exposes them."""
    if not _trello_tool_targets_board_lists(tool_name_lower):
        return out

    def _norm_filter(cur: Any) -> str:
        return str(cur).strip().lower() if cur is not None else ""

    if "filter" in props:
        cur = out.get("filter")
        cur_l = _norm_filter(cur)
        if cur_l in ("", "all") and _prop_allows_enum_value(props["filter"], "open"):
            out["filter"] = "open"
    for key in ("lists", "list_filter", "lists_filter"):
        if key not in props:
            continue
        cur = out.get(key)
        cur_l = _norm_filter(cur)
        if cur_l in ("", "all") and _prop_allows_enum_value(props[key], "open"):
            out[key] = "open"
            break
    for key in ("include_closed", "include_archived", "include_closed_lists"):
        if key not in props:
            continue
        if out.get(key) is None:
            out[key] = False

    return out


def _inject_connector_defaults(
    tool_name: str,
    inner: dict[str, Any],
    spec: ToolSpec | None,
    defaults: AgentConnectorDefaults,
) -> dict[str, Any]:
    """Fill empty board/repo fields when the tool schema exposes standard keys."""
    out = dict(inner)
    schema = effective_input_schema(spec)
    props = (schema.get("properties") or {}) if isinstance(schema, dict) else {}
    tl = tool_name.lower()

    bid = (defaults.trello_board_id or "").strip()
    if bid and "trello" in tl:
        for key in ("board_id", "idBoard", "boardId"):
            if key not in props:
                continue
            cur = out.get(key)
            if cur is None or (isinstance(cur, str) and not str(cur).strip()):
                out[key] = bid
            break

    repo_raw = (defaults.github_repo or "").strip()
    if repo_raw and "github" in tl:
        owner_default = (defaults.github_owner or "").strip()
        if "/" in repo_raw:
            owner_part, _, repo_part = repo_raw.partition("/")
            owner_part, repo_part = owner_part.strip(), repo_part.strip()
        else:
            owner_part, repo_part = owner_default, repo_raw
        if not repo_part:
            return out

        if "owner" in props:
            cur = out.get("owner")
            if (cur is None or (isinstance(cur, str) and not cur.strip())) and owner_part:
                out["owner"] = owner_part
        for key in ("repo", "repository_name", "repo_name"):
            if key in props:
                cur = out.get(key)
                if cur is None or (isinstance(cur, str) and not cur.strip()):
                    out[key] = repo_part
                break
        if "repository" in props:
            cur = out.get("repository")
            if cur is None or (isinstance(cur, str) and not cur.strip()):
                out["repository"] = f"{owner_part}/{repo_part}" if owner_part else repo_part
        if "full_name" in props:
            cur = out.get("full_name")
            if cur is None or (isinstance(cur, str) and not cur.strip()):
                out["full_name"] = f"{owner_part}/{repo_part}" if owner_part else repo_part

    if "trello" in tl:
        out = _inject_trello_archived_list_prefs(tl, out, props)

    return out


def _msg_content(msg: Any) -> str | None:
    if isinstance(msg, dict):
        c = msg.get("content")
        return str(c) if c is not None else None
    c = getattr(msg, "content", None)
    return str(c) if c is not None else None


def _msg_tool_calls(msg: Any) -> list[Any] | None:
    if isinstance(msg, dict):
        tcs = msg.get("tool_calls")
        return tcs if isinstance(tcs, list) else None
    tcs = getattr(msg, "tool_calls", None)
    return list(tcs) if tcs else None


def _tool_call_fn(tc: Any) -> tuple[str, str, str]:
    """Returns (id, name, arguments_json)."""
    if isinstance(tc, dict):
        fn = tc.get("function") or {}
        if isinstance(fn, dict):
            return (
                str(tc.get("id") or ""),
                str(fn.get("name") or ""),
                str(fn.get("arguments") or "{}"),
            )
        return (str(tc.get("id") or ""), str(getattr(fn, "name", "") or ""), str(getattr(fn, "arguments", None) or "{}"))
    fn = tc.function
    return (str(tc.id or ""), str(fn.name or ""), str(fn.arguments or "{}"))


def _assistant_dict(msg: Any) -> dict[str, Any]:
    out: dict[str, Any] = {"role": "assistant", "content": _msg_content(msg)}
    tcs = _msg_tool_calls(msg)
    if not tcs:
        return out
    out["tool_calls"] = []
    for tc in tcs:
        tc_id, name, args = _tool_call_fn(tc)
        out["tool_calls"].append(
            {
                "id": tc_id,
                "type": "function",
                "function": {"name": name, "arguments": args or "{}"},
            }
        )
    return out


def _choice_message(choice: Any) -> Any:
    if isinstance(choice, dict):
        return choice.get("message")
    return getattr(choice, "message", None)


def _completion_choices(completion: Any) -> list[Any]:
    if isinstance(completion, dict):
        raw = completion.get("choices") or []
        return raw if isinstance(raw, list) else []
    raw = getattr(completion, "choices", None) or []
    return list(raw)


_TOOL_LIMIT = 128
# When the pack exposes more than _TOOL_LIMIT tools, OpenAI-style APIs only accept a subset.
# Prefer ticketing connectors so Jira/Trello are not dropped by naive truncation.
_CONNECTOR_HINTS: tuple[str, ...] = (
    "jira",
    "trello",
    "github",
    "linear",
    "asana",
    "gitlab",
)


def _openai_tool_name(tool: dict[str, Any]) -> str:
    fn = tool.get("function") if isinstance(tool, dict) else None
    if isinstance(fn, dict):
        return str(fn.get("name") or "")
    return ""


def _prioritize_tools_for_llm(tools: list[dict[str, Any]], limit: int = _TOOL_LIMIT) -> list[dict[str, Any]]:
    if len(tools) <= limit:
        return tools

    def rank(name: str) -> tuple[int, str]:
        lower = name.lower()
        for i, hint in enumerate(_CONNECTOR_HINTS):
            if hint in lower:
                return (i, name)
        return (len(_CONNECTOR_HINTS), name)

    ordered = sorted(tools, key=lambda t: rank(_openai_tool_name(t)))
    return ordered[:limit]


async def _run_async_turn(
    session: Any,
    *,
    client: MergeMCPClient,
    messages: list[dict[str, Any]],
    llm_model: str,
    llm_api_base: str | None,
    max_turns: int,
    connector_defaults: AgentConnectorDefaults,
) -> str:
    specs = await client.list_tool_specs(session)
    spec_by_name = {s.name: s for s in specs}
    tools = _prioritize_tools_for_llm(tool_specs_to_openai_functions(specs))

    api_base = (llm_api_base or "").strip() or None
    system_prompt = build_chat_system_prompt(connector_defaults)

    msgs: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}, *messages]

    for _ in range(max_turns):
        completion = await chat_completion(
            model=llm_model,
            messages=msgs,
            tools=tools,
            tool_choice="auto",
            api_base=api_base,
        )
        choices = _completion_choices(completion)
        if not choices:
            return "Model returned no choices."
        choice = choices[0]
        msg = _choice_message(choice)
        tcs = _msg_tool_calls(msg)
        if tcs:
            msgs.append(_assistant_dict(msg))
            for tc in tcs:
                tc_id, name, args_json = _tool_call_fn(tc)
                try:
                    args = json.loads(args_json or "{}")
                except json.JSONDecodeError:
                    args = {}
                if isinstance(args, dict) and "input" in args and isinstance(args["input"], dict):
                    inner = dict(args["input"])
                elif isinstance(args, dict):
                    inner = dict(args)
                else:
                    inner = {}
                tool_spec = spec_by_name.get(name)
                inner = _inject_connector_defaults(name, inner, tool_spec, connector_defaults)
                call_args = (
                    build_mcp_tool_arguments(tool_spec, inner)
                    if tool_spec
                    else (args if isinstance(args, dict) else {})
                )
                raw = await session.call_tool(name, call_args)
                content = serialize_tool_result(raw)[:120_000]
                msgs.append({"role": "tool", "tool_call_id": str(tc_id), "content": content})
            continue
        body = (_msg_content(msg) or "").strip()
        return body

    return "Stopped after maximum tool-calling turns. Try narrowing your question."


def run_standup_agent_turn(
    client: MergeMCPClient,
    messages: list[dict[str, Any]],
    *,
    llm_model: str,
    llm_api_base: str | None = None,
    max_turns: int = 8,
    connector_defaults: AgentConnectorDefaults | None = None,
) -> str:
    defaults = connector_defaults or AgentConnectorDefaults()

    async def op(session: Any) -> str:
        return await _run_async_turn(
            session,
            client=client,
            messages=messages,
            llm_model=llm_model,
            llm_api_base=llm_api_base,
            max_turns=max_turns,
            connector_defaults=defaults,
        )

    return client.run(op)
