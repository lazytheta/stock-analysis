"""Benchmark choice (SPY / MSCI World) on Results and Portfolio, 2026-12-08."""

from datetime import date
from pathlib import Path

import pytest

import streamlit_app

SRC = (Path(__file__).resolve().parent.parent / "streamlit_app.py").read_text(encoding="utf-8")
THEME = {"accent": "#0a0", "red": "#a00", "text": "#000", "text_muted": "#888"}


def test_msci_world_is_urth():
    assert streamlit_app.BENCHMARKS["MSCI World"] == "URTH"
    assert list(streamlit_app.BENCHMARKS)[0] == "SPY"


def test_bench_closes_fetches_the_chosen_symbol(monkeypatch):
    asked = []
    monkeypatch.setattr(streamlit_app, "_cached_bench_closes",
                        lambda symbol="SPY", years=5: asked.append(symbol) or {date(2026, 1, 2): 100.0})
    streamlit_app._bench_closes("MSCI World")
    streamlit_app._bench_closes("SPY")
    assert asked == ["URTH", "SPY"]


def test_bench_closes_in_euros_at_each_days_rate(monkeypatch):
    monkeypatch.setattr(streamlit_app, "_cached_bench_closes",
                        lambda symbol="SPY", years=5: {date(2026, 1, 2): 110.0})
    out = streamlit_app._bench_closes("MSCI World", ({date(2026, 1, 1): 1.1}, 1.0))
    assert out[date(2026, 1, 2)] == pytest.approx(100.0)


def test_pills_name_the_chosen_benchmark():
    html = streamlit_app._ytd_vs_index_pill_html(4.0, 14.5, THEME, name="MSCI World")
    assert "YTD vs MSCI World" in html and "MSCI World +14.5%" in html and "SPY" not in html
    rows = [{"alpha_usd": -100.0, "total_alpha_usd": -50.0, "cost": 1000.0}]
    html = streamlit_app._track_record_pill_html(rows, THEME, name="MSCI World")
    assert "vs MSCI World" in html and "trailed MSCI World" in html and "SPY" not in html


def test_chained_returns_remove_deposits_in_their_month():
    # Dec close 100; Jan +10% on the money; Feb a 50 deposit and no gain.
    series = [{"time": "2025-12-31", "close": 100.0},
              {"time": "2026-01-30", "close": 110.0},
              {"time": "2026-02-27", "close": 160.0}]
    transfers = {2026: {"total": 50.0, "months": {2: 50.0}}}
    monthly, yearly = streamlit_app._chained_returns(series, transfers)
    assert monthly[2026][1] == pytest.approx(10.0)
    assert monthly[2026][2] == pytest.approx(0.0)
    assert yearly[2026] == pytest.approx(10.0)


def test_results_and_portfolio_both_have_the_switch_and_share_the_math():
    assert '_benchmark_control("Results")' in SRC
    assert '_benchmark_control("Portfolio")' in SRC
    assert SRC.count("_chained_returns(") >= 3      # definition + Results + Portfolio
    assert SRC.count("_return_history(") >= 3
    assert "_cached_spy_closes" not in SRC


def test_acwi_is_the_third_choice():
    assert streamlit_app.BENCHMARKS["MSCI ACWI"] == "ACWI"


def test_index_return_since_starts_at_the_first_close_on_or_after():
    closes = {date(2026, 7, 25): 90.0, date(2026, 7, 29): 100.0, date(2026, 12, 7): 110.0}
    assert streamlit_app._index_return_since(closes, date(2026, 7, 28)) == pytest.approx(10.0)
    assert streamlit_app._index_return_since({}, date(2026, 7, 28)) is None


def test_portfolio_judges_the_strategy_on_new_buys_only():
    """Not the whole-portfolio return since the start: that one carries the
    old positions' wind-down. The lots bought since the start, as on Results."""
    assert "_strategy_vs_index_pill_html" not in SRC
    block = SRC[SRC.index("_new_buys_pill = \"\""):SRC.index("def _portfolio_cards():")]
    assert "since=_nb_start" in block and "_track_record_rows(" in block
    assert "f'{_new_buys_pill}'" in SRC
