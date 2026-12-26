"""Recognises a returning browser, so that each person sees only their own scrapes. No login needed."""

from __future__ import annotations

import hashlib
import re
import secrets

import streamlit as st

COOKIE = "scraper_visitor"
_VALID = re.compile(r"[A-Za-z0-9_-]{43}")


def read_cookie() -> str:
    return st.context.cookies.get(COOKIE, "")


def identify() -> str:
    """An unguessable id for this browser. Only its hash is ever stored on the server."""
    if "visitor" not in st.session_state:
        cookie = read_cookie()
        returning = bool(_VALID.fullmatch(cookie))
        st.session_state.visitor = cookie if returning else secrets.token_urlsafe(32)
        st.session_state.new_visitor = not returning
    return hashlib.sha256(st.session_state.visitor.encode()).hexdigest()


def remember() -> None:
    """Give a new browser its cookie, valid for a year. Call after the rest of the page."""
    if st.session_state.get("new_visitor"):
        st.html(f"""<script>
          document.cookie = "{COOKIE}={st.session_state.visitor}; path=/; max-age=31536000; SameSite=Strict"
            + (location.protocol === "https:" ? "; Secure" : "");
        </script>""", unsafe_allow_javascript=True)
