"""Moatpicker-MCP: de slanke stockpicking-toolset van de consumentenversie.

Hergebruikt de tooldefinities en handlers van LazyTheta's mcp_handler (in de
Docker-image staat die naast dit bestand), maar biedt alleen
CONSUMER_TOOL_NAMES aan, elk met de annotaties die OpenAI eist. Drie tools
zijn nieuw: add_ticker (US-filers, max. TICKER_LIMIT), get_started (gaat ook
als `instructions` mee in initialize) en get_analysis_method (de vaste
analysemethode uit analysis_method.md). Elke
andere toolnaam is voor deze service onbekend (-32602).
"""

from __future__ import annotations

import copy
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import consumer_rules
import mcp_handler
import mcp_server

SERVER_NAME = "moatpicker-mcp"

CONSUMER_TOOL_NAMES: tuple[str, ...] = (
    "get_started", "get_analysis_method", "add_ticker", "get_watchlist", "get_config", "get_fundamentals",
    "update_fundamentals", "get_prescan_prompts", "get_prescan_sections",
    "save_prescan_section", "tickers_missing_section", "build_dcf_config",
    "save_to_watchlist", "update_valuation_inputs", "update_dcf_scenario_adjustments",
    "update_lens_weights", "refresh_peer_multiples", "calculate_valuation",
    "calculate_multi_lens_valuation", "set_category", "set_premortem", "set_robustness",
)

# Alleen lezen: get_* plus deze twee.
_READ_ONLY = frozenset({"tickers_missing_section", "calculate_valuation"})
# Halen EDGAR-data of koersen op.
_OPEN_WORLD = frozenset({"add_ticker", "get_fundamentals", "refresh_peer_multiples",
                         "calculate_multi_lens_valuation", "get_watchlist"})


def _annotations(name: str) -> dict:
    return {
        "readOnlyHint": name.startswith("get_") or name in _READ_ONLY,
        "destructiveHint": False,
        "openWorldHint": name in _OPEN_WORLD,
    }


GET_STARTED_TEXT = """\
Moatpicker is the user's own stock analysis list: US companies that file 10-Ks \
with the SEC only, at most 10 tickers per user. You (the AI) do the analysis \
with these tools; the user reads the results in the Moatpicker app.

Before analysing any company, call get_analysis_method and follow it exactly: \
it is the fixed method (pre-scan, DCF anchors and fades, robustness, \
pre-mortem, valuation, rationale) every Moatpicker analysis uses.

Rules:
- Never invent numbers. If a figure is not in the tools' output or a source \
you can name, say it is unknown.
- Use update_fundamentals only when the EDGAR data is clearly wrong or \
missing, and say what you changed.
- When a tool refuses (non-US company, list full, ticker already there), \
tell the user plainly what happened."""

ANALYSIS_METHOD_TEXT = (
    Path(__file__).with_name("analysis_method.md").read_text(encoding="utf-8"))


# ---- nieuwe tools ----


async def _tool_get_started(user_id: str, args: dict) -> Any:
    return GET_STARTED_TEXT


async def _tool_get_analysis_method(user_id: str, args: dict) -> Any:
    return ANALYSIS_METHOD_TEXT


async def _tool_add_ticker(user_id: str, args: dict) -> Any:
    ticker = str(args["ticker"]).strip().upper()
    if not ticker:
        return "Please give a ticker symbol, for example MSFT."

    error = consumer_rules.us_filer_error(ticker)
    if error:
        return error

    client = mcp_server.get_supabase_client()
    store = mcp_server.config_store
    existing = list(store.load_all_configs(client, user_id=user_id,
                                           include_ai_notes=False) or {})
    if ticker in {t.upper() for t in existing}:
        return (f"{ticker} is already on your list; nothing was changed. "
                "Call get_started for the analysis steps.")

    error = consumer_rules.limit_error(existing, ticker)
    if error:
        return error

    try:
        cfg = mcp_server.gather_data.build_base_config(ticker)
    except ValueError as e:
        return str(e)
    cfg.update({"category": "Uncategorized", "dcf_placeholder": True})
    store.save_config(client, ticker, cfg, user_id=user_id)
    return (f"Added {ticker} to your list. The analysis is not done yet: "
            "call get_started for the analysis steps and follow them, "
            "starting with get_fundamentals.")


# ---- afwijkende handlers voor gedeelde tools ----


async def _tool_get_prescan_prompts(user_id: str, args: dict) -> Any:
    # Consumenten krijgen altijd de gedeelde bibliotheek, nooit eigen prompts.
    return mcp_server._get_prescan_prompts_impl(
        args["ticker"], user_id=user_id, shared_library=True)


async def _tool_save_to_watchlist(user_id: str, args: dict) -> Any:
    # LazyTheta's save_to_watchlist maakt een rij aan voor een onbekende
    # ticker; hier zou dat de US-only- en 10-tickerregel omzeilen. Nieuwe
    # tickers gaan uitsluitend via add_ticker.
    ticker = str(args["ticker"]).strip().upper()
    client = mcp_server.get_supabase_client()
    if mcp_server.config_store.load_config(client, ticker, user_id=user_id) is None:
        return f"{ticker} is not on your list; use add_ticker first."
    return await mcp_handler.TOOL_HANDLERS["save_to_watchlist"](
        user_id, {**args, "ticker": ticker})


_NEW_TOOLS: dict[str, dict] = {
    "get_started": {
        "name": "get_started",
        "description": (
            "Start here. Explains what Moatpicker is (US companies only, at most "
            "10 tickers) and the order in which to analyse a company with the "
            "other tools."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    "get_analysis_method": {
        "name": "get_analysis_method",
        "description": (
            "The fixed Moatpicker analysis method: pre-scan order, sources, DCF "
            "growth and margin rules by moat verdict, reinvestment and balance "
            "checks, robustness, pre-mortem, valuation and the rationale format. "
            "Read it before analysing a company and follow it exactly."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    "add_ticker": {
        "name": "add_ticker",
        "description": (
            "Add a US company (SEC 10-K filer) to the user's list by ticker and "
            "load its SEC facts. Refuses non-US companies, a full list (max 10) "
            "and tickers already on the list; never overwrites."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"ticker": {"type": "string", "description": "e.g. MSFT"}},
            "required": ["ticker"],
        },
    },
}

_OVERRIDE_HANDLERS: dict[str, Callable[[str, dict], Awaitable[Any]]] = {
    "get_started": _tool_get_started,
    "get_analysis_method": _tool_get_analysis_method,
    "add_ticker": _tool_add_ticker,
    "get_prescan_prompts": _tool_get_prescan_prompts,
    "save_to_watchlist": _tool_save_to_watchlist,
}


_DESCRIPTION_OVERRIDES: dict[str, str] = {
    "set_category": (
        "Move a company already on the user's list to a category. Accepted "
        "categories: Yes, Maybe, Watch Later, No, Uncategorized. Use it to file "
        "the company under the category that fits your conclusion after the "
        "valuation."
    ),
    "save_to_watchlist": (
        "Save or merge a DCF config (revenue growth, operating margin and other "
        "inputs) for a ticker that is already on the user's list; fields you "
        "leave out keep their current value. A new ticker must be added with "
        "add_ticker first."
    ),
}


def _build_tools() -> list[dict]:
    shared = {t["name"]: t for t in mcp_handler.TOOLS}
    tools = []
    for name in CONSUMER_TOOL_NAMES:
        # Diepe kopie: de gedeelde TOOLS-lijst van LazyTheta blijft onaangeroerd.
        tool = copy.deepcopy(_NEW_TOOLS.get(name) or shared[name])
        tool["annotations"] = _annotations(name)
        if name in _DESCRIPTION_OVERRIDES:
            tool["description"] = _DESCRIPTION_OVERRIDES[name]
        tools.append(tool)
    return tools


CONSUMER_TOOLS: list[dict] = _build_tools()

CONSUMER_HANDLERS: dict[str, Callable[[str, dict], Awaitable[Any]]] = {
    name: _OVERRIDE_HANDLERS.get(name) or mcp_handler.TOOL_HANDLERS[name]
    for name in CONSUMER_TOOL_NAMES
}

consumer_mcp_endpoint = mcp_handler.make_mcp_endpoint(
    CONSUMER_TOOLS, CONSUMER_HANDLERS, SERVER_NAME, instructions=GET_STARTED_TEXT)
