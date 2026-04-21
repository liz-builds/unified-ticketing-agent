from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

from merge_mcp.client import MergeMCPClient, ToolSpec, serialize_tool_result
from merge_mcp.util import tool_suffix
from models.work_item import WorkItem, WorkItemSource


@dataclass
class SyncConfig:
    max_per_source: int = 200
    github_owner: str = ""
    github_repo: str = ""
    linear_team_id: str = ""
    trello_board_ids: str = ""
    jira_jql: str = ""
    jira_project_key: str = ""


def _pick_tool(
    specs: list[ToolSpec],
    connector_hints: tuple[str, ...],
    suffixes: tuple[str, ...],
    *,
    require_connector_hint: bool = False,
) -> str | None:
    for s in specs:
        suf = tool_suffix(s.name)
        if suf not in suffixes:
            continue
        lower = s.name.lower()
        if any(h in lower for h in connector_hints):
            return s.name
    if require_connector_hint:
        return None
    for s in specs:
        if tool_suffix(s.name) in suffixes:
            return s.name
    return None


def _schema_props(spec: ToolSpec | None) -> dict[str, Any]:
    if not spec:
        return {}
    return (spec.input_schema or {}).get("properties") or {}


async def _call_json(session: Any, tool_name: str, arguments: dict[str, Any]) -> Any:
    raw = await session.call_tool(tool_name, arguments)
    text = serialize_tool_result(raw)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"_raw_text": text}


def _extract_linear_issues(payload: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()

    def score(d: dict[str, Any]) -> int:
        keys = set(d)
        s = 0
        if "identifier" in keys:
            s += 3
        if "title" in keys:
            s += 2
        if "state" in keys or "workflowState" in keys:
            s += 1
        if "url" in keys:
            s += 1
        return s

    def add(d: dict[str, Any]) -> None:
        if score(d) < 4:
            return
        key = str(d.get("identifier") or d.get("id") or "")
        if not key:
            key = str(hash(json.dumps(d, sort_keys=True, default=str)))
        if key in seen:
            return
        seen.add(key)
        out.append(d)

    def walk(x: Any) -> None:
        if isinstance(x, dict):
            add(x)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for it in x:
                walk(it)

    walk(payload)
    return out


def _extract_github_issues(payload: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(d: dict[str, Any]) -> None:
        if not isinstance(d, dict):
            return
        if "html_url" not in d:
            return
        if "pull_request" in d and isinstance(d["pull_request"], dict):
            return
        key = str(d.get("id") or d.get("node_id") or d.get("number"))
        if not key:
            return
        if key in seen:
            return
        seen.add(key)
        out.append(d)

    def walk(x: Any) -> None:
        if isinstance(x, dict):
            add(x)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for it in x:
                walk(it)

    walk(payload)
    return out


def _extract_trello_cards(payload: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(d: dict[str, Any]) -> None:
        if "name" not in d:
            return
        if "idList" not in d and "board" not in str(d.keys()):
            if "shortUrl" not in d and "url" not in d and "id" not in d:
                return
        key = str(d.get("id") or d.get("shortLink") or "")
        if not key:
            key = str(d.get("name", ""))[:120]
        if key in seen:
            return
        seen.add(key)
        out.append(d)

    def walk(x: Any) -> None:
        if isinstance(x, dict):
            add(x)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for it in x:
                walk(it)

    walk(payload)
    return out


def _linear_state(node: dict[str, Any]) -> str | None:
    st = node.get("state")
    if isinstance(st, dict):
        return str(st.get("name") or st.get("type") or "")
    if isinstance(st, str):
        return st
    return None


def _linear_url(node: dict[str, Any]) -> str | None:
    u = node.get("url")
    return str(u) if isinstance(u, str) else None


def _linear_assignee(node: dict[str, Any]) -> str | None:
    a = node.get("assignee")
    if isinstance(a, dict):
        return str(a.get("name") or a.get("email") or a.get("id") or "")
    return None


def _github_assignee(issue: dict[str, Any]) -> str | None:
    assignees = issue.get("assignees")
    if isinstance(assignees, list) and assignees:
        first = assignees[0]
        if isinstance(first, dict):
            return str(first.get("login") or "")
    a = issue.get("assignee")
    if isinstance(a, dict):
        return str(a.get("login") or "")
    return None


def _normalize_linear(node: dict[str, Any]) -> WorkItem:
    return WorkItem(
        source=WorkItemSource.LINEAR,
        external_id=str(node.get("identifier") or node.get("id") or ""),
        title=str(node.get("title") or "(no title)"),
        state=_linear_state(node),
        url=_linear_url(node),
        assignee=_linear_assignee(node),
        updated_at=str(node.get("updatedAt") or node.get("updated_at") or "") or None,
        raw={"id": node.get("id"), "identifier": node.get("identifier")},
    )


def _normalize_github(issue: dict[str, Any]) -> WorkItem:
    num = issue.get("number")
    ext = f"#{num}" if num is not None else str(issue.get("id") or "")
    return WorkItem(
        source=WorkItemSource.GITHUB,
        external_id=ext,
        title=str(issue.get("title") or "(no title)"),
        state=str(issue.get("state") or "") or None,
        url=str(issue.get("html_url") or "") or None,
        assignee=_github_assignee(issue),
        updated_at=str(issue.get("updated_at") or "") or None,
        raw={"id": issue.get("id"), "number": issue.get("number")},
    )


def _extract_jira_issues(payload: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(d: dict[str, Any]) -> None:
        if "key" not in d or "fields" not in d:
            return
        key = str(d.get("key") or "")
        if not key or key in seen:
            return
        seen.add(key)
        out.append(d)

    def walk(x: Any) -> None:
        if isinstance(x, dict):
            issues = x.get("issues")
            if isinstance(issues, list):
                for it in issues:
                    if isinstance(it, dict):
                        add(it)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for it in x:
                walk(it)

    walk(payload)
    return out


def _jira_browse_url(issue: dict[str, Any]) -> str | None:
    self_link = issue.get("self")
    key = issue.get("key")
    if isinstance(self_link, str) and isinstance(key, str) and "atlassian.net" in self_link:
        base = self_link.split("/rest/", 1)[0]
        return f"{base}/browse/{key}"
    if isinstance(self_link, str):
        return self_link
    return None


def _normalize_jira(issue: dict[str, Any]) -> WorkItem:
    key = str(issue.get("key") or "")
    raw_fields = issue.get("fields")
    fields: dict[str, Any] = raw_fields if isinstance(raw_fields, dict) else {}
    summary = str(fields.get("summary") or "(no title)")
    status = fields.get("status")
    state: str | None = None
    if isinstance(status, dict):
        state = str(status.get("name") or "")
    assignee = fields.get("assignee")
    an: str | None = None
    if isinstance(assignee, dict):
        an = str(assignee.get("displayName") or assignee.get("emailAddress") or assignee.get("name") or "")
    updated = fields.get("updated")
    return WorkItem(
        source=WorkItemSource.JIRA,
        external_id=key,
        title=summary,
        state=state,
        url=_jira_browse_url(issue),
        assignee=an,
        updated_at=str(updated) if updated else None,
        raw={"id": issue.get("id"), "key": key},
    )


def _normalize_trello(card: dict[str, Any]) -> WorkItem:
    url = card.get("url") or card.get("shortUrl")
    return WorkItem(
        source=WorkItemSource.TRELLO,
        external_id=str(card.get("id") or ""),
        title=str(card.get("name") or "(no title)"),
        state=str(card.get("idList") or "") or None,
        url=str(url) if url else None,
        assignee=None,
        updated_at=str(card.get("dateLastActivity") or "") or None,
        raw={"id": card.get("id"), "idShort": card.get("idShort")},
    )


def _spec_by_name(specs: list[ToolSpec], name: str | None) -> ToolSpec | None:
    if not name:
        return None
    for s in specs:
        if s.name == name:
            return s
    return None


async def _sync_linear(
    session: Any,
    specs: list[ToolSpec],
    cap: int,
    linear_team_id: str,
) -> list[WorkItem]:
    name = _pick_tool(specs, ("linear",), ("get_issues",), require_connector_hint=True)
    if not name:
        return []
    spec = _spec_by_name(specs, name)
    props = _schema_props(spec)
    items: list[WorkItem] = []
    cursor: str | None = None
    while len(items) < cap:
        batch = min(50, cap - len(items))
        args: dict[str, Any] = {}
        if "filter" in props:
            filt: dict[str, Any] = {}
            if linear_team_id.strip():
                filt["team"] = {"id": {"eq": linear_team_id.strip()}}
            args["filter"] = filt
        if "forward_pagination" in props:
            fp: dict[str, Any] = {"first": batch}
            if cursor:
                fp["after"] = cursor
            args["forward_pagination"] = fp
            if "backward_pagination" in props:
                args["backward_pagination"] = None
        elif "first" in props:
            args["first"] = batch
            if cursor and "after" in props:
                args["after"] = cursor
        payload = await _call_json(session, name, args)
        nodes = _extract_linear_issues(payload)
        if not nodes:
            break
        for n in nodes:
            items.append(_normalize_linear(n))
            if len(items) >= cap:
                break
        page_info = None
        if isinstance(payload, dict):
            page_info = payload.get("pageInfo") or _find_page_info(payload)
        if isinstance(page_info, dict) and page_info.get("hasNextPage") and page_info.get("endCursor"):
            cursor = str(page_info["endCursor"])
        else:
            break
    return items[:cap]


def _find_page_info(obj: Any) -> dict[str, Any] | None:
    if isinstance(obj, dict):
        if "pageInfo" in obj and isinstance(obj["pageInfo"], dict):
            return obj["pageInfo"]
        for v in obj.values():
            r = _find_page_info(v)
            if r:
                return r
    if isinstance(obj, list):
        for it in obj:
            r = _find_page_info(it)
            if r:
                return r
    return None


async def _sync_github(
    session: Any,
    specs: list[ToolSpec],
    cap: int,
    owner: str,
    repo: str,
) -> list[WorkItem]:
    owner, repo = owner.strip(), repo.strip()
    has_repo = bool(owner and repo)
    get_name = _pick_tool(specs, ("github",), ("get_issues",), require_connector_hint=True)
    search_name = _pick_tool(specs, ("github",), ("search_issues",), require_connector_hint=True)
    if has_repo:
        tool = get_name or search_name
    else:
        if not search_name:
            return []
        tool = search_name
    if not tool:
        return []
    spec = _spec_by_name(specs, tool)
    props = _schema_props(spec)
    items: list[WorkItem] = []
    if tool == get_name and has_repo:
        page = 1
        supports_page = "page" in props
        while len(items) < cap:
            args = {"owner": owner, "repo": repo}
            if "state" in props:
                args["state"] = "all"
            per = min(100, cap - len(items))
            if "per_page" in props or "perPage" in props:
                key = "per_page" if "per_page" in props else "perPage"
                args[key] = per
            if supports_page:
                args["page"] = page
            payload = await _call_json(session, tool, args)
            issues = _extract_github_issues(payload)
            if not issues:
                break
            for issue in issues:
                items.append(_normalize_github(issue))
                if len(items) >= cap:
                    break
            if not supports_page:
                break
            if len(issues) < (args.get("per_page") or args.get("perPage") or per):
                break
            page += 1
            if page > 50:
                break
    else:
        page = 1
        q = f"repo:{owner}/{repo} is:issue" if has_repo else "is:issue assignee:@me"
        while len(items) < cap:
            per_key = "per_page" if "per_page" in props else ("perPage" if "perPage" in props else None)
            per = min(100, cap - len(items))
            args: dict[str, Any] = {"q": q}
            if per_key:
                args[per_key] = per
            if "page" in props:
                args["page"] = page
            payload = await _call_json(session, tool, args)
            nested = payload.get("items") if isinstance(payload, dict) else None
            if not isinstance(nested, list) or not nested:
                issues = _extract_github_issues(payload)
                if not issues:
                    break
                nested = issues
            for issue in nested:
                if isinstance(issue, dict):
                    items.append(_normalize_github(issue))
                if len(items) >= cap:
                    break
            if len(nested) < per:
                break
            page += 1
            if page > 50:
                break
    return items[:cap]


def _parse_board_ids(raw: str) -> list[str]:
    parts = re.split(r"[\s,]+", raw.strip())
    return [p for p in parts if p]


async def _sync_trello(
    session: Any,
    specs: list[ToolSpec],
    cap: int,
    board_ids_filter: str,
) -> list[WorkItem]:
    list_boards = _pick_tool(specs, ("trello",), ("list_boards",), require_connector_hint=True)
    get_cards = _pick_tool(specs, ("trello",), ("get_board_cards",), require_connector_hint=True)
    if not get_cards:
        return []
    board_ids: list[str] = []
    filt = _parse_board_ids(board_ids_filter)
    if filt:
        board_ids = filt
    elif list_boards:
        boards_payload = await _call_json(session, list_boards, {})
        boards_raw: list[dict[str, Any]] = []
        if isinstance(boards_payload, list):
            boards_raw = [b for b in boards_payload if isinstance(b, dict)]
        elif isinstance(boards_payload, dict):
            for v in boards_payload.values():
                if isinstance(v, list):
                    boards_raw.extend([b for b in v if isinstance(b, dict)])
        for b in boards_raw[:25]:
            bid = b.get("id") or b.get("idBoard")
            if bid:
                board_ids.append(str(bid))
    items: list[WorkItem] = []
    cards_spec = _spec_by_name(specs, get_cards)
    props = _schema_props(cards_spec)
    for bid in board_ids:
        if len(items) >= cap:
            break
        args: dict[str, Any] = {}
        if "boardId" in props:
            args["boardId"] = bid
        elif "board_id" in props:
            args["board_id"] = bid
        elif "id" in props:
            args["id"] = bid
        else:
            args["boardId"] = bid
        payload = await _call_json(session, get_cards, args)
        cards = _extract_trello_cards(payload)
        for c in cards:
            items.append(_normalize_trello(c))
            if len(items) >= cap:
                break
    return items[:cap]


def _resolved_jira_jql(cfg: SyncConfig) -> str | None:
    jql = (cfg.jira_jql or "").strip()
    if jql:
        return jql
    pk = (cfg.jira_project_key or "").strip().upper()
    if pk:
        return f"project = {pk} ORDER BY updated DESC"
    return "assignee = currentUser() ORDER BY updated DESC"


async def _sync_jira(session: Any, specs: list[ToolSpec], cap: int, cfg: SyncConfig) -> list[WorkItem]:
    jql = _resolved_jira_jql(cfg)
    if not jql:
        return []
    name = _pick_tool(
        specs,
        ("jira",),
        ("search_issues",),
        require_connector_hint=True,
    )
    if not name or "service_management" in name.lower():
        return []
    spec = _spec_by_name(specs, name)
    props = _schema_props(spec)
    items: list[WorkItem] = []
    start = 0
    page_size = min(50, cap)
    while len(items) < cap:
        args: dict[str, Any] = {}
        if "jql" in props:
            args["jql"] = jql
        elif "project" in props and (cfg.jira_project_key or "").strip():
            args["project"] = (cfg.jira_project_key or "").strip().upper()
        else:
            args["jql"] = jql
        mr_key = "max_results" if "max_results" in props else ("maxResults" if "maxResults" in props else None)
        if mr_key:
            args[mr_key] = min(page_size, cap - len(items))
        sa_key = "start_at" if "start_at" in props else ("startAt" if "startAt" in props else None)
        if sa_key:
            args[sa_key] = start
        payload = await _call_json(session, name, args)
        batch = _extract_jira_issues(payload)
        if not batch:
            break
        for issue in batch:
            items.append(_normalize_jira(issue))
            if len(items) >= cap:
                break
        page_cap = args[mr_key] if mr_key and mr_key in args else page_size
        if len(batch) < page_cap:
            break
        start += len(batch)
        if start > 10_000:
            break
    return items[:cap]


async def collect_work_items(
    session: Any,
    specs: list[ToolSpec],
    cfg: SyncConfig,
) -> list[WorkItem]:
    cap = max(1, min(cfg.max_per_source, 2000))

    async def safe(source: str, coro):
        try:
            return await coro
        except Exception as exc:  # noqa: BLE001
            logger.warning("Issue sync failed for %s: %s", source, exc)
            return []

    linear_items = await safe("linear", _sync_linear(session, specs, cap, cfg.linear_team_id))
    github_items = await safe("github", _sync_github(session, specs, cap, cfg.github_owner, cfg.github_repo))
    trello_items = await safe("trello", _sync_trello(session, specs, cap, cfg.trello_board_ids))
    jira_items = await safe("jira", _sync_jira(session, specs, cap, cfg))
    return [*linear_items, *github_items, *trello_items, *jira_items]


def run_issue_sync(client: MergeMCPClient, cfg: SyncConfig) -> list[WorkItem]:
    async def batch(session: Any) -> list[WorkItem]:
        specs = await client.list_tool_specs(session)
        return await collect_work_items(session, specs, cfg)

    return client.run(batch)
