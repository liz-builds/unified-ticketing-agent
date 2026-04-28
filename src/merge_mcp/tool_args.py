from __future__ import annotations

from typing import Any

from merge_mcp.client import ToolSpec


def mcp_tool_uses_input_wrapper(schema: dict[str, Any]) -> bool:
    req = schema.get("required") or []
    props = schema.get("properties") or {}
    return "input" in req and isinstance(props.get("input"), dict)


def effective_input_schema(spec: ToolSpec | None) -> dict[str, Any] | None:
    if not spec:
        return None
    schema = spec.input_schema or {}
    props = schema.get("properties") or {}
    inner = props.get("input")
    if mcp_tool_uses_input_wrapper(schema) and isinstance(inner, dict):
        return inner
    return None


def _default_value_for_property(prop: Any, *, field_name: str = "") -> Any:
    if not isinstance(prop, dict):
        return None
    if "default" in prop:
        return prop["default"]
    if "anyOf" in prop:
        opts = [o for o in prop["anyOf"] if isinstance(o, dict)]
        if any(o.get("type") == "null" for o in opts):
            return None
        objects = [o for o in opts if o.get("type") == "object"]
        if len(objects) == 1:
            return _defaults_for_object_schema(objects[0])
        enums = [o for o in opts if "enum" in o]
        if enums:
            return enums[0]["enum"][0]
    t = prop.get("type")
    if t in ("integer", "number"):
        key = field_name.lower()
        # Avoid sending max_results/limit as 0 (many APIs return no rows).
        if any(s in key for s in ("max", "limit", "first", "per_page", "perpage", "size", "count")):
            return 50
        if any(s in key for s in ("start", "offset", "skip", "page")) and "per" not in key:
            return 0
        return 50
    if t == "string":
        return ""
    if t == "boolean":
        return False
    if t == "array":
        return None
    if t == "object" and "properties" in prop:
        return _defaults_for_object_schema(prop)
    return None


def _defaults_for_object_schema(obj_schema: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    sub_props = obj_schema.get("properties") or {}
    for key in obj_schema.get("required") or []:
        out[key] = _default_value_for_property(sub_props.get(key, {}), field_name=key)
    return out


def defaults_for_inner_schema(inner_schema: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    props = inner_schema.get("properties") or {}
    for key in inner_schema.get("required") or []:
        out[key] = _default_value_for_property(props.get(key, {}), field_name=key)
    return out


def _deep_merge_dict(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in patch.items():
        if k in out and isinstance(out[k], dict) and isinstance(v, dict):
            out[k] = _deep_merge_dict(out[k], v)
        else:
            out[k] = v
    return out


def build_mcp_tool_arguments(spec: ToolSpec | None, inner: dict[str, Any]) -> dict[str, Any]:
    """Merge Agent Handler tools use a top-level ``input`` object; build the JSON-RPC arguments dict."""
    if not spec:
        return dict(inner)
    schema = spec.input_schema or {}
    if not mcp_tool_uses_input_wrapper(schema):
        return dict(inner)
    inner_block = schema.get("properties", {}).get("input")
    if not isinstance(inner_block, dict):
        return dict(inner)
    merged = defaults_for_inner_schema(inner_block)
    merged = _deep_merge_dict(merged, inner)
    return {"input": merged}
