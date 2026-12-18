"""Moatpicker-MCP: slanke toolset, add_ticker, get_started en de dispatcher."""

from __future__ import annotations

import pytest
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

import consumer_rules
import mcp_server
from consumer_handler import (
    ANALYSIS_METHOD_TEXT,
    CONSUMER_HANDLERS,
    CONSUMER_TOOL_NAMES,
    CONSUMER_TOOLS,
    GET_STARTED_TEXT,
    consumer_mcp_endpoint,
)


# ---- helpers ----


def rpc(endpoint, method, params=None, user_id=None):
    """Eén JSON-RPC-call tegen het endpoint, met user_id zoals de auth-laag die zet."""
    inner = Starlette(routes=[Route("/mcp", endpoint, methods=["POST"])])

    async def app(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})
            if user_id is not None:
                scope["state"]["user_id"] = user_id
        await inner(scope, receive, send)

    with TestClient(app) as client:
        response = client.post(
            "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})
    return response.json()


def list_tools(endpoint):
    return rpc(endpoint, "tools/list", user_id="u1")["result"]["tools"]


def call_tool(endpoint, name, arguments, user_id):
    return rpc(endpoint, "tools/call", {"name": name, "arguments": arguments}, user_id=user_id)


def text_of(response):
    return response["result"]["content"][0]["text"]


# ---- toolset ----


def test_tools_list_is_exactly_the_consumer_set():
    tools = list_tools(consumer_mcp_endpoint)
    assert {t["name"] for t in tools} == set(CONSUMER_TOOL_NAMES)
    assert len(tools) == len(CONSUMER_TOOL_NAMES)
    assert all("annotations" in t for t in tools)
    assert set(CONSUMER_HANDLERS) == set(CONSUMER_TOOL_NAMES)


def test_every_tool_has_all_three_annotations():
    for tool in CONSUMER_TOOLS:
        ann = tool["annotations"]
        assert set(ann) >= {"readOnlyHint", "destructiveHint", "openWorldHint"}, tool["name"]
        assert ann["destructiveHint"] is False, tool["name"]


@pytest.mark.parametrize("name,read_only,open_world", [
    ("get_watchlist", True, True),
    ("get_config", True, False),
    ("get_fundamentals", True, True),
    ("get_prescan_prompts", True, False),
    ("get_prescan_sections", True, False),
    ("get_started", True, False),
    ("get_analysis_method", True, False),
    ("tickers_missing_section", True, False),
    ("calculate_valuation", True, False),
    ("add_ticker", False, True),
    ("refresh_peer_multiples", False, True),
    ("calculate_multi_lens_valuation", False, True),
    ("save_to_watchlist", False, False),
    ("set_category", False, False),
])
def test_annotation_values(name, read_only, open_world):
    ann = {t["name"]: t for t in CONSUMER_TOOLS}[name]["annotations"]
    assert ann["readOnlyHint"] is read_only
    assert ann["openWorldHint"] is open_world


def test_shared_tools_list_is_not_mutated():
    import consumer_handler

    lt = consumer_handler.mcp_handler  # de module die consumer_handler gebruikt
    assert all("annotations" not in t for t in lt.TOOLS)


@pytest.mark.parametrize("name", ["t212_positions", "add_aspirant", "refresh_all_valuations",
                                  "add_price_alert"])
def test_old_app_tools_are_unknown(name):
    r = call_tool(consumer_mcp_endpoint, name, {}, user_id="u1")
    assert r["error"]["code"] == -32602


def test_tools_call_requires_user():
    r = rpc(consumer_mcp_endpoint, "tools/call", {"name": "get_started", "arguments": {}})
    assert r["error"]["code"] == -32001


# ---- add_ticker ----


def test_add_ticker_refuses_non_us(monkeypatch, mock_store):
    monkeypatch.setattr(consumer_rules, "us_filer_error", lambda t: "US only")
    r = call_tool(consumer_mcp_endpoint, "add_ticker", {"ticker": "ASML"}, user_id="u1")
    assert "US only" in text_of(r)
    mock_store.save_config.assert_not_called()


def test_add_ticker_refuses_eleventh(monkeypatch, mock_store):
    monkeypatch.setattr(consumer_rules, "us_filer_error", lambda t: None)
    mock_store.load_all_configs.return_value = {f"T{i}": {} for i in range(10)}
    r = call_tool(consumer_mcp_endpoint, "add_ticker", {"ticker": "MSFT"}, user_id="u1")
    assert "10" in text_of(r)
    mock_store.save_config.assert_not_called()


def test_add_ticker_saves_for_the_calling_user(monkeypatch, mock_store, mock_base_config):
    monkeypatch.setattr(consumer_rules, "us_filer_error", lambda t: None)
    mock_store.load_all_configs.return_value = {}
    mock_store.load_config.return_value = None
    r = call_tool(consumer_mcp_endpoint, "add_ticker", {"ticker": " msft "}, user_id="user-A")
    args, kwargs = mock_store.save_config.call_args
    assert args[1] == "MSFT" and kwargs["user_id"] == "user-A"
    assert args[2]["category"] == "Uncategorized"
    assert args[2]["dcf_placeholder"] is True
    _, load_kwargs = mock_store.load_all_configs.call_args
    assert load_kwargs["user_id"] == "user-A"
    assert "get_started" in text_of(r)


def test_existing_ticker_not_overwritten(monkeypatch, mock_store):
    monkeypatch.setattr(consumer_rules, "us_filer_error", lambda t: None)
    mock_store.load_all_configs.return_value = {"MSFT": {}}
    mock_store.load_config.return_value = {"company": "Microsoft"}
    r = call_tool(consumer_mcp_endpoint, "add_ticker", {"ticker": "MSFT"}, user_id="u1")
    assert "already" in text_of(r)
    mock_store.save_config.assert_not_called()


def test_add_ticker_build_failure_saves_nothing(monkeypatch, mock_store):
    monkeypatch.setattr(consumer_rules, "us_filer_error", lambda t: None)
    mock_store.load_all_configs.return_value = {}

    def boom(ticker, stock_price=0):
        raise ValueError("No EDGAR revenue for XYZ")

    monkeypatch.setattr(mcp_server.gather_data, "build_base_config", boom)
    r = call_tool(consumer_mcp_endpoint, "add_ticker", {"ticker": "XYZ"}, user_id="u1")
    assert "No EDGAR revenue" in text_of(r)
    mock_store.save_config.assert_not_called()


# ---- get_started / initialize ----


def test_initialize_carries_instructions():
    r = rpc(consumer_mcp_endpoint, "initialize", {})
    assert "get_analysis_method" in r["result"]["instructions"]
    assert r["result"]["instructions"] == GET_STARTED_TEXT
    assert r["result"]["serverInfo"]["name"] == "moatpicker-mcp"


def test_get_started_returns_the_instructions():
    r = call_tool(consumer_mcp_endpoint, "get_started", {}, user_id="u1")
    assert text_of(r) == GET_STARTED_TEXT


def test_get_started_points_to_the_method():
    assert "get_analysis_method" in GET_STARTED_TEXT
    assert "update_fundamentals" in GET_STARTED_TEXT
    assert len(GET_STARTED_TEXT.split()) <= 260


# ---- get_analysis_method ----


def test_get_analysis_method_returns_the_method():
    r = call_tool(consumer_mcp_endpoint, "get_analysis_method", {}, user_id="u1")
    assert text_of(r) == ANALYSIS_METHOD_TEXT


def test_method_names_the_steps_in_order():
    order = ["add_ticker", "get_prescan_prompts", "save_prescan_section", "set_robustness",
             "get_fundamentals", "save_to_watchlist", "update_dcf_scenario_adjustments",
             "set_premortem", "calculate_multi_lens_valuation", "calculate_valuation(config)",
             '"DCF Rationale"', "set_category"]
    positions = []
    start = 0
    for name in order:
        start = ANALYSIS_METHOD_TEXT.index(name, start)
        positions.append(start)
    assert positions == sorted(positions)


def test_method_only_calls_moatpicker_tools():
    import re

    called = set(re.findall(r"`([a-z_]+)\(", ANALYSIS_METHOD_TEXT))
    assert called, "method should name tool calls like `add_ticker(ticker)`"
    assert called <= set(CONSUMER_TOOL_NAMES), called - set(CONSUMER_TOOL_NAMES)


@pytest.mark.parametrize("word", ["Equibles", "aspirant", "add_reminder", "promote", "real basis"])
def test_method_has_no_lazytheta_only_parts(word):
    assert word.lower() not in ANALYSIS_METHOD_TEXT.lower()


@pytest.mark.parametrize("rule", ["9% hurdle", "nominal", "margin of safety 20%",
                                  "Never estimate", "**Wide**", "**Narrow**",
                                  "**None**", "Base-rate checks", "balance_review",
                                  "Do not use other connectors"])
def test_method_keeps_the_lazytheta_rules(rule):
    assert rule in ANALYSIS_METHOD_TEXT


# ---- doorgeefluik naar de impls ----


def test_prompts_use_shared_library(monkeypatch):
    seen = {}
    monkeypatch.setattr(mcp_server, "_get_prescan_prompts_impl",
                        lambda t, user_id=None, shared_library=False:
                        seen.update(s=shared_library, u=user_id) or [])
    call_tool(consumer_mcp_endpoint, "get_prescan_prompts", {"ticker": "MSFT"}, user_id="u1")
    assert seen["s"] is True
    assert seen["u"] == "u1"


def test_shared_tool_passes_calling_user(monkeypatch):
    seen = {}
    monkeypatch.setattr(mcp_server, "_get_config_impl",
                        lambda t, user_id=None: seen.update(t=t, u=user_id) or {})
    call_tool(consumer_mcp_endpoint, "get_config", {"ticker": "MSFT"}, user_id="user-B")
    assert seen == {"t": "MSFT", "u": "user-B"}


# ---- save_to_watchlist mag de toevoegregels niet omzeilen ----


def test_save_to_watchlist_refuses_ticker_not_on_list(monkeypatch, mock_store):
    called = []
    monkeypatch.setattr(mcp_server, "_save_to_watchlist_impl",
                        lambda **kw: called.append(kw) or "saved")
    mock_store.load_config.return_value = None
    r = call_tool(consumer_mcp_endpoint, "save_to_watchlist",
                  {"ticker": " asml ", "config": {"x": 1}}, user_id="u1")
    assert "add_ticker" in text_of(r)
    assert "ASML" in text_of(r)
    mock_store.save_config.assert_not_called()
    assert called == []
    args, kwargs = mock_store.load_config.call_args
    assert args[1] == "ASML" and kwargs["user_id"] == "u1"


def test_save_to_watchlist_delegates_for_ticker_on_list(monkeypatch, mock_store):
    called = []
    monkeypatch.setattr(mcp_server, "_save_to_watchlist_impl",
                        lambda **kw: called.append(kw) or "saved")
    mock_store.load_config.return_value = {"company": "Microsoft"}
    r = call_tool(consumer_mcp_endpoint, "save_to_watchlist",
                  {"ticker": "msft", "config": {"x": 1}}, user_id="user-C")
    assert text_of(r) == "saved"
    assert called == [{"ticker": "MSFT", "cfg": {"x": 1}, "user_id": "user-C"}]


def test_consumer_descriptions_have_no_lazytheta_aspirant_text():
    tools = {t["name"]: t for t in CONSUMER_TOOLS}
    for name in ("set_category", "save_to_watchlist"):
        assert "aspirant" not in tools[name]["description"].lower()
    assert "add_ticker" in tools["save_to_watchlist"]["description"]
    import mcp_handler
    shared = {t["name"]: t for t in mcp_handler.TOOLS}
    assert shared["set_category"]["description"] != tools["set_category"]["description"]
