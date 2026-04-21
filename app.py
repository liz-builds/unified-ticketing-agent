from __future__ import annotations

import sys
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import streamlit as st
from dotenv import load_dotenv

from agent.loop import run_standup_agent_turn
from issue_sync import SyncConfig, run_issue_sync
from merge_mcp.client import MergeMCPClient, mcp_url
from models.work_item import WorkItem
from ui.theme import icon, icon_label, inject_theme

load_dotenv(ROOT / ".env")


def _secret(key: str, default: str = "") -> str:
    try:
        v = st.secrets.get(key, default)
        return str(v) if v is not None else default
    except FileNotFoundError:
        return default


def _get_merge_client() -> MergeMCPClient | None:
    api_key = _secret("MERGE_AGENT_HANDLER_API_KEY")
    tool_pack = _secret("MERGE_TOOL_PACK_ID")
    reg_user = _secret("MERGE_REGISTERED_USER_ID")
    host = _secret("MERGE_API_HOST", "https://ah-api.merge.dev")
    if not api_key or not tool_pack or not reg_user:
        return None
    if "chat_id" not in st.session_state:
        st.session_state.chat_id = str(uuid.uuid4())
    return MergeMCPClient(
        api_host=host,
        tool_pack_id=tool_pack,
        registered_user_id=reg_user,
        api_key=api_key,
        chat_id=st.session_state.chat_id,
    )


def _items_from_state() -> list[WorkItem]:
    raw = st.session_state.get("work_items") or []
    out: list[WorkItem] = []
    for row in raw:
        try:
            out.append(WorkItem.model_validate(row))
        except Exception:
            continue
    return out


def _summarize_items(items: list[WorkItem], limit: int = 350) -> str:
    lines: list[str] = []
    for it in items[:limit]:
        lines.append(
            f"- [{it.source.value}] {it.title} | state={it.state} | id={it.external_id} | url={it.url or ''}"
        )
    body = "\n".join(lines)
    if len(items) > limit:
        body += f"\n…truncated ({len(items) - limit} more not shown)"
    return body


def _counts(items: list[WorkItem]) -> dict[str, int]:
    c = {"linear": 0, "github": 0, "trello": 0, "jira": 0, "unknown": 0}
    for it in items:
        k = it.source.value
        c[k] = c.get(k, 0) + 1
    return c


def main() -> None:
    st.set_page_config(page_title="Standup", layout="wide")
    inject_theme()

    st.markdown(
        f'<div class="uta-hero"><div class="uta-icon-wrap">{icon("message", 20)}'
        "<span><strong>Standup workspace</strong> — Linear, GitHub, Trello, and Jira via Merge Agent Handler</span></div></div>",
        unsafe_allow_html=True,
    )

    client = _get_merge_client()

    with st.sidebar:
        st.markdown(f'<div class="uta-icon-wrap">{icon_label("layers", "Configuration", 18)}</div>', unsafe_allow_html=True)
        st.caption("Populate `.streamlit/secrets.toml` (see `.streamlit/secrets.toml.example`).")

        _lm = _secret("LLM_MODEL", "").strip()
        _legacy = _secret("OPENAI_MODEL", "gpt-4o-mini")
        _model_default = _lm or _legacy
        llm_model = st.text_input(
            "LLM model (LiteLLM id)",
            value=_model_default,
            help="Examples: gpt-4o-mini, openai/gpt-4o-mini, ollama/llama3.2, anthropic/claude-3-5-haiku-20241022. See LiteLLM provider docs for env vars.",
        )
        _base = _secret("LLM_API_BASE", "").strip()
        if not _base and _model_default.lower().startswith("ollama/"):
            _base = _secret("OLLAMA_BASE_URL", "")
        llm_api_base = st.text_input(
            "Optional API base URL",
            value=_base,
            help="Leave empty for hosted providers. For local Ollama (OpenAI-compatible), set e.g. http://127.0.0.1:11434/v1 in secrets or here.",
        )

        st.divider()
        st.markdown("**Scope filters**")
        gh_owner = st.text_input("GitHub owner", value=_secret("GITHUB_OWNER", ""))
        gh_repo = st.text_input("GitHub repo", value=_secret("GITHUB_REPO", ""))
        linear_team = st.text_input("Linear team id (optional)", value=_secret("LINEAR_TEAM_ID", ""))
        trello_boards = st.text_input("Trello board ids (comma-separated, optional)", value=_secret("TRELLO_BOARD_IDS", ""))
        st.markdown("**Jira**")
        jira_project = st.text_input("Jira project key (optional)", value=_secret("JIRA_PROJECT_KEY", ""))
        jira_jql = st.text_area(
            "Jira JQL (optional, overrides project key)",
            value=_secret("JIRA_JQL", ""),
            height=88,
            help="Merge requires a bounded query. Example: project = TEAM ORDER BY updated DESC",
        )
        max_per = st.slider("Max items per source", min_value=25, max_value=500, value=200, step=25)

        st.divider()
        if client:
            url = mcp_url(client.api_host, client.tool_pack_id, client.registered_user_id)
            st.caption("MCP endpoint")
            st.code(url, language="text")
        else:
            st.warning("Merge secrets missing. Add MERGE_AGENT_HANDLER_API_KEY, MERGE_TOOL_PACK_ID, MERGE_REGISTERED_USER_ID.")

        refresh = st.button("Refresh work items", use_container_width=True)

    if "work_items" not in st.session_state:
        st.session_state.work_items = []
    if "messages" not in st.session_state:
        st.session_state.messages = [
            {
                "role": "assistant",
                "content": (
                    "Ask anything about your synced work items, or request a standup summary. "
                    "Use **Refresh work items** after connecting accounts in Merge."
                ),
            }
        ]
    if "last_sync_error" not in st.session_state:
        st.session_state.last_sync_error = ""
    if "initial_fetch_done" not in st.session_state:
        st.session_state.initial_fetch_done = False

    cfg = SyncConfig(
        max_per_source=max_per,
        github_owner=gh_owner,
        github_repo=gh_repo,
        linear_team_id=linear_team,
        trello_board_ids=trello_boards,
        jira_jql=jira_jql,
        jira_project_key=jira_project,
    )

    if refresh:
        st.session_state.initial_fetch_done = True
        if not client:
            st.session_state.last_sync_error = "Merge client not configured."
        else:
            try:
                items = run_issue_sync(client, cfg)
                st.session_state.work_items = [i.model_dump(mode="json") for i in items]
                st.session_state.last_sync_error = ""
                st.success(f"Synced {len(items)} work items.")
            except Exception as exc:  # noqa: BLE001
                st.session_state.last_sync_error = str(exc)
                st.error(f"Sync failed: {exc}")
    elif not st.session_state.initial_fetch_done:
        st.session_state.initial_fetch_done = True
        if client:
            try:
                with st.spinner("Loading work items from Merge…"):
                    items = run_issue_sync(client, cfg)
                st.session_state.work_items = [i.model_dump(mode="json") for i in items]
                st.session_state.last_sync_error = ""
            except Exception as exc:  # noqa: BLE001
                st.session_state.last_sync_error = str(exc)

    items = _items_from_state()
    counts = _counts(items)
    n_linear = counts["linear"]
    n_github = counts["github"]
    n_trello = counts["trello"]
    n_jira = counts["jira"]
    n_unknown = counts.get("unknown", 0)
    n_total = len(items)

    st.markdown("**Synced work items**")
    st.caption(
        "How many issues, tickets, and cards were loaded from Merge on the last sync, split by tool. "
        "Change scope in the sidebar, then use **Refresh work items** to pull again. "
        "Optional filters narrow scope: GitHub owner/repo (otherwise issues assigned to you via search), "
        "Linear team id, Trello board ids (otherwise your boards from list_boards), "
        "Jira project or JQL (otherwise issues assigned to you)."
    )
    if st.session_state.last_sync_error:
        st.error(st.session_state.last_sync_error)
    elif st.session_state.initial_fetch_done and client and n_total == 0:
        st.info(
            "Last sync returned no items. Check that connectors are linked in Merge, "
            "your tool pack exposes the expected tools (e.g. GitHub **search_issues** when owner/repo are blank), "
            "and that you have assigned issues or other matching data in each system."
        )

    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        st.markdown(
            f'<div class="uta-metric">{icon_label("circle-dot", f"Linear — {n_linear}", 18)}</div>',
            unsafe_allow_html=True,
        )
    with c2:
        st.markdown(
            f'<div class="uta-metric">{icon_label("github", f"GitHub — {n_github}", 18)}</div>',
            unsafe_allow_html=True,
        )
    with c3:
        st.markdown(
            f'<div class="uta-metric">{icon_label("layers", f"Trello — {n_trello}", 18)}</div>',
            unsafe_allow_html=True,
        )
    with c4:
        st.markdown(
            f'<div class="uta-metric">{icon_label("ticket", f"Jira — {n_jira}", 18)}</div>',
            unsafe_allow_html=True,
        )
    with c5:
        st.markdown(
            f'<div class="uta-metric">{icon_label("refresh", f"Total — {n_total}", 18)}</div>',
            unsafe_allow_html=True,
        )
    if n_unknown:
        st.caption(
            f"{n_unknown} loaded item(s) have an unrecognized source and are counted in **Total** but not in a per-tool tile."
        )

    prompt = st.chat_input("Message")
    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt})

    for m in st.session_state.messages:
        with st.chat_message(m["role"]):
            st.markdown(m["content"])

    if prompt:
        if not client:
            reply = "Merge is not configured, so I cannot call live tools. Add secrets and refresh."
        else:
            history = [
                {"role": m["role"], "content": m["content"]}
                for m in st.session_state.messages
                if m["role"] in ("user", "assistant")
            ]
            summary = _summarize_items(items)
            try:
                with st.spinner("Thinking with tools…"):
                    api_base = llm_api_base.strip() or None
                    reply = run_standup_agent_turn(
                        client,
                        history,
                        llm_model=llm_model.strip(),
                        llm_api_base=api_base,
                        work_items_summary=summary,
                    )
            except Exception as exc:  # noqa: BLE001
                reply = f"Agent error: {exc}"

        st.session_state.messages.append({"role": "assistant", "content": reply})
        st.rerun()


if __name__ == "__main__":
    main()
