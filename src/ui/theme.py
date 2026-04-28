from __future__ import annotations

import math

import streamlit as st

_SVG_NS = "http://www.w3.org/2000/svg"


def landing_logo_html(size: int = 56) -> str:
    """Hub-and-spokes mark similar to Streamlit’s assistant landing."""
    s = size
    r_hub, r_spoke = 4, 3
    cx, cy = s / 2, s / 2
    spokes = []
    for i in range(6):
        ang = math.pi / 2 + i * math.pi / 3
        sx = cx + (s * 0.34) * math.cos(ang)
        sy = cy - (s * 0.34) * math.sin(ang)
        spokes.append(f'<circle cx="{sx:.2f}" cy="{sy:.2f}" r="{r_spoke}" fill="#3D4044"/>')
    hub = f'<circle cx="{cx}" cy="{cy}" r="{r_hub}" fill="#3D4044"/>'
    lines = []
    for i in range(6):
        ang = math.pi / 2 + i * math.pi / 3
        sx = cx + (s * 0.34) * math.cos(ang)
        sy = cy - (s * 0.34) * math.sin(ang)
        lines.append(
            f'<line x1="{cx}" y1="{cy}" x2="{sx:.2f}" y2="{sy:.2f}" '
            'stroke="#3D4044" stroke-width="1.5" stroke-linecap="round"/>'
        )
    inner = "\n  ".join(lines + spokes + [hub])
    return (
        f'<div class="uta-landing-logo" aria-hidden="true">'
        f'<svg width="{s}" height="{s}" viewBox="0 0 {s} {s}" xmlns="{_SVG_NS}">\n  {inner}\n</svg>'
        f"</div>"
    )


def inject_theme() -> None:
    st.markdown(
        f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

:root {{
  --uta-bg: #eef1f5;
  --uta-panel: #ffffff;
  --uta-ink: #31333f;
  --uta-muted: #6c6c7a;
  --uta-line: #e0e2e6;
  --uta-accent: #31333f;
}}

html, body, [class*="css"] {{
  font-family: "Inter", system-ui, -apple-system, sans-serif;
}}

.block-container {{
  padding-top: 4.5rem;
  padding-bottom: 3rem;
  max-width: 900px;
}}

.stApp {{
  background: var(--uta-bg);
  color: var(--uta-ink);
}}

.uta-hero-shell {{
  max-width: 720px;
  margin: 0 auto;
  text-align: center;
  padding: 2.5rem 1rem 2rem;
}}

.uta-landing-logo {{
  display: flex;
  justify-content: center;
  margin-bottom: 1.75rem;
}}

.uta-hero-title {{
  font-size: 2rem;
  font-weight: 700;
  letter-spacing: -0.03em;
  color: var(--uta-ink);
  margin: 0 0 0.5rem;
  line-height: 1.2;
}}

.uta-hero-sub {{
  font-size: 1rem;
  color: var(--uta-muted);
  margin: 0 auto 2rem;
  max-width: 34rem;
  line-height: 1.5;
  text-align: left;
}}

/* Composer: keep the pill input last (below hero, chips, or transcript) */
.st-key-ask_footer {{
  margin-top: 1.5rem;
}}

/* Form: transparent shell, the horizontal block inside is the pill */
section.main div[data-testid="stForm"],
div[data-testid="stForm"] {{
  background: transparent !important;
  border: none !important;
  outline: none !important;
  box-shadow: none !important;
  padding: 0 !important;
}}

section.main div[data-testid="stForm"] div[data-testid="stVerticalBlockBorderWrapper"],
div[data-testid="stForm"] div[data-testid="stVerticalBlockBorderWrapper"] {{
  border: none !important;
  background: transparent !important;
}}

/* The horizontal block is the pill */
section.main div[data-testid="stForm"] div[data-testid="stHorizontalBlock"],
div[data-testid="stForm"] div[data-testid="stHorizontalBlock"] {{
  display: flex !important;
  flex-direction: row !important;
  align-items: center !important;
  flex-wrap: nowrap !important;
  gap: 0 !important;
  width: 100% !important;
  box-sizing: border-box !important;
  background: #fff !important;
  border: 1px solid rgba(49,51,63,0.2) !important;
  border-radius: 9999px !important;
  overflow: hidden !important;
  padding: 0 0 0 1.2rem !important;
  min-height: 3rem !important;
  box-shadow: none !important;
}}

section.main div[data-testid="stForm"] div[data-testid="stHorizontalBlock"]:focus-within,
div[data-testid="stForm"] div[data-testid="stHorizontalBlock"]:focus-within {{
  border-color: rgba(49,51,63,0.5) !important;
  outline: none !important;
  box-shadow: none !important;
}}

/* First column (text input) stretches */
section.main div[data-testid="stForm"] div[data-testid="stHorizontalBlock"] > div:first-child,
div[data-testid="stForm"] div[data-testid="stHorizontalBlock"] > div:first-child {{
  flex: 1 1 0% !important;
  min-width: 0 !important;
  margin: 0 !important;
  padding: 0 !important;
}}

/* Second column (button) is as narrow as possible */
section.main div[data-testid="stForm"] div[data-testid="stHorizontalBlock"] > div:last-child,
div[data-testid="stForm"] div[data-testid="stHorizontalBlock"] > div:last-child {{
  flex: 0 0 auto !important;
  display: flex !important;
  align-items: center !important;
  justify-content: center !important;
  margin: 0 !important;
  padding: 0 1.2rem 0 0 !important;
}}

/* Text input internals: no chrome */
section.main div[data-testid="stForm"] .stTextInput label,
div[data-testid="stForm"] .stTextInput label {{
  display: none !important;
}}

section.main div[data-testid="stForm"] div[data-testid="stTextInput"],
div[data-testid="stForm"] div[data-testid="stTextInput"] {{
  background: transparent !important;
  border: none !important;
  box-shadow: none !important;
}}

section.main div[data-testid="stForm"] .stTextInput [data-baseweb="input"],
section.main div[data-testid="stForm"] .stTextInput [data-baseweb="base-input"],
section.main div[data-testid="stForm"] div[data-testid="stTextInputRootElement"],
section.main div[data-testid="stForm"] .stTextInput > div,
section.main div[data-testid="stForm"] .stTextInput > div > div,
div[data-testid="stForm"] .stTextInput [data-baseweb="input"],
div[data-testid="stForm"] .stTextInput [data-baseweb="base-input"],
div[data-testid="stForm"] div[data-testid="stTextInputRootElement"],
div[data-testid="stForm"] .stTextInput > div,
div[data-testid="stForm"] .stTextInput > div > div {{
  display: flex !important;
  align-items: center !important;
  background: transparent !important;
  border: none !important;
  border-width: 0 !important;
  outline: none !important;
  border-radius: 0 !important;
  box-shadow: none !important;
}}

section.main div[data-testid="stForm"] .stTextInput input,
div[data-testid="stForm"] .stTextInput input {{
  border: none !important;
  background: transparent !important;
  padding: 0 !important;
  font-size: 1rem !important;
  line-height: 1.2 !important;
  height: 3rem !important;
  width: 100% !important;
  box-sizing: border-box !important;
  box-shadow: none !important;
  color: var(--uta-ink) !important;
}}

section.main div[data-testid="stForm"] .stTextInput input::placeholder,
div[data-testid="stForm"] .stTextInput input::placeholder {{
  color: #8b8b98 !important;
  opacity: 1 !important;
}}

section.main div[data-testid="stForm"] .stTextInput input:focus,
div[data-testid="stForm"] .stTextInput input:focus {{
  outline: none !important;
  box-shadow: none !important;
}}

/* Send button: bare icon, no background */
section.main div[data-testid="stForm"] div[data-testid="stHorizontalBlock"] > div:last-child button,
div[data-testid="stForm"] div[data-testid="stHorizontalBlock"] > div:last-child button {{
  background: transparent !important;
  border: none !important;
  box-shadow: none !important;
  padding: 0 !important;
  margin: 0 !important;
  color: #bcc4d0 !important;
  font-size: 1rem !important;
  line-height: 1 !important;
  display: inline-flex !important;
  align-items: center !important;
  width: auto !important;
  min-width: 0 !important;
  transition: color 0.15s !important;
}}

/* Empty: non-interactive */
div[data-testid="stForm"] div[data-testid="stHorizontalBlock"]:has(.stTextInput input:placeholder-shown) > div:last-child button {{
  pointer-events: none !important;
  cursor: default !important;
  color: #bcc4d0 !important;
}}

/* Has text: dark and clickable */
div[data-testid="stForm"] div[data-testid="stHorizontalBlock"]:has(.stTextInput input:not(:placeholder-shown)) > div:last-child button {{
  pointer-events: auto !important;
  cursor: pointer !important;
  color: #31333f !important;
}}

/* Suggestions: space above chips when they follow transcript or hero */
.st-key-chips_row {{
  margin-top: 1rem;
}}

/* Chips row: flex container that wraps pill chips naturally */
.st-key-chips_row > div[data-testid="stVerticalBlock"] {{
  display: flex !important;
  flex-direction: row !important;
  flex-wrap: wrap !important;
  gap: 0.5rem !important;
  align-items: center !important;
}}

/* Every direct child (element wrapper) must not stretch */
.st-key-chips_row > div[data-testid="stVerticalBlock"] > div[data-testid="stVerticalBlockBorderWrapper"],
.st-key-chips_row > div[data-testid="stVerticalBlock"] > div[data-testid="stVerticalBlockBorderWrapper"] > div,
.st-key-chips_row [data-testid="stButton"] {{
  width: auto !important;
  flex: 0 0 auto !important;
}}

/* The chip button itself */
.st-key-chips_row button {{
  border-radius: 9999px !important;
  background: #fff !important;
  border: 1px solid var(--uta-line) !important;
  color: var(--uta-ink) !important;
  font-weight: 500 !important;
  font-size: 0.9rem !important;
  padding: 0.5rem 1.1rem !important;
  width: auto !important;
  min-width: 0 !important;
  white-space: nowrap !important;
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  line-height: 1 !important;
  box-shadow: none !important;
}}

.st-key-chips_row button:hover {{
  border-color: #c5c8ce !important;
  background: #fafbfc !important;
}}

div[data-testid="stChatMessage"] {{
  animation: utaFadeUp 420ms ease-out both;
}}

@keyframes utaFadeUp {{
  from {{ opacity: 0; transform: translateY(6px); }}
  to {{ opacity: 1; transform: translateY(0); }}
}}

@media (prefers-reduced-motion: reduce) {{
  div[data-testid="stChatMessage"] {{
    animation: none !important;
  }}
}}
</style>
        """,
        unsafe_allow_html=True,
    )
    # Markdown <style> is scoped / loses to Emotion on widgets in recent Streamlit.
    # st.html attaches in the app tree; a non-style-only body keeps it on the main
    # path (see https://github.com/streamlit/streamlit/issues/10384). Prefix with
    # .stApp for specificity. This app has a single composer text_input.
    st.html(
        '<span aria-hidden="true" style="display:none!important;font-size:0">.</span>'
        "<style>"
        "html body div.stApp [data-testid=\"InputInstructions\"],"
        "html body div.stApp [data-testid=\"stFormSubmitInstruction\"] {"
        "display:none !important;"
        "visibility:hidden !important;"
        "height:0 !important;"
        "overflow:hidden !important;"
        "margin:0 !important;"
        "padding:0 !important;"
        "border:0 !important;"
        "clip-path:inset(50%) !important;"
        "}"
        "</style>",
        width="content",
    )
