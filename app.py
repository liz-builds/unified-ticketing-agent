from __future__ import annotations

import logging
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import streamlit as st

from agent.loop import run_standup_agent_turn
from merge_mcp.client import MergeMCPClient
from slack_mcp import send_chat_turn_to_slack_via_merge
from ui.theme import inject_theme, landing_logo_html

logger = logging.getLogger(__name__)

CHIP_SUGGESTIONS: list[tuple[str, str]] = [
    ("What are all the to-do tasks on Jira?", ":material/task_alt:"),
    (
        "What are all the todo cards on my Trello Board?",
        ":material/view_kanban:",
    ),
    ("What are the open PRs on my GitHub?", ":material/code:"),
    ("Summarize my open tickets.", ":material/summarize:"),
    ("Show work items by status.", ":material/stacked_bar_chart:"),
]


def _secret(key: str, default: str = "") -> str:
    env_value = os.getenv(key)
    try:
        v = st.secrets.get(key, default)
        text = str(v) if v is not None else default
        if text.strip():
            return text
        return env_value if env_value is not None else default
    except FileNotFoundError:
        return env_value if env_value is not None else default


def _queue_prompt(text: str) -> None:
    st.session_state["_pending"] = text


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


def _llm_settings() -> tuple[str, str | None]:
    model = (_secret("LLM_MODEL", "").strip() or _secret("OPENAI_MODEL", "gpt-4o-mini")).strip()
    base = _secret("LLM_API_BASE", "").strip()
    if not base and model.lower().startswith("ollama/"):
        base = _secret("OLLAMA_BASE_URL", "")
    api_base = base.strip() or None
    return model, api_base


def _send_reply_to_slack(client: MergeMCPClient | None, user_prompt: str, assistant_reply: str) -> None:
    if not client:
        return
    app_name = _secret("SLACK_APP_NAME", "Unified standup assistant").strip() or "Unified standup assistant"
    send_chat_turn_to_slack_via_merge(
        client,
        user_message=user_prompt,
        assistant_message=assistant_reply,
        app_name=app_name,
        workspace=_secret("SLACK_WORKSPACE", "").strip(),
        channel=_secret("SLACK_CHANNEL", "").strip(),
    )


def main() -> None:
    st.set_page_config(page_title="Standup assistant", layout="centered")
    if "messages" not in st.session_state:
        st.session_state.messages = []

    client = _get_merge_client()
    llm_model, llm_api_base = _llm_settings()

    user_turns = sum(1 for m in st.session_state.messages if m["role"] == "user")
    landing = user_turns == 0
    inject_theme()

    if landing:
        merge_note = ""
        if not client:
            merge_note = (
                '<p class="uta-hero-sub" style="font-size:0.9rem;margin-top:-0.75rem;">'
                "Merge is not configured yet—replies will be limited until you add the "
                "<code style=\"background:#e8eaef;padding:0.12em 0.35em;border-radius:4px;\">MERGE_*</code> "
                "keys from <code style=\"background:#e8eaef;padding:0.12em 0.35em;border-radius:4px;\">"
                ".streamlit/secrets.toml.example</code>.</p>"
            )
        st.markdown(
            f"""<div class="uta-hero-shell">
{landing_logo_html(56)}
<h1 class="uta-hero-title">Unified standup assistant</h1>
<p class="uta-hero-sub">I am your standup sidekick, here for wins, blockers, and the occasional chaos.
I can ping GitHub, Jira, Trello, Linear, and other connected tools to bring back live updates.</p>
{merge_note}
</div>""",
            unsafe_allow_html=True,
        )

    with st.form("ask_form", clear_on_submit=True, border=False):
        row = st.columns([1, 0.07], gap="small", vertical_alignment="center")
        with row[0]:
            q = st.text_input(
                "question",
                label_visibility="collapsed",
                placeholder="Ask a question...",
            )
        with row[1]:
            submitted = st.form_submit_button("➤", type="tertiary", help="Send")
    if submitted and q and str(q).strip():
        st.session_state["_pending"] = str(q).strip()
        st.rerun()

    if landing:
        with st.container(key="chips_row"):
            for i, (prompt_text, icon) in enumerate(CHIP_SUGGESTIONS):
                st.button(
                    prompt_text,
                    icon=icon,
                    type="secondary",
                    key=f"chip_{i}",
                    on_click=_queue_prompt,
                    args=(prompt_text,),
                )

    prompt = None
    pending = st.session_state.pop("_pending", None)
    if pending is not None:
        prompt = pending

    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt})

    if not landing:
        for m in st.session_state.messages:
            with st.chat_message(m["role"]):
                st.markdown(m["content"])

    if prompt:
        if not client:
            reply = (
                "Merge is not configured, so I cannot call live tools. "
                "Add the Merge Agent Handler keys to `.streamlit/secrets.toml` (see `.streamlit/secrets.toml.example`)."
            )
        else:
            history = [
                {"role": m["role"], "content": m["content"]}
                for m in st.session_state.messages
                if m["role"] in ("user", "assistant")
            ]
            try:
                with st.spinner("Thinking…"):
                    reply = run_standup_agent_turn(
                        client,
                        history,
                        llm_model=llm_model,
                        llm_api_base=llm_api_base,
                    )
            except Exception:
                logger.exception("Standup agent turn failed")
                reply = (
                    "Something went wrong while processing your request. "
                    "Please try again. If it keeps happening, check the application logs."
                )

        st.session_state.messages.append({"role": "assistant", "content": reply})
        _send_reply_to_slack(client, prompt, reply)
        st.rerun()

    if not client and not landing:
        st.caption(
            "Add `MERGE_AGENT_HANDLER_API_KEY`, `MERGE_TOOL_PACK_ID`, and `MERGE_REGISTERED_USER_ID` "
            "to Streamlit secrets to enable tools."
        )


if __name__ == "__main__":
    main()
