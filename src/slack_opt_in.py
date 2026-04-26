from __future__ import annotations

import re
from typing import Sequence

# strip_slack_forward_markers sorts by length; list natural phrasings users try.
_DEFAULT_TRIGGERS: tuple[str, ...] = (
    "send this message to slack",
    "post this message to slack",
    "send the message to slack",
    "post the message to slack",
    "forward the message to slack",
    "forward this message to slack",
    "send that message to slack",
    "post that message to slack",
    "post this to slack",
    "send this to slack",
    "post that to slack",
    "send that to slack",
    "share this to slack",
    "forward this to slack",
    "send it to slack",
    "post it to slack",
    "send message to slack",
    "post message to slack",
    "post to slack",
    "send to slack",
)

_PREVIOUS_REPLY_MARKERS: tuple[str, ...] = (
    "that message",
    "that reply",
    "that response",
    "that answer",
    "previous message",
    "previous reply",
    "previous response",
    "previous answer",
    "last message",
    "last reply",
    "last response",
    "last answer",
    "it to slack",
)


def parse_trigger_list(secret: str) -> list[str] | None:
    """Parse comma- or newline-separated triggers from config.

    Returns ``None`` when *secret* is empty or whitespace-only, meaning callers
    should use :data:`_DEFAULT_TRIGGERS`. Returns a non-empty list when the user
    supplied at least one phrase. If the string is non-empty but parsing yields no
    phrases, returns ``None`` (fall back to defaults).
    """
    raw = (secret or "").strip()
    if not raw:
        return None
    parts: list[str] = []
    for chunk in re.split(r"[\n,]+", raw):
        t = chunk.strip().lower()
        if t:
            parts.append(t)
    return parts if parts else None


def effective_triggers(config: object) -> list[str]:
    """Triggers for matching: TOML string/list, env string, or ``None`` for defaults.

    Streamlit secrets may expose ``SLACK_FORWARD_TRIGGERS`` as a list; passing that
    through ``str()`` would break parsing, so callers should pass the raw value.
    """
    if config is None:
        return list(_DEFAULT_TRIGGERS)
    if isinstance(config, (list, tuple)):
        parts = [str(x).strip().lower() for x in config if str(x).strip()]
        return parts if parts else list(_DEFAULT_TRIGGERS)
    raw = str(config).strip()
    if not raw:
        return list(_DEFAULT_TRIGGERS)
    parsed = parse_trigger_list(raw)
    if parsed is None:
        return list(_DEFAULT_TRIGGERS)
    return parsed


def _normalize_ws(text: str) -> str:
    return " ".join((text or "").split())


def slack_forward_requested(text: str, triggers: Sequence[str]) -> bool:
    """True if *text* contains any trigger substring (case-insensitive, whitespace-normalized)."""
    normalized = _normalize_ws(text).lower()
    return any(trigger in normalized for trigger in triggers)


def strip_slack_forward_markers(text: str, triggers: Sequence[str]) -> str:
    """Remove trigger substrings from *text* (case-insensitive) and collapse whitespace."""
    out = text
    for trigger in sorted(triggers, key=len, reverse=True):
        pattern = re.compile(re.escape(trigger), re.IGNORECASE)
        out = pattern.sub(" ", out)
    return _normalize_ws(out)


def slack_forward_targets_previous_reply(text: str, triggers: Sequence[str]) -> bool:
    """True when the user likely means "send the previous assistant response to Slack"."""
    if not slack_forward_requested(text, triggers):
        return False
    normalized = _normalize_ws(text).lower()
    return any(marker in normalized for marker in _PREVIOUS_REPLY_MARKERS)
