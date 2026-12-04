"""Names parqet has no logo for get a fixed image instead of the monogram."""

import streamlit_app


def test_override_wins_without_asking_parqet(monkeypatch):
    def _no_network(url):
        raise AssertionError(f"looked up {url}")
    monkeypatch.setattr(streamlit_app, "_logo_resolves", _no_network)
    html = streamlit_app._logo_img("ANT")
    assert html.startswith("<img") and "anthropic.com" in html


def test_unknown_symbol_still_gets_the_monogram(monkeypatch):
    monkeypatch.setattr(streamlit_app, "_logo_resolves", lambda url: False)
    html = streamlit_app._logo_img("ZZZZ")
    assert html.startswith("<span") and ">Z<" in html
