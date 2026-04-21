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

        provider = st.radio(
            "Model provider",
            ("OpenAI", "Open source (Ollama-compatible)"),
            horizontal=False,
        )
        openai_model = st.text_input("OpenAI model", value=_secret("OPENAI_MODEL", "gpt-4o-mini"))
        ollama_base = st.text_input("Ollama base URL", value=_secret("OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1"))
        ollama_model = st.text_input("Ollama model", value=_secret("OLLAMA_MODEL", "llama3.2"))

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

    if refresh:
        if not client:
            st.session_state.last_sync_error = "Merge client not configured."
        else:
            cfg = SyncConfig(
                max_per_source=max_per,
                github_owner=gh_owner,
                github_repo=gh_repo,
                linear_team_id=linear_team,
                trello_board_ids=trello_boards,
                jira_jql=jira_jql,
                jira_project_key=jira_project,
            )
            try:
                items = run_issue_sync(client, cfg)
                st.session_state.work_items = [i.model_dump(mode="json") for i in items]
                st.session_state.last_sync_error = ""
                st.success(f"Synced {len(items)} work items.")
            except Exception as exc:  # noqa: BLE001
                st.session_state.last_sync_error = str(exc)
                st.error(f"Sync failed: {exc}")

    items = _items_from_state()
    counts = _counts(items)
    n_linear = counts["linear"]
    n_github = counts["github"]
    n_trello = counts["trello"]
    n_jira = counts["jira"]
    n_total = len(items)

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

    prompt = st.chat_input("Message")
    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt})

    for m in st.session_state.messages:
        with st.chat_message(m["role"]):
            st.markdown(m["content"])

    if prompt:
        if not client:
            reply = "Merge is not configured, so I cannot call live tools. Add secrets and refresh."
        elif provider == "OpenAI" and not _secret("OPENAI_API_KEY"):
            reply = "OpenAI API key missing from secrets (OPENAI_API_KEY)."
        else:
            history = [
                {"role": m["role"], "content": m["content"]}
                for m in st.session_state.messages
                if m["role"] in ("user", "assistant")
            ]
            summary = _summarize_items(items)
            try:
                with st.spinner("Thinking with tools…"):
                    reply = run_standup_agent_turn(
                        client,
                        history,
                        provider="openai" if provider == "OpenAI" else "ollama",
                        openai_api_key=_secret("OPENAI_API_KEY"),
                        openai_model=openai_model,
                        ollama_base_url=ollama_base,
                        ollama_model=ollama_model,
                        work_items_summary=summary,
                    )
            except Exception as exc:  # noqa: BLE001
                reply = f"Agent error: {exc}"

        st.session_state.messages.append({"role": "assistant", "content": reply})
        st.rerun()


if __name__ == "__main__":
    main()
