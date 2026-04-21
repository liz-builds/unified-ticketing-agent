from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, TypeVar

T = TypeVar("T")

_mcp_merge_progress_filter_installed = False


def _ensure_merge_mcp_log_filter() -> None:
    """Suppress noisy SDK warnings for Merge's `$/progress` JSON-RPC notifications.

    Merge Agent Handler emits `method='$/progress'` (VS Code / LSP-style) with an
    info payload on connect. The `mcp` package only models MCP `notifications/*`
    types, so `ServerNotification` validation fails and `mcp.shared.session` logs a
    huge Pydantic error — even though the receive loop continues. Safe to drop.
    """
    global _mcp_merge_progress_filter_installed
    if _mcp_merge_progress_filter_installed:
        return
    _mcp_merge_progress_filter_installed = True

    class _MergeProgressNoiseFilter(logging.Filter):
        def filter(self, record: logging.LogRecord) -> bool:
            if record.levelno != logging.WARNING:
                return True
            try:
                msg = record.getMessage()
            except Exception:
                return True
            if "Failed to validate notification:" in msg and "$/progress" in msg:
                return False
            return True

    logging.getLogger().addFilter(_MergeProgressNoiseFilter())


def run_async(coro: Awaitable[T]) -> T:
    return asyncio.run(coro)


def serialize_tool_result(result: Any) -> str:
    parts: list[str] = []
    content = getattr(result, "content", None)
    if not content:
        try:
            return json.dumps(result, default=str)[:200_000]
        except TypeError:
            return str(result)[:200_000]
    for item in content:
        text = getattr(item, "text", None)
        if text is not None:
            parts.append(text)
            continue
        if isinstance(item, dict):
            if item.get("type") == "text" and "text" in item:
                parts.append(str(item["text"]))
            else:
                parts.append(json.dumps(item, default=str))
        else:
            parts.append(str(item))
    return "\n".join(parts) if parts else str(result)


def mcp_url(api_host: str, tool_pack_id: str, registered_user_id: str) -> str:
    host = api_host.rstrip("/")
    return f"{host}/api/v1/tool-packs/{tool_pack_id}/registered-users/{registered_user_id}/mcp"


@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]


class MergeMCPClient:
    """HTTP MCP client for Merge Agent Handler (streamable HTTP + ClientSession)."""

    def __init__(
        self,
        *,
        api_host: str,
        tool_pack_id: str,
        registered_user_id: str,
        api_key: str,
        chat_id: str,
    ) -> None:
        self.api_host = api_host.rstrip("/")
        self.tool_pack_id = tool_pack_id
        self.registered_user_id = registered_user_id
        self.api_key = api_key
        self.chat_id = chat_id

    @property
    def url(self) -> str:
        return mcp_url(self.api_host, self.tool_pack_id, self.registered_user_id)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Mcp-Session-Id": f"session-{self.chat_id}",
            "X-Chat-Id": f"chat-{self.chat_id}",
        }

    async def _with_session(self, fn: Callable[[Any], Awaitable[T]]) -> T:
        _ensure_merge_mcp_log_filter()
        from mcp import ClientSession
        from mcp.client.streamable_http import streamablehttp_client

        headers = self._headers()
        async with streamablehttp_client(self.url, headers=headers) as streams:
            if not isinstance(streams, tuple) or len(streams) < 2:
                raise TypeError(f"Unexpected streamablehttp_client yield: {type(streams)}")
            read_stream, write_stream = streams[0], streams[1]
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                return await fn(session)

    def run(self, fn: Callable[[Any], Awaitable[T]]) -> T:
        return run_async(self._with_session(fn))

    async def list_tool_specs(self, session: Any) -> list[ToolSpec]:
        res = await session.list_tools()
        tools = getattr(res, "tools", None) or []
        out: list[ToolSpec] = []
        for t in tools:
            name = getattr(t, "name", "") or ""
            desc = getattr(t, "description", None) or ""
            schema = getattr(t, "inputSchema", None) or getattr(t, "input_schema", None)
            if hasattr(schema, "model_dump"):
                schema_dict = schema.model_dump(by_alias=True, exclude_none=True)
            elif isinstance(schema, dict):
                schema_dict = schema
            else:
                schema_dict = {"type": "object", "properties": {}}
            out.append(ToolSpec(name=name, description=desc, input_schema=schema_dict))
        return out

    def list_tools_sync(self) -> list[ToolSpec]:
        async def op(session: Any) -> list[ToolSpec]:
            return await self.list_tool_specs(session)

        return self.run(op)

    async def execute_tool(self, session: Any, name: str, arguments: dict[str, Any]) -> str:
        result = await session.call_tool(name, arguments)
        return serialize_tool_result(result)

    def call_tool_sync(self, name: str, arguments: dict[str, Any]) -> str:
        async def op(session: Any) -> str:
            return await self.execute_tool(session, name, arguments)

        return self.run(op)


def tool_specs_to_openai_functions(specs: list[ToolSpec]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for s in specs:
        out.append(
            {
                "type": "function",
                "function": {
                    "name": s.name,
                    "description": (s.description or "")[:8000],
                    "parameters": s.input_schema
                    if isinstance(s.input_schema, dict) and s.input_schema
                    else {"type": "object", "properties": {}},
                },
            }
        )
    return out
