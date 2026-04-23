from __future__ import annotations

from typing import Any

import litellm

# LiteLLM defaults to httpx over an aiohttp transport. This app runs completions
# inside short-lived `asyncio.run(...)` scopes (see MergeMCPClient); those aiohttp
# sessions are not always finalized before the loop closes, which surfaces as
# "Unclosed client session" / "Unclosed connector" from asyncio. Prefer plain httpx.
litellm.disable_aiohttp_transport = True


async def chat_completion(
    *,
    model: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    tool_choice: str = "auto",
    api_base: str | None = None,
) -> Any:
    """OpenAI-shaped chat completion via LiteLLM (any supported provider / model id)."""
    kwargs: dict[str, Any] = {
        "model": model.strip(),
        "messages": messages,
        "tools": tools,
        "tool_choice": tool_choice,
    }
    if api_base:
        kwargs["api_base"] = api_base.rstrip("/")
    return await litellm.acompletion(**kwargs)
