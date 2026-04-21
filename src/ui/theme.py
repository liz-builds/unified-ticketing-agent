from __future__ import annotations

import streamlit as st

_SVG_NS = "http://www.w3.org/2000/svg"


def _svg(icon_id: str, paths: str, size: int = 18) -> str:
    return (
        f'<svg xmlns="{_SVG_NS}" width="{size}" height="{size}" viewBox="0 0 24 24" '
        'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
        f'stroke-linejoin="round" class="uta-icon" aria-hidden="true" data-icon="{icon_id}">{paths}</svg>'
    )


def icon(name: str, size: int = 18) -> str:
    """Inline Lucide-style SVGs (stroke icons)."""
    icons = {
        "message": _svg(
            "message",
            '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
            size,
        ),
        "refresh": _svg(
            "refresh",
            '<path d="M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/>'
            '<path d="M3 3v5h5"/><path d="M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16"/>'
            '<path d="M16 21h5v-5"/>',
            size,
        ),
        "layers": _svg(
            "layers",
            '<path d="m12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z"/>'
            '<path d="m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65"/>'
            '<path d="m22 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65"/>',
            size,
        ),
        "circle-dot": _svg(
            "circle-dot",
            '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="1"/>',
            size,
        ),
        "send": _svg(
            "send",
            '<path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/>',
            size,
        ),
        "github": _svg(
            "github",
            '<path d="M15 22v-4a4.8 4.8 0 0 0-1-3.5c3 0 6-2 6-5.5.08-1.25-.27-2.48-1-3.5.28-1.15.28-2.35 0-3.5 0 0-1 0-3 1.5-2.64-.38-5.38-.38-8 0C6 2 5 2 5 2c-.3 1.15-.3 2.35 0 3.5A5.403 5.403 0 0 0 4 9c0 3.5 3 5.5 6 5.5-.39.49-.68 1.05-.85 1.65-.17.6-.22 1.23-.15 1.85v4"/>'
            '<path d="M9 18c-4.51 2-5-2-7-2"/>',
            size,
        ),
        "ticket": _svg(
            "ticket",
            '<path d="M2 9a3 3 0 0 1 0 6v2a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-2a3 3 0 0 1 0-6V7a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2Z"/>'
            '<path d="M13 5v2"/><path d="M13 17v2"/><path d="M13 11v2"/>',
            size,
        ),
    }
    return icons.get(name, icons["circle-dot"])


def inject_theme() -> None:
    st.markdown(
        """
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:ital,opsz,wght@0,9..40,400;0,9..40,500;0,9..40,600;1,9..40,400&display=swap');

:root {
  --uta-bg: #f4f1eb;
  --uta-panel: #ebe6dd;
  --uta-ink: #141414;
  --uta-muted: #5c5c5c;
  --uta-line: #cfc7ba;
  --uta-accent: #1a1a1a;
}

html, body, [class*="css"]  {
  font-family: "DM Sans", system-ui, -apple-system, sans-serif;
}

.block-container {
  padding-top: 1.25rem;
  padding-bottom: 3rem;
  max-width: 1100px;
}

.stApp {
  background: radial-gradient(1200px 600px at 10% -10%, #e3ded4 0%, var(--uta-bg) 55%, #efeae2 100%);
  color: var(--uta-ink);
}

[data-testid="stSidebar"] {
  background: linear-gradient(180deg, #e8e2d8 0%, #e3ddd3 100%);
  border-right: 1px solid var(--uta-line);
}

.uta-hero {
  border: 1px solid var(--uta-line);
  background: rgba(255,255,255,0.35);
  backdrop-filter: blur(6px);
  border-radius: 14px;
  padding: 1.1rem 1.25rem;
  margin-bottom: 1rem;
  box-shadow: 0 10px 30px rgba(20,20,20,0.06);
  animation: utaFadeUp 520ms ease-out both;
}

.uta-metric {
  border: 1px solid var(--uta-line);
  background: rgba(255,255,255,0.45);
  border-radius: 12px;
  padding: 0.85rem 1rem;
  transition: transform 180ms ease, border-color 180ms ease, box-shadow 180ms ease;
  animation: utaFadeUp 520ms ease-out both;
}
.uta-metric:hover {
  transform: translateY(-2px);
  border-color: #b9b0a2;
  box-shadow: 0 12px 28px rgba(20,20,20,0.08);
}

.uta-icon-wrap {
  display: inline-flex;
  align-items: center;
  gap: 0.45rem;
  color: var(--uta-accent);
  vertical-align: middle;
}
.uta-icon {
  display: inline-block;
  vertical-align: middle;
}

div[data-testid="stChatMessage"] {
  animation: utaFadeUp 420ms ease-out both;
}

@keyframes utaFadeUp {
  from { opacity: 0; transform: translateY(6px); }
  to { opacity: 1; transform: translateY(0); }
}

@media (prefers-reduced-motion: reduce) {
  .uta-hero, .uta-metric, div[data-testid="stChatMessage"] {
    animation: none !important;
  }
  .uta-metric:hover { transform: none; }
}
</style>
        """,
        unsafe_allow_html=True,
    )


def icon_label(icon_name: str, label: str, size: int = 18) -> str:
    return f'<span class="uta-icon-wrap">{icon(icon_name, size)}<span>{label}</span></span>'
