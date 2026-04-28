from __future__ import annotations

import logging
from typing import Any

from merge_mcp.client import MergeMCPClient, ToolSpec
from merge_mcp.tool_args import build_mcp_tool_arguments, effective_input_schema
from merge_mcp.util import tool_suffix

logger = logging.getLogger(__name__)

_SLACK_TOOL_SUFFIXES: tuple[str, ...] = (
    "chat_post_message",
    "post_message",
    "send_message",
    "create_message",
)


def _trim(text: str, limit: int) -> str:
    body = (text or "").strip()
    if len(body) <= limit:
        return body
    return body[: limit - 16].rstrip() + "\n\n...[truncated]"


def _find_slack_message_tool(specs: list[ToolSpec]) -> ToolSpec | None:
    ranked: list[tuple[int, ToolSpec]] = []
    for spec in specs:
        name_lower = spec.name.lower()
        if "slack" not in name_lower:
            continue
        suffix = tool_suffix(spec.name)
        if suffix not in _SLACK_TOOL_SUFFIXES:
            continue
        score = _SLACK_TOOL_SUFFIXES.index(suffix)
        ranked.append((score, spec))
    if not ranked:
        return None
    ranked.sort(key=lambda pair: pair[0])
    return ranked[0][1]


def _build_inner_payload(spec: ToolSpec, *, workspace: str, channel: str, text: str) -> dict[str, Any]:
    inner_schema = effective_input_schema(spec) or {}
    props = inner_schema.get("properties") or {}
    payload: dict[str, Any] = {}

    if channel:
        for key in ("channel", "channel_id", "conversation_id", "channel_name"):
            if key in props:
                payload[key] = channel
                break

    if workspace:
        for key in ("workspace", "workspace_id", "workspace_name", "team", "team_id"):
            if key in props:
                payload[key] = workspace
                break

    if "text" in props:
        payload["text"] = text
    elif "message" in props:
        prop = props.get("message")
        if isinstance(prop, dict) and prop.get("type") == "object":
            payload["message"] = {"text": text}
        else:
            payload["message"] = text
    elif "content" in props:
        payload["content"] = text
    elif "body" in props:
        payload["body"] = text

    return payload


def send_chat_turn_to_slack_via_merge(
    client: MergeMCPClient,
    *,
    user_message: str,
    assistant_message: str,
    app_name: str = "Unified standup assistant",
    workspace: str = "",
    channel: str = "",
    include_assistant_reply: bool = True,
) -> bool:
    if include_assistant_reply:
        text = (
            f"*{_trim(app_name, 120)}*\n"
            f"*Question:*\n{_trim(user_message, 4_000)}\n\n"
            f"*Answer:*\n{_trim(assistant_message, 30_000)}"
        )
    else:
        body = _trim(user_message, 30_000)
        text = body if body else _trim(app_name, 120)

    async def op(session: Any) -> bool:
        specs = await client.list_tool_specs(session)
        tool = _find_slack_message_tool(specs)
        if not tool:
            logger.info("Slack send skipped: no Slack message tool in Merge tool pack")
            return False
        inner = _build_inner_payload(
            tool,
            workspace=workspace.strip(),
            channel=channel.strip(),
            text=text,
        )
        arguments = build_mcp_tool_arguments(tool, inner)
        try:
            await session.call_tool(tool.name, arguments)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Slack send via Merge failed with %s: %s", tool.name, exc)
            return False

    return client.run(op)
