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

from agent.loop import AgentConnectorDefaults, run_standup_agent_turn
from connector_defaults import github_owner_repo_from_git, normalize_trello_board_id
from merge_mcp.client import MergeMCPClient
from slack_mcp import send_chat_turn_to_slack_via_merge
from slack_opt_in import (
    effective_triggers,
    slack_forward_requested,
    slack_forward_targets_previous_reply,
    strip_slack_forward_markers,
)
from ui.theme import inject_theme, landing_logo_html

logger = logging.getLogger(__name__)

CHIP_SUGGESTIONS: list[tuple[str, str]] = [
    ("What are all the to-do tasks assigned to me on Jira?", ":material/task_alt:"),
    ("What are the open PRs on my GitHub?", ":material/code:"),
    # ("Summarize my open tickets.", ":material/summarize:"),
    ("Show all my work items by status.", ":material/stacked_bar_chart:"),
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


def _secret_raw(key: str) -> object | None:
    """Like secrets/env lookup but preserves non-string TOML values (e.g. string lists)."""
    env_raw = os.getenv(key)
    try:
        v = st.secrets.get(key, None)
    except FileNotFoundError:
        return env_raw
    if v is not None:
        return v
    return env_raw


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


def _connector_defaults() -> AgentConnectorDefaults:
    trello = normalize_trello_board_id(_secret("DEFAULT_TRELLO_BOARD_ID", ""))
    raw_repo = _secret("DEFAULT_GITHUB_REPO", "").strip()
    owner_secret = _secret("DEFAULT_GITHUB_OWNER", "").strip()
    go_git, gr_git = github_owner_repo_from_git(ROOT)

    if "/" in raw_repo:
        owner_part, _, repo_part = raw_repo.partition("/")
        return AgentConnectorDefaults(
            trello_board_id=trello,
            github_repo=repo_part.strip(),
            github_owner=owner_part.strip(),
        )

    repo_short = raw_repo or "unified-ticketing-agent"
    owner = owner_secret
    if not owner and go_git and gr_git and (not raw_repo or repo_short.lower() == gr_git.lower()):
        owner = go_git

    return AgentConnectorDefaults(
        trello_board_id=trello,
        github_repo=repo_short,
        github_owner=owner,
    )


def _llm_settings() -> tuple[str, str | None]:
    model = (_secret("LLM_MODEL", "").strip() or _secret("OPENAI_MODEL", "gpt-4o-mini")).strip()
    base = _secret("LLM_API_BASE", "").strip()
    if not base and model.lower().startswith("ollama/"):
        base = _secret("OLLAMA_BASE_URL", "")
    api_base = base.strip() or None
    return model, api_base


def _sync_llm_env_from_secrets() -> None:
    """LiteLLM reads provider API keys from the process environment."""
    for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
        if os.environ.get(key):
            continue
        val = _secret(key, "").strip()
        if val:
            os.environ[key] = val


def _send_text_to_slack(client: MergeMCPClient | None, text: str) -> bool:
    if not client:
        return False
    app_name = _secret("SLACK_APP_NAME", "Unified standup assistant").strip() or "Unified standup assistant"
    return send_chat_turn_to_slack_via_merge(
        client,
        user_message=text,
        assistant_message="",
        app_name=app_name,
        workspace=_secret("SLACK_WORKSPACE", "").strip(),
        channel=_secret("SLACK_CHANNEL", "").strip(),
        include_assistant_reply=False,
    )


def _latest_assistant_message(messages: list[dict[str, str]]) -> str:
    for msg in reversed(messages):
        if msg.get("role") == "assistant":
            return str(msg.get("content", "")).strip()
    return ""


def main() -> None:
    st.set_page_config(page_title="Standup assistant", layout="centered")
    _sync_llm_env_from_secrets()
    if "messages" not in st.session_state:
        st.session_state.messages = []

    slack_toast = st.session_state.pop("_slack_toast", None)
    if slack_toast == "ok":
        st.toast("Posted to Slack.", icon="✅")
    elif slack_toast == "fail":
        st.toast(
            "Could not post to Slack. Check logs and that your tool pack includes a Slack message tool.",
            icon="⚠️",
        )

    client = _get_merge_client()
    llm_model, llm_api_base = _llm_settings()

    prompt = None
    pending = st.session_state.pop("_pending", None)
    if pending is not None:
        prompt = pending
    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt})

    # After appending a queued user message, recompute so the first turn shows chat
    # (including the in-flight question) instead of the hero while the bot thinks.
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

    if not landing:
        for m in st.session_state.messages:
            with st.chat_message(m["role"]):
                st.markdown(m["content"])
        if not client:
            st.caption(
                "Add `MERGE_AGENT_HANDLER_API_KEY`, `MERGE_TOOL_PACK_ID`, and `MERGE_REGISTERED_USER_ID` "
                "to Streamlit secrets to enable tools."
            )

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

    with st.container(key="ask_footer"):
        with st.form("ask_form", clear_on_submit=True, border=False, enter_to_submit=True):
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

    if prompt:
        slack_triggers = effective_triggers(_secret_raw("SLACK_FORWARD_TRIGGERS"))
        should_slack = slack_forward_requested(prompt, slack_triggers)
        targets_previous_reply = slack_forward_targets_previous_reply(prompt, slack_triggers)
        prompt_without_slack = strip_slack_forward_markers(prompt, slack_triggers) if should_slack else prompt
        prior_assistant_reply = _latest_assistant_message(st.session_state.messages[:-1]) if targets_previous_reply else ""
        slack_text = prior_assistant_reply if targets_previous_reply else prompt_without_slack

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
            if should_slack and history and history[-1].get("role") == "user":
                cleaned_prompt = prompt_without_slack
                if targets_previous_reply and not cleaned_prompt:
                    cleaned_prompt = "Please post your previous response to Slack."
                history[-1] = {
                    **history[-1],
                    "content": cleaned_prompt,
                }
            try:
                with st.spinner("Thinking…"):
                    reply = run_standup_agent_turn(
                        client,
                        history,
                        llm_model=llm_model,
                        llm_api_base=llm_api_base,
                        connector_defaults=_connector_defaults(),
                    )
            except Exception:
                logger.exception("Standup agent turn failed")
                reply = (
                    "Something went wrong while processing your request. "
                    "Please try again. If it keeps happening, check the application logs."
                )

        st.session_state.messages.append({"role": "assistant", "content": reply})
        if should_slack:
            ok = _send_text_to_slack(client, slack_text)
            st.session_state["_slack_toast"] = "ok" if ok else "fail"
        st.rerun()


if __name__ == "__main__":
    main()
