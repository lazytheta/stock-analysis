"""Gedeelde promptbibliotheek voor de consumentenversie (Moatpicker)."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

import mcp_server
import prescan_prompts


@pytest.fixture
def mock_store(monkeypatch):
    store = MagicMock()
    monkeypatch.setattr(mcp_server, "config_store", store)
    monkeypatch.setattr(mcp_server, "get_supabase_client", lambda: MagicMock())
    # Geen EDGAR-call voor het {capital_engine}-blok.
    monkeypatch.setattr(mcp_server.gather_data, "fetch_fundamentals",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no network")))
    return store


def test_shared_library_never_touches_user_prefs(mock_store):
    mock_store.load_config.return_value = {"company": "Microsoft", "ai_notes": {}}
    out = mcp_server._get_prescan_prompts_impl("MSFT", user_id="u1", shared_library=True)
    mock_store.load_user_prefs.assert_not_called()
    mock_store.save_user_prefs.assert_not_called()
    assert [e["title"] for e in out] == [e["title"] for e in prescan_prompts.merge_defaults([])[0]]


def test_shared_library_ignores_edited_user_prompt(mock_store):
    mock_store.load_config.return_value = {"company": "Microsoft", "ai_notes": {}}
    mock_store.load_user_prefs.return_value = {
        "ai_prompts": [{"title": "Moat Analysis", "prompt": "EDITED"}]}
    out = mcp_server._get_prescan_prompts_impl("MSFT", user_id="u1", shared_library=True)
    assert all("EDITED" not in e["prompt"] for e in out)


def test_default_still_reads_user_prefs(mock_store):
    mock_store.load_config.return_value = {"company": "Microsoft", "ai_notes": {}}
    mock_store.load_user_prefs.return_value = {}
    mcp_server._get_prescan_prompts_impl("MSFT", user_id="u1")
    mock_store.load_user_prefs.assert_called_once()
