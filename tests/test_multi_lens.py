"""Tests for multi-lens fair value (Phase 1)."""
from unittest.mock import MagicMock

import pytest


def make_cfg(**overrides):
    cfg = {
        "company": "Test Co",
        "ticker": "TEST",
        "stock_price": 100.0,
        "equity_market_value": 100_000,
        "debt_market_value": 10_000,
        "risk_free_rate": 0.04,
        "erp": 0.05,
        "credit_spread": 0.01,
        "tax_rate": 0.21,
        "sector_betas": [("Sector", 1.0, 1.0)],
        "base_revenue": 50_000,
        "revenue_growth": [0.05] * 5,
        "op_margins": [0.20] * 5,
        "terminal_growth": 0.025,
        "terminal_margin": 0.18,
        "sales_to_capital": 1.5,
        "sbc_pct": 0.02,
        "shares_outstanding": 1_000,
        "margin_of_safety": 0.20,
        "cash_bridge": 5_000,
        "securities": 0,
        "bull_growth_adj": 0.02,
        "bear_growth_adj": -0.04,
        "bull_margin_rel": 0.10,
        "bear_margin_rel": -0.10,
        "peers": [],
    }
    cfg.update(overrides)
    return cfg


def make_peer(**overrides):
    p = {
        "ticker": "PEER1",
        "name": "Peer Co",
        "ev_revenue": 5.0,
        "ev_ebitda": 12.0,
        "pe": 20.0,
        "fwd_pe": 18.0,
        "op_margin": 0.20,
        "rev_growth": 0.05,
        "roic": 0.15,
    }
    p.update(overrides)
    return p


SAMPLE_VALUATION_INPUTS = {
    "forward_eps": 5.0,
    "historical_fwd_pe": 20.0,
    "ttm_ebitda": 12_000.0,
}

from scorecard_utils import parse_scorecard, parse_scorecard_json


# ---------------------------------------------------------------- compute_cost_of_equity

def test_compute_cost_of_equity_capm():
    """CAPM mode: cost of equity = risk_free_rate + levered_beta × erp."""
    import dcf_calculator
    cfg = {
        "discount_mode": "capm",
        "equity_market_value": 1000,
        "debt_market_value": 200,
        "sector_betas": [("Software", 1.10, 1.0)],
        "tax_rate": 0.21,
        "risk_free_rate": 0.04,
        "erp": 0.05,
    }
    # de_ratio = 200/1000 = 0.2
    # lev_beta = 1.10 * (1 + (1 - 0.21) * 0.2) = 1.10 * 1.158 = 1.2738
    # ke = 0.04 + 1.2738 * 0.05 = 0.10369
    ke = dcf_calculator.compute_cost_of_equity(cfg)
    assert ke == pytest.approx(0.10369, abs=1e-4)


def test_compute_cost_of_equity_opportunity_cost_ignores_beta():
    """Opportunity-cost mode (opt-in): ke = rf + ERP, effective β = 1.0.
    The sector beta is present but must not affect the discount rate."""
    import dcf_calculator
    cfg = {
        "discount_mode": "opportunity_cost",
        "equity_market_value": 1000,
        "debt_market_value": 200,
        "sector_betas": [("Software", 1.80, 1.0)],  # deliberately high; must be ignored
        "tax_rate": 0.21,
        "risk_free_rate": 0.0449,
        "erp": 0.0445,
    }
    ke = dcf_calculator.compute_cost_of_equity(cfg)
    assert ke == pytest.approx(0.0449 + 0.0445, abs=1e-9)   # 8.94%
    # A wildly different beta leaves ke unchanged.
    assert dcf_calculator.compute_cost_of_equity(
        {**cfg, "sector_betas": [("X", 0.3, 1.0)]}) == pytest.approx(ke, abs=1e-12)


def test_default_discount_mode_is_the_fixed_hurdle():
    """Portfolio-wide default is a fixed hurdle: a config that omits
    discount_mode discounts at DEFAULT_HURDLE_RATE, not at a levered-beta WACC
    and not at rf + ERP. Third setting of this dial — opportunity_cost from
    2026-07-09, capm from 2026-08-03, fixed hurdle from 2026-08-14."""
    import dcf_calculator
    assert dcf_calculator.DEFAULT_DISCOUNT_MODE == "hurdle"
    cfg = {
        # discount_mode omitted → must default to the hurdle
        "equity_market_value": 1000,
        "debt_market_value": 200,
        "sector_betas": [("Software", 1.80, 1.0)],  # high beta must NOT bite
        "tax_rate": 0.21,
        "risk_free_rate": 0.0449,
        "erp": 0.0445,
        "credit_spread": 0.01,
    }
    assert dcf_calculator.compute_wacc(cfg) == pytest.approx(
        dcf_calculator.DEFAULT_HURDLE_RATE, abs=1e-12)
    assert dcf_calculator.compute_cost_of_equity(cfg) == pytest.approx(
        dcf_calculator.DEFAULT_HURDLE_RATE, abs=1e-12)
    # And it must differ from both rates it replaced.
    for mode in ("capm", "opportunity_cost"):
        assert dcf_calculator.compute_wacc(cfg) != pytest.approx(
            dcf_calculator.compute_wacc({**cfg, "discount_mode": mode}), abs=1e-6)


def test_wacc_opportunity_cost_equals_ke_ignoring_debt():
    """Opportunity-cost mode (opt-in): the discount rate = ke = rf + ERP even
    with debt on the balance sheet — no debt blend, no tax shield. Kept as a
    guard so the mode still behaves correctly for configs that opt into it."""
    import dcf_calculator
    cfg = {
        "discount_mode": "opportunity_cost",
        "equity_market_value": 15686.9,
        "debt_market_value": 3401.1,       # material debt: must NOT lower WACC
        "sector_betas": [("Brokerage & Investment Banking", 0.58, 1.0)],
        "tax_rate": 0.27,
        "risk_free_rate": 0.0465,
        "erp": 0.047,
        "credit_spread": 0.004,            # must NOT enter the discount rate
    }
    wacc = dcf_calculator.compute_wacc(cfg)
    assert wacc == pytest.approx(0.0465 + 0.047, abs=1e-12)   # 9.35%, not 8.34%
    # WACC and ke are identical in opportunity_cost mode.
    assert wacc == pytest.approx(dcf_calculator.compute_cost_of_equity(cfg), abs=1e-12)
    # capm mode still blends debt in → strictly below ke.
    assert dcf_calculator.compute_wacc({**cfg, "discount_mode": "capm"}) < wacc


def test_compute_cost_of_equity_matches_wacc_internals():
    """Cost of equity from the new helper must equal the ke that compute_wacc
    computes internally — they share the same formula and inputs.

    We verify this indirectly: build a config with debt = 0 so WACC == ke,
    then check the two functions agree."""
    import dcf_calculator
    cfg = {
        "discount_mode": "capm",
        "equity_market_value": 1000,
        "debt_market_value": 0,           # no debt → WACC == ke
        "sector_betas": [("Software", 0.9, 1.0)],
        "tax_rate": 0.21,
        "risk_free_rate": 0.04,
        "erp": 0.055,
        "credit_spread": 0.01,            # ignored when debt = 0
    }
    ke = dcf_calculator.compute_cost_of_equity(cfg)
    wacc = dcf_calculator.compute_wacc(cfg)
    assert ke == pytest.approx(wacc, abs=1e-9)


def test_wacc_derives_equity_market_value_when_missing():
    """Some config paths (e.g. an MCP save_to_watchlist with a hand-built
    config) omit equity_market_value. compute_wacc / compute_cost_of_equity
    must derive it from stock_price × shares_outstanding instead of raising
    KeyError — otherwise the watchlist overview silently drops the ticker.
    Matches the mkt_cap fallback convention in dcf_template."""
    import dcf_calculator
    base = {
        "discount_mode": "capm",    # exercise the emv-derived D/E in the beta relevering
        "debt_market_value": 200,
        "sector_betas": [("Software", 1.10, 1.0)],
        "tax_rate": 0.21,
        "risk_free_rate": 0.04,
        "erp": 0.05,
        "credit_spread": 0.01,
        "stock_price": 100.0,
        "shares_outstanding": 10,   # → derived equity_market_value = 1000
    }
    with_emv = {**base, "equity_market_value": 1000}
    without_emv = dict(base)        # key absent entirely

    assert dcf_calculator.compute_wacc(without_emv) == pytest.approx(
        dcf_calculator.compute_wacc(with_emv), abs=1e-9)
    assert dcf_calculator.compute_cost_of_equity(without_emv) == pytest.approx(
        dcf_calculator.compute_cost_of_equity(with_emv), abs=1e-9)


# ------------------------------------------------- dividend lens (removed)

# The dividend lens (two-stage DDM + yield mean-reversion) was removed on
# 2026-10-02. These tests pin that it is gone and that stored leftovers
# (lens_weights["dividend"]) are ignored rather than breaking the blend.
_LEFTOVER_CFG = {
    "company": "Test",
    "ticker": "TEST",
    "stock_price": 100.0,
    "equity_market_value": 1000,
    "debt_market_value": 100,
    "sector_betas": [("Software", 1.0, 1.0)],
    "tax_rate": 0.21,
    "risk_free_rate": 0.04,
    "erp": 0.05,
    "credit_spread": 0.01,
    "terminal_growth": 0.025,
    "shares_outstanding": 1000,
    "base_revenue": 50_000,
    "revenue_growth": [0.05] * 5,
    "op_margins": [0.20] * 5,
    "terminal_margin": 0.20,
    "sales_to_capital": 1.5,
    "margin_of_safety": 0.20,
    "cash_bridge": 1_000,
    "securities": 0,
    "valuation_inputs": {
        "ttm_dividend": 4.00,
        "dividend_5y_cagr": 0.06,
        "median_5y_yield": 0.030,
    },
}


def test_dividend_lens_is_gone():
    assert not hasattr(valuation_lenses, "compute_dividend_lens")
    assert "dividend" not in valuation_lenses.DEFAULT_LENS_WEIGHTS
    assert "dividend" not in valuation_lenses.FORWARD_LENS_KEYS


def test_orchestrator_has_no_dividend_lens_even_for_payer():
    summary = valuation_lenses.calculate_multi_lens_valuation(dict(_LEFTOVER_CFG))
    assert "dividend" not in summary["lenses"]
    assert summary["lenses"]["dcf"] is not None


def test_leftover_dividend_weight_is_ignored():
    """A stored lens_weights["dividend"] must not raise and must not dilute
    the blend: the weighted FV equals the run without the leftover."""
    clean = dict(_LEFTOVER_CFG, lens_weights={"dcf": 0.5})
    leftover = dict(_LEFTOVER_CFG, lens_weights={"dcf": 0.5, "dividend": 0.5})
    s_clean = valuation_lenses.calculate_multi_lens_valuation(clean)
    s_left = valuation_lenses.calculate_multi_lens_valuation(leftover)
    assert s_left["weighted_fv_mid"] == s_clean["weighted_fv_mid"]
    assert s_left["lenses"]["dcf"]["weight_normalized"] == pytest.approx(1.0)
    assert "dividend" not in s_left["lenses"]


# ---------------------------------------------------------------- SOTP lens

def test_parse_scorecard_json_fenced():
    raw = """
Some preamble.

```json
{"verdict": "deep_dive", "phase": {"number": 5, "name": "Capital Return"}}
```

trailing text
"""
    assert parse_scorecard_json(raw) == {
        "verdict": "deep_dive",
        "phase": {"number": 5, "name": "Capital Return"},
    }


def test_parse_scorecard_json_unfenced():
    raw = '{"verdict": "pass"}'
    assert parse_scorecard_json(raw) == {"verdict": "pass"}


def test_parse_scorecard_json_empty():
    assert parse_scorecard_json("") is None
    assert parse_scorecard_json(None) is None


def test_parse_scorecard_returns_verdict_and_phase():
    ai_notes = {
        "Scorecard": '```json\n{"verdict":"revisit","phase":{"number":4,"name":"Op. Lev."}}\n```'
    }
    assert parse_scorecard(ai_notes) == {"verdict": "revisit", "phase": 4}


def test_parse_scorecard_no_section_returns_nones():
    assert parse_scorecard({}) == {"verdict": None, "phase": None}
    assert parse_scorecard({"Other": "x"}) == {"verdict": None, "phase": None}


def test_parse_scorecard_section_unparseable_returns_nones():
    assert parse_scorecard({"Scorecard": "not json"}) == {"verdict": None, "phase": None}


def test_parse_scorecard_compact_phase():
    """Plain-int and string-digit `phase` values should be extracted, not silently dropped."""
    int_form = {"Scorecard": '```json\n{"verdict":"pass","phase":3}\n```'}
    assert parse_scorecard(int_form) == {"verdict": "pass", "phase": 3}

    str_form = {"Scorecard": '```json\n{"verdict":"pass","phase":"4"}\n```'}
    assert parse_scorecard(str_form) == {"verdict": "pass", "phase": 4}


# ---------------------------------------------------------------- config preservation


def test_save_config_preserves_valuation_keys():
    """save_config must merge in valuation_inputs/valuation_summary/lens_weights
    from the existing DB row when the caller's cfg omits them."""
    import config_store

    existing = {
        "company": "X",
        "ai_notes": {"foo": "bar"},
        "peers": [{"ticker": "P"}],
        "valuation_inputs": {"forward_eps": 5.0},
        "valuation_summary": {"weighted_fv_mid": 80.0},
        "lens_weights": {"dcf": 0.5},
    }
    new_cfg = {"company": "X", "stock_price": 100}

    captured = {}

    def upsert(row):
        captured["row"] = row
        return MagicMock(execute=lambda: None)

    fake_table = MagicMock()
    fake_table.upsert = upsert

    fake_client = MagicMock()
    fake_client.table.return_value = fake_table

    # Patch load_config to return our existing row
    orig_load = config_store.load_config
    config_store.load_config = lambda c, t, user_id=None: existing
    try:
        config_store.save_config(fake_client, "TEST", new_cfg, user_id="u1")
    finally:
        config_store.load_config = orig_load

    saved = captured["row"]["config"]
    assert saved["valuation_inputs"] == {"forward_eps": 5.0}
    assert saved["valuation_summary"] == {"weighted_fv_mid": 80.0}
    assert saved["lens_weights"] == {"dcf": 0.5}
    assert saved["ai_notes"] == {"foo": "bar"}
    assert saved["peers"] == [{"ticker": "P"}]


def test_save_config_recovers_explicit_null_or_empty_for_compute_only_keys():
    """For keys that are only ever populated by compute paths (not user
    intent), explicit None / empty dict triggers DB recovery.

    This caught the MSFT incident: some code path saved cfg with
    `valuation_summary: None`, and the original guard (which only checked
    `key not in cfg`) silently let the null overwrite the real summary.

    Note: `peers` and `lens_weights` are NOT in this group — empty values
    there represent intentional user actions (e.g. removing the last peer,
    reverting to default weights). See companion tests below.
    """
    import config_store

    existing = {
        "company": "X",
        "ai_notes": {"section": "real content"},
        "valuation_summary": {"weighted_fv_mid": 80.0},
    }
    # Explicit None / empty dict for compute-only keys — both trigger recovery
    bad_cfg = {
        "company": "X",
        "valuation_summary": None,
        "ai_notes": {},
    }

    captured = {}

    def upsert(row):
        captured["row"] = row
        return MagicMock(execute=lambda: None)

    fake_table = MagicMock()
    fake_table.upsert = upsert
    fake_client = MagicMock()
    fake_client.table.return_value = fake_table

    orig_load = config_store.load_config
    config_store.load_config = lambda c, t, user_id=None: existing
    try:
        config_store.save_config(fake_client, "TEST", bad_cfg, user_id="u1")
    finally:
        config_store.load_config = orig_load

    saved = captured["row"]["config"]
    assert saved["valuation_summary"] == {"weighted_fv_mid": 80.0}
    assert saved["ai_notes"] == {"section": "real content"}


def test_save_config_allows_intentional_empty_peers():
    """Removing the last peer must persist as an empty list — the guard
    must NOT restore peers from the DB just because the new list is empty.

    Regression: Disney user couldn't remove the last peer "Ginny" because
    save_config saw `peers: []` and treated it as caller-forgot, restoring
    the old peers from DB on every save → user-deleted peer kept reappearing.
    """
    import config_store

    existing = {"company": "X", "peers": [{"ticker": "GINNY"}]}
    new_cfg = {"company": "X", "peers": []}  # explicit clear

    captured = {}

    def upsert(row):
        captured["row"] = row
        return MagicMock(execute=lambda: None)

    fake_table = MagicMock()
    fake_table.upsert = upsert
    fake_client = MagicMock()
    fake_client.table.return_value = fake_table

    orig_load = config_store.load_config
    config_store.load_config = lambda c, t, user_id=None: existing
    try:
        config_store.save_config(fake_client, "TEST", new_cfg, user_id="u1")
    finally:
        config_store.load_config = orig_load

    assert captured["row"]["config"]["peers"] == []


def test_save_config_recovers_missing_peers_key():
    """If the caller's cfg omits the `peers` key entirely (key not in cfg),
    the guard must still restore peers from the DB. This preserves the
    original AI-Research-Section style protection against caller bugs."""
    import config_store

    existing = {"company": "X", "peers": [{"ticker": "AAPL"}]}
    new_cfg = {"company": "X"}  # peers key entirely missing

    captured = {}

    def upsert(row):
        captured["row"] = row
        return MagicMock(execute=lambda: None)

    fake_table = MagicMock()
    fake_table.upsert = upsert
    fake_client = MagicMock()
    fake_client.table.return_value = fake_table

    orig_load = config_store.load_config
    config_store.load_config = lambda c, t, user_id=None: existing
    try:
        config_store.save_config(fake_client, "TEST", new_cfg, user_id="u1")
    finally:
        config_store.load_config = orig_load

    assert captured["row"]["config"]["peers"] == [{"ticker": "AAPL"}]


def test_save_config_allows_intentional_empty_lens_weights():
    """Setting `lens_weights = {}` reverts to default weights — must persist
    as empty dict, not get restored from DB."""
    import config_store

    existing = {"company": "X", "lens_weights": {"dcf": 0.7}}
    new_cfg = {"company": "X", "lens_weights": {}}  # explicit revert to defaults

    captured = {}

    def upsert(row):
        captured["row"] = row
        return MagicMock(execute=lambda: None)

    fake_table = MagicMock()
    fake_table.upsert = upsert
    fake_client = MagicMock()
    fake_client.table.return_value = fake_table

    orig_load = config_store.load_config
    config_store.load_config = lambda c, t, user_id=None: existing
    try:
        config_store.save_config(fake_client, "TEST", new_cfg, user_id="u1")
    finally:
        config_store.load_config = orig_load

    assert captured["row"]["config"]["lens_weights"] == {}


# ---------------------------------------------------------------- valuation_lenses


import valuation_lenses


def test_dcf_lens_basic_intrinsic_positive_for_sample_cfg():
    cfg = make_cfg()
    lens = valuation_lenses.compute_dcf_lens(cfg)
    assert lens["fv_mid"] > 0
    assert lens["fv_low"] < lens["fv_mid"] < lens["fv_high"]


def test_dcf_lens_range_is_the_bull_bear_grid():
    """No flat ±15% any more: the range is always the 4x4 grid."""
    cfg = make_cfg()
    lens = valuation_lenses.compute_dcf_lens(cfg)
    assert lens["details"]["wacc"] > 0
    assert lens["details"]["scenarios"] is not None
    scenarios = lens["details"]["scenarios"]
    assert len(scenarios) == 16  # 4 growth offsets * 4 margin offsets
    base = lens["details"]["base_intrinsic"]
    assert lens["fv_mid"] == pytest.approx(base, rel=1e-9)
    assert lens["fv_low"] == min(scenarios)
    assert lens["fv_high"] == max(scenarios)
    assert lens["fv_low"] < lens["fv_high"]


def test_dcf_lens_scenario_grid_default_adjustments_when_missing():
    cfg = make_cfg()
    for key in ("bull_growth_adj", "bear_growth_adj",
                "bull_margin_rel", "bear_margin_rel"):
        cfg.pop(key, None)
    lens = valuation_lenses.compute_dcf_lens(cfg)
    assert len(lens["details"]["scenarios"]) == 16


def test_dcf_lens_margin_shock_is_relative_to_the_margin():
    """bear_margin_rel scales the margin (× 0.5 here), it does not subtract
    points: a thin-margin name must not lose its whole margin to a -2pp."""
    import dcf_calculator
    cfg = make_cfg(bear_growth_adj=0.0, bull_growth_adj=0.0,
                   bear_margin_rel=-0.5, bull_margin_rel=0.0)
    lens = valuation_lenses.compute_dcf_lens(cfg)
    halved = dict(cfg)
    halved["op_margins"] = [m * 0.5 for m in cfg["op_margins"]]
    halved["terminal_margin"] = cfg.get("terminal_margin", cfg["op_margins"][-1]) * 0.5
    expected = dcf_calculator.compute_intrinsic_value(
        halved, wacc=dcf_calculator.compute_wacc(halved))["intrinsic_value"]
    assert lens["fv_low"] == pytest.approx(expected, rel=1e-9)
    assert lens["fv_high"] == pytest.approx(lens["fv_mid"], rel=1e-9)


def test_reverse_dcf_lens_anchors_at_stock_price():
    cfg = make_cfg(stock_price=100.0)
    lens = valuation_lenses.compute_reverse_dcf_lens(cfg)
    assert lens["fv_low"] == 100.0
    assert lens["fv_mid"] == 100.0
    assert lens["fv_high"] == 100.0
    assert "implied_growth" in lens["details"]
    assert "implied_margin" in lens["details"]
    assert isinstance(lens["details"]["implied_growth"], float)


def test_multiples_lens_returns_none_when_no_inputs():
    cfg = make_cfg()  # no valuation_inputs, empty peers
    assert valuation_lenses.compute_multiples_lens(cfg) is None


def test_historical_lens_own_pe_only():
    cfg = make_cfg(
        valuation_inputs={"forward_eps": 5.0, "historical_fwd_pe": 20.0},
    )
    lens = valuation_lenses.compute_historical_lens(cfg)
    assert lens is not None
    # Only own_pe anchor (5.0 * 20.0 = 100.0); no trailing_pe/ev_ebitda data
    assert lens["fv_mid"] == pytest.approx(100.0)
    assert lens["fv_low"] == pytest.approx(100.0)
    assert lens["fv_high"] == pytest.approx(100.0)
    assert lens["details"]["fwd_pe_own"] == pytest.approx(100.0)
    assert any("historical_trailing_pe" in s for s in lens["details"]["skipped"])
    assert any("historical_ev_ebitda" in s for s in lens["details"]["skipped"])


def test_multiples_lens_peer_pe_and_ev_ebitda():
    peers = [
        make_peer(ticker="P1", fwd_pe=18.0, ev_ebitda=10.0,
                  op_margin=0.18, rev_growth=0.04),
        make_peer(ticker="P2", fwd_pe=20.0, ev_ebitda=12.0,
                  op_margin=0.20, rev_growth=0.05),
        make_peer(ticker="P3", fwd_pe=22.0, ev_ebitda=14.0,
                  op_margin=0.22, rev_growth=0.06),
    ]
    cfg = make_cfg(
        peers=peers,
        valuation_inputs=dict(SAMPLE_VALUATION_INPUTS),
    )
    lens = valuation_lenses.compute_multiples_lens(cfg)
    assert lens is not None
    # Median fwd_pe = 20.0, median ev_ebitda = 12.0, forward_eps=5.0
    expected_pe_median = 20.0 * 5.0  # = 100
    expected_ev_median = (12.0 * 12_000.0 - (10_000 - 5_000 - 0)) / 1_000  # = (144000-5000)/1000 = 139
    assert lens["details"]["fwd_pe_peer_median"] == pytest.approx(expected_pe_median)
    assert lens["details"]["ev_ebitda_peer_median"] == pytest.approx(expected_ev_median)
    # closest_peer must be one of the peer tickers
    assert lens["details"]["closest_peer"] in {"P1", "P2", "P3"}
    # fv range spans all anchors
    assert lens["fv_low"] < lens["fv_high"]
    assert lens["fv_low"] <= lens["fv_mid"] <= lens["fv_high"]


def test_multiples_lens_surfaces_sub_anchor_mids_top_level():
    """fv_mid_pe and fv_mid_ev are exposed at top-level (alongside fv_mid)
    so consumers can read the P/E vs EV/EBITDA spread directly without
    digging into details."""
    peers = [
        make_peer(ticker="P1", fwd_pe=18.0, ev_ebitda=10.0,
                  op_margin=0.18, rev_growth=0.04),
        make_peer(ticker="P2", fwd_pe=20.0, ev_ebitda=12.0,
                  op_margin=0.20, rev_growth=0.05),
        make_peer(ticker="P3", fwd_pe=22.0, ev_ebitda=14.0,
                  op_margin=0.22, rev_growth=0.06),
    ]
    cfg = make_cfg(
        peers=peers,
        valuation_inputs=dict(SAMPLE_VALUATION_INPUTS),
    )
    lens = valuation_lenses.compute_multiples_lens(cfg)
    assert lens is not None
    assert lens["fv_mid_pe"] == lens["details"]["fwd_pe_peer_median"]
    assert lens["fv_mid_ev"] == lens["details"]["ev_ebitda_peer_median"]
    # fv_mid is still the simple average of all anchors, so it sits
    # somewhere between the two sub-anchor mids
    lo, hi = sorted([lens["fv_mid_pe"], lens["fv_mid_ev"]])
    assert lo <= lens["fv_mid"] <= hi


def test_multiples_lens_sub_anchor_mids_none_when_subanchor_skipped():
    """fv_mid_pe is None when the P/E sub-anchor is skipped; ev_ebitda
    side still populates."""
    cfg = make_cfg(
        peers=[make_peer(fwd_pe=None, ev_ebitda=12.0)],
        valuation_inputs={"ttm_ebitda": 12_000.0},  # only ev/ebitda usable
    )
    lens = valuation_lenses.compute_multiples_lens(cfg)
    assert lens is not None
    assert lens["fv_mid_pe"] is None
    assert lens["fv_mid_ev"] is not None


def test_multiples_lens_partial_inputs_skips_components():
    cfg = make_cfg(
        peers=[make_peer(fwd_pe=None, ev_ebitda=12.0)],
        valuation_inputs={"ttm_ebitda": 12_000.0},  # only ev/ebitda usable
    )
    lens = valuation_lenses.compute_multiples_lens(cfg)
    assert lens is not None
    assert lens["details"]["fwd_pe_peer_median"] is None
    assert lens["details"]["ev_ebitda_peer_median"] is not None


def test_historical_lens_prefers_ev_ebit_over_ev_ebitda():
    """Own-history EV anchor prefers verifiable EV/EBIT × ttm_ebit; the legacy
    EV/EBITDA × ttm_ebitda inputs must be ignored when EV/EBIT is present."""
    cfg = make_cfg(valuation_inputs={
        "historical_ev_ebit": 18.0, "ttm_ebit": 10_000.0,
        "historical_ev_ebitda": 12.0, "ttm_ebitda": 15_000.0,  # must be ignored
    })
    lens = valuation_lenses.compute_historical_lens(cfg)
    assert lens is not None
    assert lens["details"]["ev_basis"] == "ev_ebit"
    net_debt = 10_000 - 5_000 - 0  # make_cfg defaults
    expected = (18.0 * 10_000.0 - net_debt) / 1_000
    assert lens["details"]["historical_ev_ebitda_fv"] == pytest.approx(expected)


def test_historical_lens_falls_back_to_ev_ebitda():
    """Without EV/EBIT inputs, the legacy EV/EBITDA path still runs."""
    cfg = make_cfg(valuation_inputs={
        "historical_ev_ebitda": 12.0, "ttm_ebitda": 15_000.0,
    })
    lens = valuation_lenses.compute_historical_lens(cfg)
    assert lens is not None
    assert lens["details"]["ev_basis"] == "ev_ebitda"


def test_multiples_lens_prefers_trailing_when_present():
    """When peers carry trailing_pe/ev_ebit and inputs carry ttm_eps/ttm_ebit,
    the lens uses the verifiable trailing basis — not the forward/EV-EBITDA
    fields, even when those are also present (2026-07 peer-lens rework)."""
    peers = [
        make_peer(ticker="P1", trailing_pe=16.0, ev_ebit=22.0,
                  fwd_pe=30.0, ev_ebitda=99.0, op_margin=0.18, rev_growth=0.04),
        make_peer(ticker="P2", trailing_pe=20.0, ev_ebit=26.0,
                  fwd_pe=31.0, ev_ebitda=99.0, op_margin=0.20, rev_growth=0.05),
        make_peer(ticker="P3", trailing_pe=24.0, ev_ebit=30.0,
                  fwd_pe=32.0, ev_ebitda=99.0, op_margin=0.22, rev_growth=0.06),
    ]
    cfg = make_cfg(peers=peers, valuation_inputs={
        "ttm_eps": 10.0, "ttm_ebit": 12_000.0,
        "forward_eps": 5.0, "ttm_ebitda": 12_000.0,  # must be ignored
    })
    lens = valuation_lenses.compute_multiples_lens(cfg)
    assert lens is not None
    assert lens["details"]["pe_basis"] == "trailing"
    assert lens["details"]["ev_basis"] == "ev_ebit"
    # median trailing_pe 20.0 × ttm_eps 10.0 = 200 (not forward 31×5=155)
    assert lens["details"]["fwd_pe_peer_median"] == pytest.approx(20.0 * 10.0)
    # median ev_ebit 26.0 × ttm_ebit 12000 − net_debt(10000−5000)=5000, /1000
    assert lens["details"]["ev_ebitda_peer_median"] == pytest.approx(
        (26.0 * 12_000.0 - 5_000) / 1_000)


def test_multiples_lens_falls_back_to_forward_without_ttm_eps():
    """trailing_pe present but ttm_eps missing → the P/E anchor uses the
    legacy forward basis rather than skipping."""
    peers = [
        make_peer(ticker="P1", trailing_pe=16.0, fwd_pe=18.0, ev_ebitda=10.0),
        make_peer(ticker="P2", trailing_pe=20.0, fwd_pe=20.0, ev_ebitda=12.0),
        make_peer(ticker="P3", trailing_pe=24.0, fwd_pe=22.0, ev_ebitda=14.0),
    ]
    cfg = make_cfg(peers=peers, valuation_inputs={"forward_eps": 5.0})  # no ttm_eps
    lens = valuation_lenses.compute_multiples_lens(cfg)
    assert lens is not None
    assert lens["details"]["pe_basis"] == "forward"
    assert lens["details"]["fwd_pe_peer_median"] == pytest.approx(20.0 * 5.0)


def test_multiples_lens_legacy_forward_basis_recorded():
    """A config with only forward/EV-EBITDA fields runs the legacy path and
    records the basis explicitly."""
    peers = [make_peer(ticker="P1", fwd_pe=18.0, ev_ebitda=10.0),
             make_peer(ticker="P2", fwd_pe=20.0, ev_ebitda=12.0),
             make_peer(ticker="P3", fwd_pe=22.0, ev_ebitda=14.0)]
    cfg = make_cfg(peers=peers, valuation_inputs=dict(SAMPLE_VALUATION_INPUTS))
    lens = valuation_lenses.compute_multiples_lens(cfg)
    assert lens["details"]["pe_basis"] == "forward"
    assert lens["details"]["ev_basis"] == "ev_ebitda"


# ---------------------------------------------------------------- Tukey filter

def test_tukey_filter_drops_extreme_outlier():
    """One value far above the rest → dropped."""
    kept, removed = valuation_lenses._tukey_filter([10, 12, 14, 16, 18, 100])
    assert 100 not in kept
    assert removed == [5]


def test_tukey_filter_preserves_normal_distribution():
    """Tightly clustered values → no removal."""
    kept, removed = valuation_lenses._tukey_filter([10, 12, 14, 16, 18])
    assert kept == [10, 12, 14, 16, 18]
    assert removed == []


def test_tukey_filter_too_few_points_no_op():
    """Fewer than 4 values → no filtering (insufficient data for IQR)."""
    kept, removed = valuation_lenses._tukey_filter([10, 100, 1000])
    assert kept == [10, 100, 1000]
    assert removed == []


def test_tukey_filter_falls_back_when_too_aggressive():
    """If filtering would leave < 2 values, return original list."""
    # Wildly dispersed — every value would be tagged outlier; fallback engages
    kept, _removed = valuation_lenses._tukey_filter([1, 50, 100, 10_000])
    # Either no filtering (fallback) OR ≥ 2 kept
    assert len(kept) >= 2


def test_multiples_lens_drops_outlier_peer_fwd_pe():
    """Outlier peer fwd_pe is excluded; ticker recorded in details.

    Tukey filtering needs ~5 non-outlier values to detect a single outlier
    reliably (otherwise the outlier itself contaminates Q3). Our typical
    peer set is 6 peers — match that here.
    """
    peers = [
        make_peer(ticker="P1", fwd_pe=18.0, ev_ebitda=10.0),
        make_peer(ticker="P2", fwd_pe=19.0, ev_ebitda=11.0),
        make_peer(ticker="P3", fwd_pe=20.0, ev_ebitda=12.0),
        make_peer(ticker="P4", fwd_pe=21.0, ev_ebitda=13.0),
        make_peer(ticker="P5", fwd_pe=22.0, ev_ebitda=14.0),
        make_peer(ticker="OUTLIER", fwd_pe=200.0, ev_ebitda=15.0),
    ]
    cfg = make_cfg(
        peers=peers,
        valuation_inputs=dict(SAMPLE_VALUATION_INPUTS),
    )
    lens = valuation_lenses.compute_multiples_lens(cfg)
    # OUTLIER's fwd_pe (200) is removed → reflected in details
    assert "OUTLIER" in lens["details"]["peer_fwd_pe_outliers_removed"]
    # And the peer median didn't get pulled up by it
    expected_median_without_outlier = 20.0  # median of [18, 19, 20, 21, 22]
    assert lens["details"]["fwd_pe_peer_median"] == pytest.approx(
        expected_median_without_outlier * SAMPLE_VALUATION_INPUTS["forward_eps"]
    )


def test_dcf_only_fallback_when_no_valuation_inputs():
    """Acceptance #1: config without valuation_inputs → DCF-only summary,
    weights renormalized to 1.0.

    Note: reverse_dcf now has weight 0.0 by default (anchors at stock price
    by construction), so it drops out of the weighted FV calculation. The
    lens is still computed and stored, but doesn't contribute to weighted_fv_mid.
    """
    cfg = make_cfg()  # no inputs, no peers with multiples
    summary = valuation_lenses.calculate_multi_lens_valuation(cfg)
    lenses = summary["lenses"]
    assert lenses["dcf"] is not None
    assert lenses["multiples"] is None
    assert lenses["reverse_dcf"] is not None  # always computed, but...
    assert lenses["reverse_dcf"]["weight_normalized"] == 0.0  # ...has zero weight
    # With reverse_dcf weight 0, only DCF contributes → weighted_fv ≈ dcf_fv
    # (rounded to 2 decimals in the summary)
    assert summary["weighted_fv_mid"] == pytest.approx(lenses["dcf"]["fv_mid"], abs=0.01)
    assert lenses["dcf"]["weight_normalized"] == pytest.approx(1.0)


def test_all_lenses_active_weighted_in_range():
    """Acceptance #2: full config → 4 active lenses, weighted FV in [min,max]
    of individual lens mids."""
    peers = [
        make_peer(ticker="P1", fwd_pe=18.0, ev_ebitda=10.0),
        make_peer(ticker="P2", fwd_pe=20.0, ev_ebitda=12.0),
        make_peer(ticker="P3", fwd_pe=22.0, ev_ebitda=14.0),
    ]
    cfg = make_cfg(
        peers=peers,
        valuation_inputs={
            **dict(SAMPLE_VALUATION_INPUTS),
            "historical_trailing_pe": 25.0,
            "ttm_eps": 4.0,
        },
    )
    summary = valuation_lenses.calculate_multi_lens_valuation(cfg)
    lenses = summary["lenses"]
    active = [n for n in ("dcf", "multiples", "historical", "reverse_dcf") if lenses[n] is not None]
    assert active == ["dcf", "multiples", "historical", "reverse_dcf"]

    mids = [lenses[n]["fv_mid"] for n in active]
    assert min(mids) <= summary["weighted_fv_mid"] <= max(mids)
    assert summary["buy_price"] == pytest.approx(
        summary["weighted_fv_mid"] * (1 - cfg["margin_of_safety"]), abs=0.01
    )
    # current_vs_mid signed correctly
    expected_cvm = (cfg["stock_price"] - summary["weighted_fv_mid"]) / summary["weighted_fv_mid"]
    assert summary["current_vs_mid"] == pytest.approx(expected_cvm, rel=1e-3)
    # weights sum to 1.0
    total_norm = sum(lenses[n]["weight_normalized"] for n in active)
    assert total_norm == pytest.approx(1.0)
    # the dividend lens was removed (2026-10-02)
    assert "dividend" not in lenses


def test_lens_weights_override_from_config():
    cfg = make_cfg(
        peers=[make_peer(fwd_pe=20.0, ev_ebitda=12.0)],
        valuation_inputs=dict(SAMPLE_VALUATION_INPUTS),
        lens_weights={"dcf": 0.5, "multiples": 0.5, "historical": 0.0, "reverse_dcf": 0.0},
    )
    summary = valuation_lenses.calculate_multi_lens_valuation(cfg)
    # reverse_dcf has weight 0 → normalized 0 → drops out of weighted FV
    assert summary["lenses"]["reverse_dcf"]["weight_normalized"] == 0.0
    assert summary["lenses"]["dcf"]["weight_normalized"] == pytest.approx(0.5)
    assert summary["lenses"]["multiples"]["weight_normalized"] == pytest.approx(0.5)


def test_list_watchlist_enriched_shape():
    """Acceptance #3: list_watchlist returns dicts with all new fields,
    None when missing rather than absent."""
    import config_store

    summary = {
        "weighted_fv_low": 60.0,
        "weighted_fv_mid": 80.0,
        "weighted_fv_high": 100.0,
        "buy_price": 64.0,
        "current_vs_mid": 0.10,
        # "dividend" is a leftover from configs stored before the dividend
        # lens was removed; it must be tolerated and not counted.
        "lenses": {"dcf": {}, "multiples": {}, "historical": {}, "dividend": {}, "reverse_dcf": {}},
    }
    rows = [
        {
            "ticker": "WITH",
            "company": "With Co",
            "stock_price": 90.0,
            "updated_at": "2026-05-05T00:00:00Z",
            # list_watchlist selects the JSON paths it renders rather than the
            # whole config column, so PostgREST returns them as top-level keys.
            "valuation_summary": summary,
            "robustness": None,
            "Scorecard": '```json\n{"verdict":"deep_dive","phase":{"number":3,"name":"S"}}\n```',
        },
        {
            "ticker": "WITHOUT",
            "company": "Without Co",
            "stock_price": 50.0,
            "updated_at": "2026-05-05T00:00:00Z",
            "valuation_summary": None,   # nothing computed yet
            "robustness": None,
            "Scorecard": None,
        },
    ]

    fake_resp = MagicMock(data=rows)
    fake_query = MagicMock()
    fake_query.eq.return_value = fake_query
    fake_query.execute.return_value = fake_resp
    fake_table = MagicMock()
    fake_table.select.return_value = fake_query
    fake_client = MagicMock()
    fake_client.table.return_value = fake_table

    out = config_store.list_watchlist(fake_client, user_id="u1")
    expected_keys = {
        "ticker", "company", "updated", "stock_price",
        "fv_low", "fv_mid", "fv_high", "buy_price",
        "current_vs_mid", "lens_count", "verdict", "phase",
        # Deutsche Boerse werkt op ISIN, niet op ticker. Zonder deze twee is er
        # voor de Europese lijnen geen tweede koersbron als Yahoo ze niet
        # levert, en stonden ze op een koers van weken oud.
        "isin", "quote_venue",
        # Aspirant watchlist markers (Task 3)
        "category", "dcf_placeholder", "promoted_by", "promoted_at",
        # Munt van alle bedragen op de rij, en van de ruwe koers (2026-10-22)
        "currency", "listing_currency",
        # Return priced in at the last valuation (2026-10-23)
        "implied_return", "implied_curve",
    }
    for row in out:
        assert set(row.keys()) == expected_keys

    with_row = next(r for r in out if r["ticker"] == "WITH")
    assert with_row["fv_mid"] == 80.0
    assert with_row["fv_low"] == 60.0
    assert with_row["fv_high"] == 100.0
    assert with_row["buy_price"] == 64.0
    assert with_row["current_vs_mid"] == 0.10
    # Counted lenses = FORWARD_LENS_KEYS, which is DCF-only as of 2026-07-30
    # (multiples/historical removed from the watchlist; dividend lens deleted).
    assert with_row["lens_count"] == 1
    assert with_row["verdict"] == "deep_dive"
    assert with_row["phase"] == 3

    without_row = next(r for r in out if r["ticker"] == "WITHOUT")
    assert without_row["fv_mid"] is None
    assert without_row["fv_low"] is None
    assert without_row["fv_high"] is None
    assert without_row["buy_price"] is None
    assert without_row["current_vs_mid"] is None
    assert without_row["lens_count"] == 0
    assert without_row["verdict"] is None
    assert without_row["phase"] is None


def test_round_trip_calculate_and_persist(monkeypatch):
    """Acceptance #4: compute → save → list shows the same fv_mid."""
    import mcp_server

    # In-memory "Supabase": one config row keyed by ticker
    storage = {
        "TEST": {
            "company": "Test Co",
            "ticker": "TEST",
            "stock_price": 100.0,
            "ai_notes": {},
            "peers": [],
            **make_cfg(),
        },
    }

    def fake_load(client, ticker, user_id=None):
        return dict(storage[ticker.upper()])

    def fake_save(client, ticker, cfg, user_id=None):
        storage[ticker.upper()] = dict(cfg)

    def fake_list(client, user_id=None):
        out = []
        from scorecard_utils import parse_scorecard
        for tk, cfg in storage.items():
            summary = cfg.get("valuation_summary") or {}
            lenses = summary.get("lenses") or {}
            lens_count = sum(1 for v in lenses.values() if v is not None)
            sc = parse_scorecard(cfg.get("ai_notes"))
            out.append({
                "ticker": tk,
                "company": cfg.get("company", tk),
                "updated": "",
                "stock_price": cfg.get("stock_price", 0),
                "fv_low": summary.get("weighted_fv_low"),
                "fv_mid": summary.get("weighted_fv_mid"),
                "fv_high": summary.get("weighted_fv_high"),
                "buy_price": summary.get("buy_price"),
                "current_vs_mid": summary.get("current_vs_mid"),
                "lens_count": lens_count,
                "verdict": sc["verdict"],
                "phase": sc["phase"],
            })
        return out

    monkeypatch.setattr(mcp_server, "get_supabase_client", lambda: MagicMock())
    monkeypatch.setattr(mcp_server.config_store, "load_config", fake_load)
    monkeypatch.setattr(mcp_server.config_store, "save_config", fake_save)
    monkeypatch.setattr(mcp_server.config_store, "list_watchlist", fake_list)
    monkeypatch.setattr(mcp_server, "USER_ID", "u1")
    # _get_watchlist_impl below overlays a live quote via _live_quote, which
    # reaches real Nasdaq/Yahoo over the network. Stub it offline; the
    # assertions only check fv_mid/lens_count, not the price.
    monkeypatch.setattr(mcp_server, "_live_quote", lambda ticker: None)

    import json as _json
    result_json = mcp_server._calculate_multi_lens_valuation_impl("TEST")
    result = _json.loads(result_json)
    expected_mid = result["weighted_fv_mid"]

    # round trip via list_watchlist
    listed = _json.loads(mcp_server._get_watchlist_impl())
    test_row = next(r for r in listed if r["ticker"] == "TEST")
    assert test_row["fv_mid"] == expected_mid
    assert test_row["lens_count"] >= 1


def test_calculate_valuation_impl_shape_unchanged():
    """Acceptance #5: existing single-DCF calculate_valuation() output
    keys/shape unchanged by this change."""
    import json as _json
    import mcp_server

    cfg = make_cfg()
    out = _json.loads(mcp_server._calculate_valuation_impl(cfg))
    expected_keys = {
        "wacc", "intrinsic_value", "buy_price", "enterprise_value",
        "equity_value", "tv_pct", "implied_growth", "implied_margin",
        "market_price", "valuation_basis",
    }
    # closest_growth/margin are added when reverse closest is found — optional
    assert expected_keys.issubset(set(out.keys()))
    assert isinstance(out["wacc"], float)
    assert isinstance(out["intrinsic_value"], float)
    assert out["valuation_basis"] == "nominal"


def test_historical_lens_uses_historical_trailing_pe():
    """Sub-anchor A.2: historical_trailing_pe × ttm_eps contributes to fv_anchors."""
    cfg = make_cfg(
        valuation_inputs={
            "historical_trailing_pe": 25.0,
            "ttm_eps": 4.0,
            # Other inputs missing → A.2 is the only sub-anchor that fires
        },
    )
    lens = valuation_lenses.compute_historical_lens(cfg)
    assert lens is not None
    # 25.0 * 4.0 = 100.0
    assert lens["details"]["historical_trailing_pe_fv"] == pytest.approx(100.0)
    # Single anchor → low/mid/high all equal
    assert lens["fv_low"] == pytest.approx(100.0)
    assert lens["fv_mid"] == pytest.approx(100.0)
    assert lens["fv_high"] == pytest.approx(100.0)


def test_historical_lens_uses_historical_ev_ebitda():
    """Sub-anchor D: historical_ev_ebitda × ttm_ebitda - net_debt → /shares."""
    cfg = make_cfg(
        valuation_inputs={
            "historical_ev_ebitda": 15.0,
            "ttm_ebitda": 10_000.0,  # in $M
            # ttm_eps missing → A.2 doesn't fire
        },
    )
    # net_debt = debt(10_000) - cash(5_000) - securities(0) = 5_000
    # ev = 15.0 * 10_000 = 150_000  (in $M)
    # equity = ev - net_debt = 145_000  (in $M)
    # per share = 145_000 / 1_000 shares_outstanding = 145.0
    lens = valuation_lenses.compute_historical_lens(cfg)
    assert lens is not None
    assert lens["details"]["historical_ev_ebitda_fv"] == pytest.approx(145.0)


def test_historical_lens_uses_all_three_subanchors():
    """All inputs present → 3 anchors collected (A + A.2 + D)."""
    cfg = make_cfg(
        valuation_inputs={
            "forward_eps": 5.0,
            "historical_fwd_pe": 20.0,             # → A: 100
            "historical_trailing_pe": 25.0,
            "ttm_eps": 4.0,                         # → A.2: 100
            "historical_ev_ebitda": 15.0,
            "ttm_ebitda": 10_000.0,                 # → D: depends on net_debt + shares
        },
    )
    # net_debt = 10_000 - 5_000 - 0 = 5_000
    # D fv = (15.0 * 10_000 - 5_000) / 1_000 = 145.0
    lens = valuation_lenses.compute_historical_lens(cfg)
    assert lens is not None
    assert lens["details"]["fwd_pe_own"] == pytest.approx(100.0)
    assert lens["details"]["historical_trailing_pe_fv"] == pytest.approx(100.0)
    assert lens["details"]["historical_ev_ebitda_fv"] == pytest.approx(145.0)
    # 3 anchors collected: 100, 100, 145
    assert lens["fv_low"] == pytest.approx(100.0)
    assert lens["fv_high"] == pytest.approx(145.0)
    # Mid is the mean: (100 + 100 + 145) / 3 = 115
    assert lens["fv_mid"] == pytest.approx(115.0, abs=0.5)


def test_historical_lens_returns_none_when_no_inputs():
    """Empty valuation_inputs → all three sub-anchors skip → lens returns None."""
    cfg = make_cfg()  # default has empty valuation_inputs
    assert valuation_lenses.compute_historical_lens(cfg) is None


def test_historical_lens_only_a2_active():
    """Only A.2 inputs present → lens returns single-anchor result."""
    cfg = make_cfg(
        valuation_inputs={"historical_trailing_pe": 30.0, "ttm_eps": 5.0},
    )
    lens = valuation_lenses.compute_historical_lens(cfg)
    assert lens is not None
    assert lens["details"]["fwd_pe_own"] is None
    assert lens["details"]["historical_trailing_pe_fv"] == pytest.approx(150.0)
    assert lens["details"]["historical_ev_ebitda_fv"] is None
    # Single anchor → fv_low == fv_mid == fv_high
    assert lens["fv_low"] == lens["fv_mid"] == lens["fv_high"] == pytest.approx(150.0)


def test_historical_lens_only_d_active():
    """Only D (own EV/EBITDA) inputs present → lens returns single-anchor."""
    cfg = make_cfg(
        valuation_inputs={"historical_ev_ebitda": 20.0, "ttm_ebitda": 5_000.0},
    )
    lens = valuation_lenses.compute_historical_lens(cfg)
    assert lens is not None
    # net_debt = 5_000, shares = 1_000 (defaults)
    # fv = (20.0 * 5_000 - 5_000) / 1_000 = 95.0
    assert lens["details"]["historical_ev_ebitda_fv"] == pytest.approx(95.0)
    assert lens["fv_mid"] == pytest.approx(95.0)


def test_orchestrator_includes_historical_lens():
    """Full config produces a valuation_summary with 4 active lenses
    (dcf, multiples, historical, reverse_dcf); there is no dividend lens."""
    peers = [
        make_peer(ticker="P1", fwd_pe=18.0, ev_ebitda=10.0),
        make_peer(ticker="P2", fwd_pe=20.0, ev_ebitda=12.0),
        make_peer(ticker="P3", fwd_pe=22.0, ev_ebitda=14.0),
    ]
    cfg = make_cfg(
        peers=peers,
        valuation_inputs={
            **dict(SAMPLE_VALUATION_INPUTS),
            "historical_trailing_pe": 25.0,
            "ttm_eps": 4.0,
            "historical_ev_ebitda": 15.0,
        },
    )
    summary = valuation_lenses.calculate_multi_lens_valuation(cfg)

    lenses = summary["lenses"]
    assert lenses["dcf"] is not None
    assert lenses["multiples"] is not None
    assert lenses["historical"] is not None
    assert lenses["reverse_dcf"] is not None
    assert "dividend" not in lenses  # removed 2026-10-02


def test_default_lens_weights_post_split():
    # 2026-07-30: multiples + historical demoted to weight 0 (ticker-page
    # "Multiples" tab only) — too inaccurate to drive the blended fair value.
    assert valuation_lenses.DEFAULT_LENS_WEIGHTS == {
        "dcf":         0.50,
        "multiples":   0.00,
        "historical":  0.00,
        "reverse_dcf": 0.0,
    }


def test_multiples_and_historical_excluded_from_forward_lenses():
    """Peers + Historical are no longer surfaced on the watchlist (lens-dots,
    football field, {N}-lens count) — only DCF remains."""
    keys = valuation_lenses.FORWARD_LENS_KEYS
    assert "multiples" not in keys
    assert "historical" not in keys
    assert "dcf" in keys


def test_zero_weight_lens_computed_but_not_blended():
    """A weight-0 lens (multiples) is still computed and returned in the summary
    so the ticker-page tab can show it, but contributes 0 to the weighted FV."""
    peers = [make_peer(ticker="P1", trailing_pe=18.0, ev_ebit=12.0),
             make_peer(ticker="P2", trailing_pe=20.0, ev_ebit=14.0),
             make_peer(ticker="P3", trailing_pe=22.0, ev_ebit=16.0)]
    cfg = make_cfg(peers=peers,
                   valuation_inputs={"ttm_eps": 10.0, "ttm_ebit": 12_000.0})
    summary = valuation_lenses.calculate_multi_lens_valuation(cfg)
    assert summary["lenses"]["multiples"] is not None          # still computed
    assert summary["lenses"]["multiples"]["weight_normalized"] == 0.0  # not blended
    # DCF carries the full normalized weight.
    assert summary["lenses"]["dcf"]["weight_normalized"] == pytest.approx(1.0)


def test_resolve_verdict_prefers_robustness():
    import scorecard_utils
    cfg = {
        "ai_notes": {"Scorecard": '```json\n{"verdict":"deep_dive","phase":{"number":5}}\n```'},
        "robustness": {"verdict_mapped": "pass", "verdict": "fragile"},
    }
    out = scorecard_utils.resolve_verdict(cfg)
    assert out["verdict"] == "pass"      # robustness wins
    assert out["phase"] == 5             # phase still from Scorecard


def test_resolve_verdict_falls_back_to_scorecard():
    import scorecard_utils
    cfg = {"ai_notes": {"Scorecard": '```json\n{"verdict":"revisit","phase":{"number":3}}\n```'}}
    out = scorecard_utils.resolve_verdict(cfg)
    assert out["verdict"] == "revisit"
    assert out["phase"] == 3


# ── One source of truth for per-year inputs ────────────────────────────────────

def _proj_cfg(**over):
    cfg = {
        "discount_mode": "capm", "risk_free_rate": 0.046, "erp": 0.045,
        "tax_rate": 0.23, "equity_market_value": 10000, "debt_market_value": 0,
        "credit_spread": 0.004, "sector_betas": [("S", 1.0, 1.0)],
        "base_revenue": 1000, "revenue_growth": [0.05] * 5,
        "op_margins": [0.20] * 5, "terminal_growth": 0.025,
        "terminal_margin": 0.20,
        "stc_per_year": [2.0] * 5, "terminal_stc": 2.0,
        "tax_per_year": [0.23] * 5, "terminal_tax": 0.23,
        "cash_bridge": 100, "shares_outstanding": 100, "margin_of_safety": 0.2,
        "stock_price": 50.0,
    }
    cfg.update(over)
    return cfg


def test_the_scalar_is_a_flat_profile_not_a_second_opinion():
    """A config may carry only sales_to_capital — that is a flat per-year
    profile, and the result reports it as such. What it must never do is sit
    alongside a differing stc_per_year while the page shows the scalar under a
    label reading "Used in DCF"; NVDA held 8.0 next to a list of 5.0."""
    import dcf_calculator
    cfg = _proj_cfg()
    del cfg["stc_per_year"]
    cfg["sales_to_capital"] = 8.0

    out = dcf_calculator.compute_intrinsic_value(cfg)
    assert out["stc_used"] == [8.0] * 5      # expanded, and reported

    # With a list present the list wins, and the result says so — the scalar
    # cannot quietly become the displayed number.
    cfg["stc_per_year"] = [5.0] * 5
    out2 = dcf_calculator.compute_intrinsic_value(cfg)
    assert out2["stc_used"] == [5.0] * 5
    assert out2["intrinsic_value"] != out["intrinsic_value"]


def test_result_reports_the_per_year_inputs_it_actually_used():
    """The page must be able to render what the engine ran on rather than
    re-reading the config and re-deriving precedence — that divergence is what
    made the display lie in the first place."""
    import dcf_calculator
    out = dcf_calculator.compute_intrinsic_value(
        _proj_cfg(stc_per_year=[1.5, 1.6, 1.7, 1.8, 1.9], terminal_stc=2.4))

    assert out["stc_used"] == [1.5, 1.6, 1.7, 1.8, 1.9]
    assert out["terminal_stc_used"] == 2.4
    assert out["tax_used"] == [0.23] * 5
    assert out["terminal_tax_used"] == 0.23


def test_a_short_per_year_list_is_padded_and_reported_as_padded():
    """Shorter lists were already padded from the last value; the result must
    show the padded list so the page can't display the un-padded original."""
    import dcf_calculator
    out = dcf_calculator.compute_intrinsic_value(
        _proj_cfg(stc_per_year=[1.5, 1.6]))
    assert out["stc_used"] == [1.5, 1.6, 1.6, 1.6, 1.6]


def test_list_watchlist_names_the_currency_of_each_row():
    from unittest.mock import MagicMock

    import config_store
    rows = [{"ticker": "ASML", "reporting_currency": "EUR"},
            {"ticker": "RMV.L", "currency": "GBP"},
            {"ticker": "3064.T"}, {"ticker": "META"}]
    q = MagicMock()
    q.eq.return_value = q
    q.execute.return_value = MagicMock(data=rows)
    client = MagicMock()
    client.table.return_value.select.return_value = q
    got = {r["ticker"]: (r["currency"], r["listing_currency"])
           for r in config_store.list_watchlist(client, user_id="u1")}
    assert got == {"ASML": ("EUR", "USD"), "RMV.L": ("GBP", "GBX"),
                   "3064.T": ("JPY", "JPY"), "META": ("USD", "USD")}


def test_get_watchlist_converts_the_quote_to_the_row_currency(monkeypatch):
    import gather_data
    import mcp_server
    monkeypatch.setattr(gather_data, "fetch_fx_rate", {"EUR": 1.12}.get)
    entry = {"ticker": "ASML", "currency": "EUR", "listing_currency": "USD"}
    assert abs(mcp_server._quote_to_reporting(entry, 1120.0, {"price": 1120.0}) - 1000.0) < 1e-6
    pence = {"ticker": "RMV.L", "currency": "GBP", "listing_currency": "GBX"}
    assert abs(mcp_server._quote_to_reporting(pence, 546.0, {"currency": "GBX"}) - 5.46) < 1e-9
