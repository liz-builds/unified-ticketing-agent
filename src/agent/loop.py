from __future__ import annotations

import json
from typing import Any

from merge_mcp.client import MergeMCPClient, tool_specs_to_openai_functions, serialize_tool_result
from openai import AsyncOpenAI

STANDUP_SYSTEM = """You are an engineering standup copilot. You help teammates summarize work in progress, risks, and blockers across tools (Linear, GitHub, Trello, Jira, and others exposed in the tool list).

Rules:
- Prefer facts from tool results and the provided work-item index. If information is missing, say so briefly.
- When citing items, include titles and URLs when available.
- Keep answers concise and scannable (short paragraphs or bullet lists).
- Do not use emojis.
"""


def _assistant_dict(msg: Any) -> dict[str, Any]:
    out: dict[str, Any] = {"role": "assistant", "content": msg.content}
    tcs = getattr(msg, "tool_calls", None)
    if not tcs:
        return out
    out["tool_calls"] = []
    for tc in tcs:
        fn = tc.function
        out["tool_calls"].append(
            {
                "id": tc.id,
                "type": "function",
                "function": {"name": fn.name, "arguments": fn.arguments or "{}"},
            }
        )
    return out


async def _run_async_turn(
    session: Any,
    *,
    client: MergeMCPClient,
    messages: list[dict[str, Any]],
    provider: str,
    openai_api_key: str,
    openai_model: str,
    ollama_base_url: str,
    ollama_model: str,
    work_items_summary: str,
    max_turns: int,
) -> str:
    specs = await client.list_tool_specs(session)
    tools = tool_specs_to_openai_functions(specs)
    if len(tools) > 128:
        tools = tools[:128]

    if provider == "openai":
        aoai = AsyncOpenAI(api_key=openai_api_key or None)
        model = openai_model
    else:
        base = ollama_base_url.rstrip("/")
        aoai = AsyncOpenAI(api_key="ollama", base_url=base)
        model = ollama_model

    system = (
        STANDUP_SYSTEM
        + "\n\nWork item index (trimmed; may be incomplete):\n"
        + (work_items_summary or "(none)").strip()[:12_000]
    )
    msgs: list[dict[str, Any]] = [{"role": "system", "content": system}, *messages]

    for _ in range(max_turns):
        completion = await aoai.chat.completions.create(
            model=model,
            messages=msgs,
            tools=tools,
            tool_choice="auto",
        )
        choice = completion.choices[0]
        msg = choice.message
        if choice.finish_reason == "tool_calls" and msg.tool_calls:
            msgs.append(_assistant_dict(msg))
            for tc in msg.tool_calls:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                raw = await session.call_tool(tc.function.name, args)
                content = serialize_tool_result(raw)[:120_000]
                msgs.append({"role": "tool", "tool_call_id": tc.id, "content": content})
            continue
        return (msg.content or "").strip()

    return "Stopped after maximum tool-calling turns. Try narrowing your question."


def run_standup_agent_turn(
    client: MergeMCPClient,
    messages: list[dict[str, Any]],
    *,
    provider: str,
    openai_api_key: str,
    openai_model: str,
    ollama_base_url: str,
    ollama_model: str,
    work_items_summary: str,
    max_turns: int = 8,
) -> str:
    async def op(session: Any) -> str:
        return await _run_async_turn(
            session,
            client=client,
            messages=messages,
            provider=provider,
            openai_api_key=openai_api_key,
            openai_model=openai_model,
            ollama_base_url=ollama_base_url,
            ollama_model=ollama_model,
            work_items_summary=work_items_summary,
            max_turns=max_turns,
        )

    return client.run(op)
