from __future__ import annotations


def tool_suffix(name: str) -> str:
    if "__" in name:
        return name.split("__", 1)[1]
    return name


def connector_hint_from_name(name: str) -> str:
    if "__" in name:
        return name.split("__", 1)[0].lower()
    return ""
