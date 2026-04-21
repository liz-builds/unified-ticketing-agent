from __future__ import annotations

import json
from typing import Any

from llm.chat import chat_completion
from merge_mcp.client import MergeMCPClient, tool_specs_to_openai_functions, serialize_tool_result
from merge_mcp.tool_args import build_mcp_tool_arguments

CHAT_SYSTEM = """You are a helpful assistant with access to tools for connected systems (GitHub, Jira, Trello, Linear, and others listed in the tool definitions).

Rules:
- Ground answers in tool results when the user asks about data in those systems; call tools as needed.
- If information is missing after tools, say so briefly.
- When citing items, include titles and URLs when available.
- Keep answers concise and scannable (short paragraphs or bullet lists).
- Do not use emojis.
- Do not tell the user to connect or relink accounts unless a tool result explicitly reports an authentication or permission error. Empty tool results usually mean no matching data for the query, not missing linkage.
"""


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


async def _run_async_turn(
    session: Any,
    *,
    client: MergeMCPClient,
    messages: list[dict[str, Any]],
    llm_model: str,
    llm_api_base: str | None,
    max_turns: int,
) -> str:
    specs = await client.list_tool_specs(session)
    spec_by_name = {s.name: s for s in specs}
    tools = tool_specs_to_openai_functions(specs)
    if len(tools) > 128:
        tools = tools[:128]

    api_base = (llm_api_base or "").strip() or None

    msgs: list[dict[str, Any]] = [{"role": "system", "content": CHAT_SYSTEM}, *messages]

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
) -> str:
    async def op(session: Any) -> str:
        return await _run_async_turn(
            session,
            client=client,
            messages=messages,
            llm_model=llm_model,
            llm_api_base=llm_api_base,
            max_turns=max_turns,
        )

    return client.run(op)
