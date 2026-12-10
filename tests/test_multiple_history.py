"""Own multiples (2026-12-08): month-end multiples from closes + EDGAR annuals."""

from datetime import date

import pytest

import multiple_history as mh

# FY ends December; three fiscal years, shares already split-adjusted.
FUND = {"years": [2023, 2024, 2025], "currency": "USD",
        "shares": [1e9, 1e9, 1e9], "shares_latest": 1e9,
        "net_income": [100.0, 200.0, 250.0], "operating_income": [150.0, 300.0, 400.0],
        "fcf": [80.0, None, 300.0], "revenue": [1000.0, 1500.0, 2000.0],
        "total_debt": [500.0, 500.0, 500.0], "cash": [100.0, 100.0, 100.0],
        "short_term_investments": [0, 0, 0]}


def _closes(start=date(2023, 1, 1), months=36, price=10.0):
    out, y, m = [], start.year, start.month
    for _ in range(months):
        out.append((date(y, m, 15).isoformat(), price))
        out.append((date(y, m, 27).isoformat(), price))
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def test_uses_fiscal_year_only_after_it_was_reported():
    s = mh.series(_closes(), FUND, 12, today=date(2026, 1, 1))
    by_day = {p["day"]: p for p in s["points"]}
    # FY2023 (Dec) is public from 2024-03-15: Feb 2024 has no FY yet.
    assert "2024-02-27" not in by_day
    assert by_day["2024-03-27"]["fy"] == 2023
    assert by_day["2025-03-27"]["fy"] == 2024
    # P/E = price 10 × 1e9 shares / 1e6 = $10,000M over $100M.
    assert by_day["2024-03-27"]["pe"] == pytest.approx(100.0)
    # EV = 10,000 + 500 - 100.
    assert by_day["2024-03-27"]["ev_ebit"] == pytest.approx(10_400 / 150)


def test_missing_or_negative_denominator_leaves_a_gap():
    s = mh.series(_closes(), FUND, 12, today=date(2026, 1, 1))
    p = {x["day"]: x for x in s["points"]}["2025-06-27"]
    assert p["fy"] == 2024 and p["p_fcf"] is None
    f = {**FUND, "net_income": [100.0, -5.0, 250.0]}
    p = {x["day"]: x for x in mh.series(_closes(), f, 12)["points"]}["2025-06-27"]
    assert p["pe"] is None


def test_current_uses_live_price_and_latest_shares():
    f = {**FUND, "shares_latest": 2e9}
    s = mh.series(_closes(), f, 12, today=date(2026, 1, 1), live_price=20.0)
    assert s["current"]["fy"] == 2025
    assert s["current"]["pe"] == pytest.approx(20 * 2e9 / 1e6 / 250)


def test_fy_end_month_from_quarter_labels():
    assert mh.fy_end_month([{"end": "2026-09-30", "fiscal_label": "Q1 FY2027"}]) == 6
    assert mh.fy_end_month([{"end": "2025-10-26", "fiscal_label": "Q3 FY2026"}]) == 1
    assert mh.fy_end_month([{"end": "2026-09-30", "fiscal_label": "Q3 FY2026"}]) == 12
    assert mh.fy_end_month([]) == 12


def test_stats_and_percentile():
    pts = [{"day": f"20{20 + i // 12}-{i % 12 + 1:02d}-28", "pe": float(10 + i % 10)}
           for i in range(60)]
    s = mh.stats(pts, {"pe": 11.0}, "pe", today=date(2026, 1, 1))
    assert s["n"] == 60 and s["median"] == pytest.approx(14.5)
    assert s["percentile"] == pytest.approx(20.0)
    assert mh.stats(pts[:10], None, "pe", today=date(2026, 1, 1)) is None


def test_verdict_and_rows():
    pts = [{"day": f"20{20 + i // 12}-{i % 12 + 1:02d}-28", "pe": float(10 + i % 10),
            "ev_ebit": None, "p_fcf": None, "ev_sales": None} for i in range(60)]
    v = mh.verdict(pts, {"pe": 10.0}, "pe", today=date(2026, 1, 1))
    assert "P/E 10.0×" in v and "cheaper than almost always" in v
    rows = mh.table_rows(pts, {"pe": 10.0}, today=date(2026, 1, 1))
    assert rows[0][0] == "P/E" and rows[0][1] == "10.0×" and rows[1][3] == "—"


def test_figure_builds():
    s = mh.series(_closes(), FUND, 12, today=date(2026, 1, 1))
    fig = mh.figure(s["points"], s["current"], "ev_sales", {"accent": "#0a0"},
                    today=date(2026, 1, 1))
    assert len(fig.data) >= 2


def test_valuation_tab_has_own_multiples():
    src = open("streamlit_app.py").read()
    assert '"Own multiples"' in src and "multiple_history.series(" in src


# ── best fit ──────────────────────────────────────────────────────────────

def _fit_fund(ni, oi=None, fcf=None):
    n = len(ni)
    return {"years": list(range(2021, 2021 + n)), "net_income": ni,
            "operating_income": oi or [x * 1.3 for x in ni],
            "fcf": fcf if fcf is not None else list(ni), "revenue": [1000] * n,
            "shares": [100] * n}


def _fit(fund, current=None, is_float=False):
    return mh._fit_rule(fund, current or {"mcap": 10000, "net_debt": 0}, is_float)


def test_fit_balance_sheet_business_is_pe():
    key, why = _fit(_fit_fund([100] * 5, fcf=[400] * 5), is_float=True)
    assert key == "pe" and "balance-sheet" in why


def test_fit_two_loss_years_is_ev_sales():
    assert _fit(_fit_fund([-5, -1, 10, 20, 30]))[0] == "ev_sales"


def test_fit_heavy_capex_is_ev_ebit():
    key, why = _fit(_fit_fund([100] * 5, fcf=[40] * 5))
    assert key == "ev_ebit" and "40%" in why


def test_fit_cash_ahead_of_profit_is_p_fcf():
    assert _fit(_fit_fund([100] * 5, fcf=[200] * 5))[0] == "p_fcf"


def test_fit_large_net_debt_is_ev_ebit():
    key, why = _fit(_fit_fund([100] * 5), {"mcap": 1000, "net_debt": 500})
    assert key == "ev_ebit" and "net debt is 50%" in why


def test_fit_plain_compounder_is_pe():
    key, why = _fit(_fit_fund([100] * 5, fcf=[90] * 5))
    assert key == "pe" and why.startswith("Profitable every year")


def test_fit_falls_back_when_pick_has_no_history():
    pts = [{"day": f"20{18 + i // 12}-{i % 12 + 1:02d}-28", "pe": 20.0, "ev_ebit": None,
            "p_fcf": None, "ev_sales": 3.0} for i in range(60)]
    fund = _fit_fund([100] * 5, fcf=[40] * 5)  # wants EV/EBIT
    out = mh.best_fit(fund, pts, {"mcap": 10000, "net_debt": 0, "pe": 20.0},
                                    today=date(2023, 1, 31))
    assert out["key"] == "pe" and out["fallback_from"] == "EV/EBIT"


def test_balance_sheet_sic_ranges():
    bs = mh.balance_sheet_business
    assert bs(6021) and bs(6199) and bs(6211) and bs(6331)
    assert not bs(6282) and not bs(7389) and not bs(None) and not bs("x")
