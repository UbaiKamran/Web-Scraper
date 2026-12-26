"""AI connection and past scrapes."""

from __future__ import annotations

from datetime import datetime

import streamlit as st

from scraper import ai
from scraper.config import Settings
from scraper.store import History


def _look_up(provider: ai.Provider, key: str) -> tuple[bool | None, list[str]]:
    """Check a key and list its models, once per key. Kept in this visitor's session, never shared."""
    known = st.session_state.setdefault("ai_lookups", {})
    if (provider.name, key) not in known:
        with st.spinner("Checking the key"):
            works = ai.key_works(provider, key)
            models = [] if works is False else ai.list_models(provider, key)
        if works is None:
            return works, models  # could not ask, so try again next time
        known[provider.name, key] = works, models
    return known[provider.name, key]


def key_links() -> None:
    """Where to get a free key from each service."""
    for column, provider in zip(st.columns(len(ai.PROVIDERS)), ai.PROVIDERS.values()):
        with column:
            st.link_button(f"Get your {provider.name} key", provider.key_page, icon=":material/key:", width="stretch")
            st.caption(provider.about)


def connection(settings: Settings) -> None:
    st.subheader("AI connection")
    st.session_state.ai_client = None
    names = list(ai.PROVIDERS)
    ready = [n for n in names if settings.ai_key(ai.PROVIDERS[n].env)]
    name = st.selectbox("Service", names, index=names.index(ready[0]) if ready else 0, key="ai_service")
    provider = ai.PROVIDERS[name]
    st.caption(provider.about)

    # Remember each service's key while switching between them.
    typed_keys = st.session_state.setdefault("ai_keys", {})
    field = f"key-{name}"
    st.session_state.setdefault(field, typed_keys.get(name, ""))
    from_file = settings.ai_key(provider.env)
    typed = st.text_input(f"Your {name} API key", type="password", autocomplete="off", key=field,
                          placeholder="Using the key from .env" if from_file else provider.key_hint,
                          help="Only used to talk to this service. It is not saved, and is forgotten when you close the tab.")
    typed_keys[name] = typed
    key = typed.strip() or from_file
    if not key:
        st.markdown(f"[Get your {name} key]({provider.key_page}), then paste it here and press Enter.")
        return

    works, models = _look_up(provider, key)
    if works is False:
        st.error(f"{name} rejected this key. Copy it again from [your keys page]({provider.key_page}).")
        return
    if works:
        st.success("Key accepted", icon=":material/check:")
    else:
        st.warning(f"Could not reach {name} to check the key.")
    preferred = settings.ai_model(provider.env, provider.model)
    if models and preferred not in models:  # services retire models
        preferred = models[0]
    model = st.selectbox("Model", list(dict.fromkeys([preferred, *models])), key=f"model-{name}",
                         accept_new_options=True, help="Pick one or type a name.")
    if model:
        st.session_state.ai_client = ai.Client(provider, model, key)


def _when(created: str) -> str:
    then = datetime.fromisoformat(created)
    days = (datetime.now().date() - then.date()).days
    return f"{then:%H:%M}" if days == 0 else "yesterday" if days == 1 else f"{then:%d %b}"


def past(history: History, open_scrape) -> None:
    st.subheader("Past scrapes")
    rows = history.recent()
    if not rows:
        st.caption("Pages you scrape are listed here. Only this browser can see them.")
        return
    for row in rows:
        name, remove = st.columns([5, 1], gap="small", vertical_alignment="center")
        label = f"{row['host']}, {_when(row['created'])}"
        name.button(label, key=f"open-{row['id']}", on_click=open_scrape, args=(row["id"],), width="stretch",
                    help=f"{row['pages']} page{'s' if row['pages'] != 1 else ''}")
        remove.button("", icon=":material/delete:", key=f"del-{row['id']}", type="tertiary",
                      help="Delete this scrape", on_click=history.delete, args=(row["id"],))
