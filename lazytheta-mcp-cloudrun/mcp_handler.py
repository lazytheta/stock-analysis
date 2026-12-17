"""Stateless MCP JSON-RPC dispatcher for LazyTheta DCF (multi-user).

Each /mcp request carries a JWT bearer; SmartAuthMiddleware extracts
user_id from the JWT and stashes it in scope["state"]["user_id"]. This
handler reads it from request.scope and passes it to every tool's
_*_impl function.

The 11 tools call into mcp_server.py's _*_impl functions, which were
multi-user-ified in Task 1 to accept an explicit user_id parameter.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

# These imports come from the repo root; the Dockerfile copies them into /app
import mcp_server

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "lazytheta-mcp"
SERVER_VERSION = "1.0.0"

logger = logging.getLogger(__name__)


# ---- Tool implementations ----


async def _tool_build_dcf_config(user_id: str, args: dict) -> Any:
    return mcp_server._build_dcf_config_impl(
        ticker=args["ticker"],
        financial_data=args["financial_data"],
        company_name=args["company_name"],
        sic_code=args.get("sic_code"),
        sic_description=args.get("sic_description", ""),
        margin_of_safety=args.get("margin_of_safety"),
        terminal_growth=args.get("terminal_growth"),
        sector_margin=args.get("sector_margin"),
        consensus=args.get("consensus"),
        valuation_basis=args.get("valuation_basis", "nominal"),
        user_id=user_id,
    )


async def _tool_calculate_valuation(user_id: str, args: dict) -> Any:
    return mcp_server._calculate_valuation_impl(args["config"], user_id=user_id)


async def _tool_calculate_multi_lens_valuation(user_id: str, args: dict) -> Any:
    return mcp_server._calculate_multi_lens_valuation_impl(
        ticker=args["ticker"],
        user_id=user_id,
    )


async def _tool_refresh_all_valuations(user_id: str, args: dict) -> Any:
    return mcp_server._refresh_all_valuations_impl(
        force=args.get("force", False),
        user_id=user_id,
    )


async def _tool_save_to_watchlist(user_id: str, args: dict) -> Any:
    return mcp_server._save_to_watchlist_impl(
        ticker=args["ticker"],
        cfg=args["config"],
        user_id=user_id,
    )


async def _tool_get_config(user_id: str, args: dict) -> Any:
    return mcp_server._get_config_impl(args["ticker"], user_id=user_id)


async def _tool_get_watchlist(user_id: str, args: dict) -> Any:
    return mcp_server._get_watchlist_impl(user_id=user_id)


# ── Trading 212 (read-only) ──
# user_id comes from the JWT, never from the arguments: this server runs with
# the service-role key, so a caller-supplied id would read another user's
# brokerage account.
async def _tool_t212_positions(user_id: str, args: dict) -> Any:
    return mcp_server._t212_positions_impl(user_id=user_id)


async def _tool_t212_balance(user_id: str, args: dict) -> Any:
    return mcp_server._t212_balance_impl(user_id=user_id)


async def _tool_t212_transactions(user_id: str, args: dict) -> Any:
    return mcp_server._t212_transactions_impl(
        ticker=args.get("ticker"),
        start_date=args.get("start_date"),
        end_date=args.get("end_date"),
        user_id=user_id,
    )


async def _tool_update_valuation_inputs(user_id: str, args: dict) -> Any:
    return mcp_server._update_valuation_inputs_impl(
        ticker=args["ticker"],
        fields=args["fields"],
        user_id=user_id,
    )


async def _tool_update_lens_weights(user_id: str, args: dict) -> Any:
    return mcp_server._update_lens_weights_impl(
        ticker=args["ticker"],
        weights=args["weights"],
        user_id=user_id,
    )


async def _tool_update_dcf_scenario_adjustments(user_id: str, args: dict) -> Any:
    return mcp_server._update_dcf_scenario_adjustments_impl(
        ticker=args["ticker"],
        fields=args["fields"],
        user_id=user_id,
    )


async def _tool_get_fundamentals(user_id: str, args: dict) -> Any:
    return mcp_server._get_fundamentals_impl(
        ticker=args["ticker"],
        n_years=args.get("n_years", 10),
        user_id=user_id,
    )


async def _tool_update_fundamentals(user_id: str, args: dict) -> Any:
    return mcp_server._update_fundamentals_impl(
        ticker=args["ticker"],
        overrides=args["overrides"],
        user_id=user_id,
    )


async def _tool_refresh_peer_multiples(user_id: str, args: dict) -> Any:
    return mcp_server._refresh_peer_multiples_impl(
        ticker=args["ticker"],
        user_id=user_id,
    )


async def _tool_get_prescan_prompts(user_id: str, args: dict) -> Any:
    return mcp_server._get_prescan_prompts_impl(args["ticker"], user_id=user_id)


async def _tool_get_prescan_sections(user_id: str, args: dict) -> Any:
    return mcp_server._get_prescan_sections_impl(args["ticker"], user_id=user_id)


async def _tool_save_prescan_section(user_id: str, args: dict) -> Any:
    return mcp_server._save_prescan_section_impl(
        ticker=args["ticker"],
        title=args["title"],
        content=args["content"],
        user_id=user_id,
    )


async def _tool_tickers_missing_section(user_id: str, args: dict) -> Any:
    return mcp_server._tickers_missing_section_impl(
        args["title"], requires=args.get("requires") or "",
        limit=args.get("limit") or 10, user_id=user_id)


async def _tool_tickers_stale_earnings_brief(user_id: str, args: dict) -> Any:
    limit = args.get("limit")
    return mcp_server._tickers_stale_earnings_brief_impl(
        limit=6 if limit is None else limit, user_id=user_id)


async def _tool_set_robustness(user_id: str, args: dict) -> Any:
    return mcp_server._set_robustness_impl(args["ticker"], args["axes"], user_id=user_id)


async def _tool_set_premortem(user_id: str, args: dict) -> Any:
    return mcp_server._set_premortem_impl(
        args["ticker"], current=args.get("current", ""), sell=args.get("sell"),
        add=args.get("add"), ignore=args.get("ignore"), discipline=args.get("discipline"),
        status=args.get("status"), status_note=args.get("status_note", ""),
        action=args.get("action"), log_entry=args.get("log_entry"), user_id=user_id)


async def _tool_add_reminder(user_id: str, args: dict) -> Any:
    return mcp_server._add_reminder_impl(
        args["text"], args["fire_date"], ticker=(args.get("ticker") or None), user_id=user_id)


async def _tool_list_reminders(user_id: str, args: dict) -> Any:
    return mcp_server._list_reminders_impl(user_id=user_id)


async def _tool_delete_reminder(user_id: str, args: dict) -> Any:
    return mcp_server._delete_reminder_impl(args["reminder_id"], user_id=user_id)


async def _tool_set_ticker_alert(user_id: str, args: dict) -> Any:
    return mcp_server._set_ticker_alert_impl(args["ticker"], args["enabled"], user_id=user_id)


async def _tool_add_price_alert(user_id: str, args: dict) -> Any:
    return mcp_server._add_price_alert_impl(
        args["ticker"], args["target"], direction=(args.get("direction") or None),
        note=(args.get("note") or None), user_id=user_id)


async def _tool_list_price_alerts(user_id: str, args: dict) -> Any:
    return mcp_server._list_price_alerts_impl(user_id=user_id)


async def _tool_delete_price_alert(user_id: str, args: dict) -> Any:
    return mcp_server._delete_price_alert_impl(args["alert_id"], user_id=user_id)


async def _tool_get_screener_candidates(user_id: str, args: dict) -> Any:
    return mcp_server._get_screener_candidates_impl(args.get("limit", 5), user_id=user_id)


async def _tool_add_aspirant(user_id: str, args: dict) -> Any:
    return mcp_server._add_aspirant_impl(
        args["ticker"], stock_price=args.get("stock_price", 0), user_id=user_id)


async def _tool_add_manual_aspirant(user_id: str, args: dict) -> Any:
    return mcp_server._add_manual_aspirant_impl(
        args["ticker"], args["company_name"], args["reporting_currency"],
        args["listing_currency"], args.get("fiscal_year_end"), args["fundamentals"],
        stock_price=args.get("stock_price", 0), isin=args.get("isin"),
        sector=args.get("sector", ""), user_id=user_id)


async def _tool_promote_aspirant(user_id: str, args: dict) -> Any:
    return mcp_server._promote_aspirant_impl(args["ticker"], user_id=user_id)


async def _tool_set_category(user_id: str, args: dict) -> Any:
    return mcp_server._set_category_impl(args["ticker"], args["category"], user_id=user_id)


# ---- Tool definitions (MCP wire format) ----

TOOLS: list[dict] = [
    {
        "name": "build_dcf_config",
        "description": (
            "Build a complete DCF configuration from SEC financial data. "
            "Wraps gather_data.build_config; assembles sector betas, peer set, "
            "stock price, and base assumptions."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string"},
                "financial_data": {"type": "object"},
                "company_name": {"type": "string"},
                "sic_code": {"type": "string"},
                "sic_description": {"type": "string"},
                "margin_of_safety": {"type": "number"},
                "terminal_growth": {"type": "number"},
                "sector_margin": {"type": "number"},
                "consensus": {"type": "object"},
                "valuation_basis": {"type": "string", "enum": ["nominal", "real"]},
            },
            "required": ["ticker", "financial_data", "company_name"],
        },
    },
    {
        "name": "calculate_valuation",
        "description": (
            "Calculate intrinsic value, WACC, and reverse DCF from a config. "
            "Returns wacc, intrinsic_value, buy_price, enterprise_value, "
            "equity_value, tv_pct, implied_growth, implied_margin."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"config": {"type": "object"}},
            "required": ["config"],
        },
    },
    {
        "name": "calculate_multi_lens_valuation",
        "description": (
            "Run the multi-lens fair value (DCF + Peers + Historical "
            "+ Reverse DCF) for a watchlist ticker. Auto-fetches market inputs "
            "and peer multiples first. Stores summary back."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string"},
            },
            "required": ["ticker"],
        },
    },
    {
        "name": "refresh_all_valuations",
        "description": (
            "Recompute multi-lens fair value across all watchlist tickers in "
            "parallel. force=True ignores the 7-day staleness check."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"force": {"type": "boolean", "default": False}},
            "required": [],
        },
    },
    {
        "name": "save_to_watchlist",
        "description": (
            "Upsert a complete DCF config into the user's watchlist. Two fields "
            "are validated because both silently move the discount rate. "
            "'equity_market_value' ($M) must be present and positive — it "
            "anchors the CAPM rate (D/E relevering + WACC weights); without it "
            "the rate follows the day's price. 'sector_betas' is a list of "
            "[name, unlevered_beta, revenue_weight] where beta_u = sum(beta x "
            "weight), so the weights must sum to 1.0 and a single sector takes "
            "weight 1.0 — never repeat the beta in the weight slot, that squares "
            "it. A config failing either check is refused, not stored."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string"},
                "config": {"type": "object"},
            },
            "required": ["ticker", "config"],
        },
    },
    {
        "name": "get_config",
        "description": "Read an existing DCF config by ticker.",
        "inputSchema": {
            "type": "object",
            "properties": {"ticker": {"type": "string"}},
            "required": ["ticker"],
        },
    },
    {
        "name": "get_watchlist",
        "description": (
            "List all watchlist tickers with enriched metadata: fv_low/mid/high, "
            "buy_price, current_vs_mid, lens_count, verdict, phase."
        ),
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "update_valuation_inputs",
        "description": (
            "Override one or more valuation_inputs fields for a watchlist "
            "ticker. Valid keys per lens: Historical "
            "(historical_fwd_pe, historical_trailing_pe, "
            "historical_ev_ebitda, forward_eps, ttm_eps, ttm_ebitda); "
            "Multiples (forward_eps, ttm_ebitda). Any other key is silently "
            "stored but ignored by every lens. Each updated field is removed "
            "from _auto_filled so the override survives the next yfinance "
            "refresh."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string"},
                "fields": {
                    "type": "object",
                    "description": "Dict of valuation_inputs keys to set",
                },
            },
            "required": ["ticker", "fields"],
        },
    },
    {
        "name": "update_lens_weights",
        "description": (
            "Override one or more lens weights for a watchlist ticker. "
            "Valid keys: dcf, multiples, historical, reverse_dcf "
            "(the dividend lens was removed; 'dividend' is rejected). "
            "Specified keys merge into cfg.lens_weights; unspecified "
            "keys retain their value (or fall back to DEFAULT_LENS_WEIGHTS). "
            "Orchestrator renormalizes active weights to 1.0 at compute "
            "time, so partial overrides like {dcf: 0.6} work. Empty dict "
            "resets to defaults."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string"},
                "weights": {
                    "type": "object",
                    "description": (
                        "Dict mapping lens keys (dcf, multiples, historical, "
                        "reverse_dcf) to non-negative floats"
                    ),
                },
            },
            "required": ["ticker", "weights"],
        },
    },
    {
        "name": "update_dcf_scenario_adjustments",
        "description": (
            "Adjust the DCF bear/bull scenario adjustments that drive the "
            "DCF lens's fv_low/fv_high range (4x4 grid, min/max). "
            "Valid keys: bear_growth_adj, bull_growth_adj (pp added to revenue "
            "growth, defaults -0.04/+0.02) and bear_margin_rel, bull_margin_rel "
            "(fraction of the op margin, defaults -0.10/+0.10). Bear keys are "
            "usually negative, bull keys positive. Call calculate_multi_lens_valuation "
            "afterwards to see the new range."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string"},
                "fields": {
                    "type": "object",
                    "description": (
                        "Dict with any of: bear_growth_adj, bull_growth_adj, "
                        "bear_margin_rel, bull_margin_rel — all floats"
                    ),
                },
            },
            "required": ["ticker", "fields"],
        },
    },
    {
        "name": "get_fundamentals",
        "description": (
            "Return per-year EDGAR fundamentals (revenue, OI, FCF, debt, "
            "leases, pension, etc.) for a watchlist ticker, with any stored "
            "per-year overrides applied. Includes a 'headline' object with "
            "computed metrics: avg_roce_pct (ROE-fallback for float "
            "businesses with avg CE/TA < 25%), current_fcf_yield_pct, "
            "current_ebit_ev_pct, latest_adjusted_net_debt_m (incl. leases "
            "+ pension, Moody's/S&P style), latest_net_debt_ebitda, and "
            "capital_engine: ROIIC (capital lagged one year, 5y window or "
            "3y fallback), reinvestment rate (window + latest year), implied "
            "vs actual NOPAT growth, the window tax rate, a 4-window ROIIC "
            "trend and flags (small_delta_capital, negative_delta, "
            "external_funding, growth_mismatch, lag_hides_recent_capex); null "
            "under 5 years of data. incremental_roic_pct = that lagged ROIIC; "
            "the old unlagged 3-delta figure is incremental_roic_unlagged_pct. "
            "Read-only — call update_fundamentals to correct values."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string"},
                "n_years": {"type": "integer", "minimum": 1, "default": 10},
            },
            "required": ["ticker"],
        },
    },
    {
        "name": "update_fundamentals",
        "description": (
            "Set per-year overrides for component fundamentals fields when "
            "EDGAR XBRL tagging is broken (e.g. MCD operating leases "
            "post-FY2023). Merge-by-field-year semantics: existing "
            "overrides for other (field, year) pairs stay intact. Pass "
            "null as value to remove that specific override (reverts to "
            "EDGAR value). Allowed component fields only — derived metrics "
            "(fcf, ebitda) are recomputed automatically. Allowed: "
            "revenue, operating_income, net_income, cost_of_revenue, "
            "tax_provision, pretax_income, total_equity, total_debt, "
            "cash, shares, capex, cfo, total_assets, current_liabilities, "
            "goodwill, intangibles, ppe, da, gross_profit, eps, "
            "dividends_per_share, short_term_debt, "
            "operating_lease_liabilities, finance_lease_liabilities, "
            "pension_liabilities, short_term_investments, "
            "long_term_investments, and -- for filers without an EDGAR "
            "cash-flow statement -- dividends_paid, stock_buybacks, "
            "stock_issuance, debt_repayment, debt_issuance (positive $M in "
            "the reporting currency; they feed the Capital Return tab). "
            "capex is negative (an outflow)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string"},
                "overrides": {
                    "type": "object",
                    "description": (
                        "Shape: {field_name: {year_int: number_or_null}}. "
                        "Example: {'operating_lease_liabilities': "
                        "{2024: 12500, 2025: 12800}}"
                    ),
                },
            },
            "required": ["ticker", "overrides"],
        },
    },
    {
        "name": "refresh_peer_multiples",
        "description": (
            "Recompute trailing P/E and EV/EBIT for a watchlist ticker's peer "
            "set — and the ticker's own ttm_eps/ttm_ebit — from EDGAR filings "
            "+ current price, and save them into the config. No external "
            "multiples provider and no rate limit; safe to re-run any time to "
            "refresh. Peers that are foreign filers or lack computable earnings "
            "are left out of the trailing anchors. Returns per-peer "
            "trailing_pe/ev_ebit (null where not computable)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"ticker": {"type": "string"}},
            "required": ["ticker"],
        },
    },
    {
        "name": "get_prescan_prompts",
        "description": (
            "Return the user's prescan prompt library with placeholders "
            "({ticker}, {company}, {prior:Section}) substituted from the "
            "current ai_notes."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"ticker": {"type": "string"}},
            "required": ["ticker"],
        },
    },
    {
        "name": "get_prescan_sections",
        "description": "Current ai_notes content per prescan section.",
        "inputSchema": {
            "type": "object",
            "properties": {"ticker": {"type": "string"}},
            "required": ["ticker"],
        },
    },
    {
        "name": "save_prescan_section",
        "description": (
            "Write one prescan section to ai_notes. Other sections preserved."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string"},
                "title": {"type": "string"},
                "content": {"type": "string"},
            },
            "required": ["ticker", "title", "content"],
        },
    },
    {
        "name": "tickers_missing_section",
        "description": (
            "Watchlist tickers lacking a pre-scan section (optionally "
            "requiring another), for backfills."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "requires": {"type": "string"},
                "limit": {"type": "integer"},
            },
            "required": ["title"],
        },
    },
    {
        "name": "tickers_stale_earnings_brief",
        "description": (
            "Watchlist tickers whose Earnings Brief is missing or older than "
            "the newest reported quarter (earnings_history), for the routine."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer"},
            },
        },
    },
    {
        "name": "set_robustness",
        "description": (
            "Set the 4 qualitative robustness axes (customers, barriers, "
            "management, industry) for a ticker; ROCE/net-debt + verdict "
            "are computed server-side."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string"},
                "axes": {"type": "object"},
            },
            "required": ["ticker", "axes"],
        },
    },
    {
        "name": "set_premortem",
        "description": (
            "Set the pre-mortem shown on the ticker page's own Pre-mortem tab "
            "(cfg['premortem']). Write in English and short; the server refuses "
            "anything over the limits. Replaces everything except the dated log, "
            "which log_entry extends (newest first) -- use it for results, news "
            "or a changed view instead of rewriting a paragraph. Fields: status "
            "(intact|cracks|broken) + status_note (<=200), action "
            "(hold|add|trim|sell|wait), sell/add triggers as objects {label<=40, "
            "when<=160 (one checkable condition), detail<=600 optional, state "
            "watch|near|triggered, date}, ignore (signals that are NOT a reason, "
            "<=160 each), discipline (<=8 rules, <=160 each). Do not put the "
            "position in here: the page shows it live from the brokers. Read "
            "back via get_config."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string"},
                "status": {"type": "string", "enum": ["intact", "cracks", "broken"]},
                "status_note": {"type": "string"},
                "action": {"type": "string", "enum": ["hold", "add", "trim", "sell", "wait"]},
                "sell": {"type": "array", "items": {"type": "object", "properties": {
                    "label": {"type": "string", "description": "<=40 chars"},
                    "when": {"type": "string", "description": "<=160 chars, one checkable condition"},
                    "detail": {"type": "string", "description": "optional, <=600 chars"},
                    "state": {"type": "string", "enum": ["watch", "near", "triggered"]},
                    "date": {"type": "string", "description": "YYYY-MM-DD when it fired"}},
                    "required": ["when"]}},
                "add": {"type": "array", "items": {"type": "object", "properties": {
                    "label": {"type": "string", "description": "<=40 chars"},
                    "when": {"type": "string", "description": "<=160 chars, one checkable condition"},
                    "detail": {"type": "string", "description": "optional, <=600 chars"},
                    "state": {"type": "string", "enum": ["watch", "near", "triggered"]},
                    "date": {"type": "string", "description": "YYYY-MM-DD when it fired"}},
                    "required": ["when"]}},
                "ignore": {"type": "array", "items": {"type": "string"}},
                "discipline": {"type": "array", "items": {"type": "string"}},
                "log_entry": {"type": "string", "description": "one dated update, <=280 chars"},
                "current": {"type": "string", "description": "legacy; leave empty"},
            },
            "required": ["ticker"],
        },
    },
    {
        "name": "add_reminder",
        "description": (
            "Schedule a custom reminder; fires on the date via Telegram (if linked) "
            "+ the in-app notifications feed. fire_date is 'YYYY-MM-DD'; ticker is "
            "optional."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "fire_date": {"type": "string"},
                "ticker": {"type": "string"},
            },
            "required": ["text", "fire_date"],
        },
    },
    {
        "name": "list_reminders",
        "description": "List the user's pending custom reminders (id, fire_date, text, ticker).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "delete_reminder",
        "description": "Delete a pending custom reminder by its id (from list_reminders).",
        "inputSchema": {
            "type": "object",
            "properties": {"reminder_id": {"type": "string"}},
            "required": ["reminder_id"],
        },
    },
    {
        "name": "set_ticker_alert",
        "description": (
            "Turn buy-price + earnings alerts on/off for a watchlist ticker (per-ticker "
            "opt-in; alerts only fire for 'Yes'-category tickers)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string"},
                "enabled": {"type": "boolean"},
            },
            "required": ["ticker", "enabled"],
        },
    },
    {
        "name": "add_price_alert",
        "description": (
            "Set a one-shot price-target alert (standalone — NOT the buy-price auto "
            "alert). Fires once via Telegram + in-app when the price crosses the "
            "target. direction is 'above' or 'below'; if omitted it's inferred from "
            "the last known price."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string"},
                "target": {"type": "number"},
                "direction": {"type": "string", "enum": ["above", "below"]},
                "note": {"type": "string"},
            },
            "required": ["ticker", "target"],
        },
    },
    {
        "name": "list_price_alerts",
        "description": "List the user's active price-target alerts (id, ticker, direction, target).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "delete_price_alert",
        "description": "Delete a price-target alert by its id (from list_price_alerts).",
        "inputSchema": {
            "type": "object",
            "properties": {"alert_id": {"type": "string"}},
            "required": ["alert_id"],
        },
    },
    {
        "name": "t212_positions",
        "description": (
            "Open Trading 212 positions. Read-only; requires a Trading 212 API "
            "key connected in Lazy Theta. Two different returns per position — "
            "use the one the question is about. 'What did the stock do?' -> "
            "price_return_pct: the share price change since the average "
            "purchase price, in the currency the share trades in (no currency "
            "effect). 'What did I earn in euros?' -> pl_account_ccy and "
            "total_return_pct_account_ccy: Trading 212's own profit/loss in "
            "account_currency, including the currency effect; these match the "
            "Trading 212 app. fx_pl_account_ccy is the part of pl_account_ccy "
            "caused by exchange-rate moves (null when the share trades in the "
            "account currency). The other fields are in USD: shares, "
            "cost_per_share (average price paid), price, market_value and "
            "unrealized_pl (market_value - shares x cost_per_share, at today's "
            "rate); instrument_currency is the share's trading currency."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "t212_balance",
        "description": (
            "Trading 212 account value and free cash, converted to USD, with "
            "the account's own currency and the FX rate applied so the figures "
            "can be checked against the broker's own screen."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "t212_transactions",
        "description": (
            "Trading 212 fill history, oldest first: ticker, date, buy/sell, "
            "quantity, price and net value. Optionally narrowed to one ticker "
            "or a date window. Prices converted to USD."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string",
                           "description": "Only this ticker, e.g. RDDT"},
                "start_date": {"type": "string",
                               "description": "YYYY-MM-DD, inclusive"},
                "end_date": {"type": "string",
                             "description": "YYYY-MM-DD, inclusive"},
            },
        },
    },
    {
        "name": "get_screener_candidates",
        "description": ("Names for the nightly Aspirant run. First source=\"requested\": "
                        "Aspirants added by hand that were never researched (no Moat "
                        "Analysis, placeholder DCF), "
                        "oldest first (already listed; do not call add_aspirant again). "
                        "Then source=\"screener\": names passing the latest Screener run "
                        "that are not on the watchlist yet, highest average ROCE first."),
        "inputSchema": {"type": "object",
                        "properties": {"limit": {"type": "integer"}}},
    },
    {
        "name": "add_aspirant",
        "description": ("Add a NEW name in category Aspirant with a facts-only base "
                        "config marked dcf_placeholder. Refuses an existing ticker; "
                        "never overwrites. stock_price is optional; the server "
                        "fetches it when omitted. A name added this way is queued: "
                        "the nightly Aspirant run researches it before any Screener name."),
        "inputSchema": {"type": "object",
                        "properties": {"ticker": {"type": "string"},
                                       "stock_price": {"type": "number"}},
                        "required": ["ticker"]},
    },
    {
        "name": "add_manual_aspirant",
        "description": (
            "Add a NEW Aspirant for a company WITHOUT SEC filings (e.g. 3064.T "
            "MonotaRO, EL.PA EssilorLuxottica, RMV.L Rightmove). No EDGAR lookup: "
            "fundamentals come from you, in the update_fundamentals schema "
            "{field: {year: value}} with the same fields, amounts in "
            "reporting_currency (millions; shares as a raw count), at least 10 years "
            "of revenue and a share count for the latest year. total_debt = long-term "
            "borrowings, short_term_debt = the current part. Everything (ROCE, DCF, "
            "fair values, buy price, the shown price) is in reporting_currency; only "
            "the quote is converted. listing_currency is the currency the line trades "
            "in: GBX for London pence. stock_price is optional, in listing_currency "
            "(pence for London); without it the server fetches it. The nightly "
            "Aspirant run picks it up like any requested name and never overwrites "
            "the hand-entered numbers; correct or extend them later with "
            "update_fundamentals. Refuses an existing ticker."),
        "inputSchema": {"type": "object",
                        "properties": {
                            "ticker": {"type": "string", "description": "Yahoo-style, e.g. 3064.T, RMV.L"},
                            "company_name": {"type": "string"},
                            "reporting_currency": {"type": "string", "description": "e.g. JPY, GBP, EUR"},
                            "listing_currency": {"type": "string", "description": "e.g. JPY, GBX, EUR"},
                            "fiscal_year_end": {"type": "string", "description": "e.g. 12-31 or 03-31"},
                            "fundamentals": {"type": "object"},
                            "stock_price": {"type": "number"},
                            "isin": {"type": "string"},
                            "sector": {"type": "string", "description": "Damodaran sector name for the beta, e.g. Retail (Distributors)"}},
                        "required": ["ticker", "company_name", "reporting_currency",
                                     "listing_currency", "fundamentals"]},
    },
    {
        "name": "promote_aspirant",
        "description": ("Aspirant -> Uncategorized. Refused unless the Moat verdict is "
                        "Wide and the DCF is filled in with a valuation_summary."),
        "inputSchema": {"type": "object",
                        "properties": {"ticker": {"type": "string"}},
                        "required": ["ticker"]},
    },
    {
        "name": "set_category",
        "description": ("Set a watchlist category: Yes, Maybe, Watch Later, No or "
                        "Uncategorized. 'No' rejects an Aspirant. An Aspirant may only "
                        "leave that category via promote_aspirant or 'No' here; any "
                        "other target is refused. 'Aspirant' itself is only set by "
                        "add_aspirant, not this tool."),
        "inputSchema": {"type": "object",
                        "properties": {"ticker": {"type": "string"},
                                       "category": {"type": "string"}},
                        "required": ["ticker", "category"]},
    },
]


TOOL_HANDLERS: dict[str, Callable[[str, dict], Awaitable[Any]]] = {
    "build_dcf_config": _tool_build_dcf_config,
    "calculate_valuation": _tool_calculate_valuation,
    "calculate_multi_lens_valuation": _tool_calculate_multi_lens_valuation,
    "refresh_all_valuations": _tool_refresh_all_valuations,
    "save_to_watchlist": _tool_save_to_watchlist,
    "get_config": _tool_get_config,
    "get_watchlist": _tool_get_watchlist,
    "t212_positions": _tool_t212_positions,
    "t212_balance": _tool_t212_balance,
    "t212_transactions": _tool_t212_transactions,
    "update_valuation_inputs": _tool_update_valuation_inputs,
    "update_lens_weights": _tool_update_lens_weights,
    "update_dcf_scenario_adjustments": _tool_update_dcf_scenario_adjustments,
    "get_fundamentals": _tool_get_fundamentals,
    "update_fundamentals": _tool_update_fundamentals,
    "refresh_peer_multiples": _tool_refresh_peer_multiples,
    "get_prescan_prompts": _tool_get_prescan_prompts,
    "get_prescan_sections": _tool_get_prescan_sections,
    "save_prescan_section": _tool_save_prescan_section,
    "tickers_missing_section": _tool_tickers_missing_section,
    "tickers_stale_earnings_brief": _tool_tickers_stale_earnings_brief,
    "set_robustness": _tool_set_robustness,
    "set_premortem": _tool_set_premortem,
    "add_reminder": _tool_add_reminder,
    "list_reminders": _tool_list_reminders,
    "delete_reminder": _tool_delete_reminder,
    "set_ticker_alert": _tool_set_ticker_alert,
    "add_price_alert": _tool_add_price_alert,
    "list_price_alerts": _tool_list_price_alerts,
    "delete_price_alert": _tool_delete_price_alert,
    "get_screener_candidates": _tool_get_screener_candidates,
    "add_aspirant": _tool_add_aspirant,
    "add_manual_aspirant": _tool_add_manual_aspirant,
    "promote_aspirant": _tool_promote_aspirant,
    "set_category": _tool_set_category,
}


# ---- JSON-RPC dispatch ----


def _make_handle_one(
    tools: list[dict],
    handlers: dict[str, Callable[[str, dict], Awaitable[Any]]],
    server_name: str,
    instructions: str | None = None,
) -> Callable[[dict, str | None], Awaitable[dict | None]]:
    """JSON-RPC-afhandeling voor één bericht, gebonden aan een toolset."""

    async def handle_one(message: dict, user_id: str | None) -> dict | None:
        method = message.get("method")
        params = message.get("params") or {}
        request_id = message.get("id")
        is_notification = "id" not in message

        if method == "initialize":
            response = {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "protocolVersion": params.get("protocolVersion", PROTOCOL_VERSION),
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": server_name, "version": SERVER_VERSION},
                },
            }
            if instructions is not None:
                response["result"]["instructions"] = instructions
            return response

        if method in ("notifications/initialized", "notifications/cancelled", "notifications/progress"):
            return None

        if method == "ping":
            return {"jsonrpc": "2.0", "id": request_id, "result": {}}

        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": request_id, "result": {"tools": tools}}

        if method == "tools/call":
            if not user_id:
                return {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32001, "message": "Authenticated user required"},
                }
            tool_name = params.get("name")
            arguments = params.get("arguments") or {}
            handler = handlers.get(tool_name)
            if handler is None:
                return {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32602, "message": f"Unknown tool: {tool_name}"},
                }
            try:
                result = await handler(user_id, arguments)
            except (KeyError, ValueError) as e:
                return {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {
                        "content": [{"type": "text", "text": f"Error: {e}"}],
                        "isError": True,
                    },
                }
            except Exception as e:
                logger.exception("Tool %s failed", tool_name)
                return {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {
                        "content": [{"type": "text", "text": f"Internal error: {e}"}],
                        "isError": True,
                    },
                }

            # Tool impls return JSON strings; we wrap as text content.
            text = result if isinstance(result, str) else json.dumps(result, default=str)
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "content": [{"type": "text", "text": text}],
                    "isError": False,
                },
            }

        if is_notification:
            return None
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }

    return handle_one


_handle_one = _make_handle_one(TOOLS, TOOL_HANDLERS, SERVER_NAME)


def make_mcp_endpoint(
    tools: list[dict],
    handlers: dict[str, Callable[[str, dict], Awaitable[Any]]],
    server_name: str,
    instructions: str | None = None,
) -> Callable[[Request], Awaitable[Response]]:
    """Starlette-endpoint voor /mcp met deze toolset.

    De user_id komt altijd uit scope["state"] (gezet door de auth-middleware)
    en gaat mee naar elke handler. Met `instructions` krijgt de
    initialize-response een "instructions"-veld; zonder blijft die exact gelijk.
    """
    handle_one = _make_handle_one(tools, handlers, server_name, instructions)

    async def mcp_endpoint(request: Request) -> Response:
        try:
            if request.method == "GET":
                return JSONResponse(
                    {"jsonrpc": "2.0", "id": None,
                     "error": {"code": -32600, "message": "GET not supported"}},
                    status_code=405,
                )
            if request.method == "DELETE":
                return Response(status_code=200)

            try:
                body = await request.json()
            except Exception:
                return JSONResponse(
                    {"jsonrpc": "2.0", "id": None,
                     "error": {"code": -32700, "message": "Parse error"}},
                    status_code=400,
                )

            user_id = request.scope.get("state", {}).get("user_id")

            if isinstance(body, list):
                responses = []
                for msg in body:
                    r = await handle_one(msg, user_id)
                    if r is not None:
                        responses.append(r)
                if not responses:
                    return Response(status_code=202)
                return JSONResponse(responses)

            if not isinstance(body, dict):
                return JSONResponse(
                    {"jsonrpc": "2.0", "id": None,
                     "error": {"code": -32600, "message": "Invalid request"}},
                    status_code=400,
                )

            response = await handle_one(body, user_id)
            if response is None:
                return Response(status_code=202)
            return JSONResponse(response)
        except Exception:
            logger.exception("mcp_endpoint failed")
            return JSONResponse(
                {"jsonrpc": "2.0", "id": None,
                 "error": {"code": -32603, "message": "Internal server error"}},
                status_code=500,
            )

    return mcp_endpoint


mcp_endpoint = make_mcp_endpoint(TOOLS, TOOL_HANDLERS, SERVER_NAME)
