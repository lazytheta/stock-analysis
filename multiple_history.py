"""The company's own valuation-multiple history (Valuation → Own multiples).

Month-end P/E, EV/EBIT, P/FCF and EV/Sales from the stored daily closes and
the EDGAR annual figures, each month using the latest fiscal year that was
already public then (fiscal-year end + REPORT_LAG_DAYS). Computed on
company totals — market cap = close × split-adjusted share count — never on
EPS: EDGAR's annual EPS is not restated for later splits (NVDA's FY2018 EPS
reads 4.82 against a split-adjusted price of ~$5), the share series is.

Pure: no Streamlit, no network. Figures in $M like `fund`; closes in the
listing currency, so only USD reporters get a series (the caller checks).
"""

from __future__ import annotations

import calendar
import statistics
from datetime import date, timedelta

REPORT_LAG_DAYS = 75      # 10-K deadline is 60-90 days; a month-end after this
                          # date certainly had the fiscal year in hand.

METRICS = {               # key: (label, numerator, denominator key)
    "pe": ("P/E", "mcap", "net_income"),
    "ev_ebit": ("EV/EBIT", "ev", "operating_income"),
    "p_fcf": ("P/FCF", "mcap", "fcf"),
    "ev_sales": ("EV/Sales", "ev", "revenue"),
}

MAX_MULTIPLE = 300        # a near-zero denominator is noise, not a multiple


def _num(x):
    if isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return float(x)
    return None


def fy_end_month(quarters) -> int:
    """The fiscal-year end month from quarterly_results rows ("Q2 FY2026"
    ending 2025-12-31 → June), else December."""
    for q in reversed(quarters or []):
        label, end = q.get("fiscal_label") or "", q.get("end") or ""
        if label.startswith("Q") and " FY" in label and len(end) >= 7:
            try:
                k = int(label[1])
                month = int(end[5:7])
            except ValueError:
                continue
            return (month + 3 * (4 - k) - 1) % 12 + 1
    return 12


def _available_from(year, end_month):
    last = calendar.monthrange(year, end_month)[1]
    return date(year, end_month, last) + timedelta(days=REPORT_LAG_DAYS)


def _fiscal_years(fund, end_month):
    """[(available_from, {figures})] ascending, for years with a share count."""
    fund = fund or {}
    out = []
    for i, y in enumerate(fund.get("years") or []):
        def at(key):
            seq = fund.get(key) or []
            return _num(seq[i]) if i < len(seq) else None
        shares = at("shares")
        if not shares or shares <= 0:
            continue
        # A year EDGAR has not filled yet (TSM's latest 20-F year arrives
        # empty) would otherwise become "the latest year" and blank every
        # multiple from its date on.
        if at("revenue") is None and at("net_income") is None:
            continue
        net_debt = (at("total_debt") or 0) - (at("cash") or 0) - (at("short_term_investments") or 0)
        out.append((_available_from(int(y), end_month),
                    {"year": int(y), "shares": shares, "net_debt": net_debt,
                     "net_income": at("net_income"), "operating_income": at("operating_income"),
                     "fcf": at("fcf"), "revenue": at("revenue")}))
    return out


def _month_ends(closes):
    """[(day, close)] keeping the last close of each calendar month."""
    by_month = {}
    for day, close in closes or []:
        try:
            c = float(close)
        except (TypeError, ValueError):
            continue
        if c <= 0:
            continue
        d = date.fromisoformat(str(day)[:10])
        by_month[(d.year, d.month)] = (d, c)
    return [by_month[k] for k in sorted(by_month)]


def _multiples(price, fy, shares=None):
    mcap = price * (shares or fy["shares"]) / 1e6
    vals = {"mcap": mcap, "ev": mcap + fy["net_debt"]}
    out = {}
    for key, (_label, num, den) in METRICS.items():
        d = fy.get(den)
        m = vals[num] / d if d and d > 0 else None
        out[key] = m if m is not None and 0 < m <= MAX_MULTIPLE else None
    return out


def series(closes, fund, end_month=12, today=None, live_price=None):
    """{"points": [{"day", "fy", <metric>: value|None}], "current": {...}}.
    The current point uses today's price (or the last close), the latest
    fiscal year and the latest cover-page share count."""
    fys = _fiscal_years(fund, end_month)
    months = _month_ends(closes)
    points = []
    j = -1
    for d, price in months:
        while j + 1 < len(fys) and fys[j + 1][0] <= d:
            j += 1
        if j < 0:
            continue
        fy = fys[j][1]
        points.append({"day": d.isoformat(), "fy": fy["year"], **_multiples(price, fy)})
    current = None
    if fys:
        price = _num(live_price) if live_price else (months[-1][1] if months else None)
        if price:
            latest = _num((fund or {}).get("shares_latest"))
            fy = fys[-1][1]
            shares = latest if latest and latest > 0 else None
            current = {"day": (today or date.today()).isoformat(), "fy": fy["year"],
                       "mcap": price * (shares or fy["shares"]) / 1e6,
                       "net_debt": fy["net_debt"],
                       **_multiples(price, fy, shares)}
    return {"points": points, "current": current}


def _percentile(values, x):
    return 100.0 * sum(1 for v in values if v <= x) / len(values)


def stats(points, current, key, years=10, today=None):
    """Median, quartiles and where the current value ranks, over the last
    `years` of monthly points. None when fewer than 24 months have a value."""
    today = today or date.today()
    cutoff = today.replace(year=today.year - years).isoformat()
    vals = [p[key] for p in points if p["day"] >= cutoff and p.get(key) is not None]
    if len(vals) < 24:
        return None
    q = statistics.quantiles(vals, n=4)
    cur = (current or {}).get(key)
    return {"n": len(vals), "median": statistics.median(vals), "p25": q[0], "p75": q[2],
            "low": min(vals), "high": max(vals), "current": cur,
            "percentile": None if cur is None else _percentile(vals, cur),
            "vs_median_pct": None if cur is None else (cur / statistics.median(vals) - 1) * 100}


# ── which multiple fits this company ───────────────────────────────────────

FIT_YEARS = 5             # judged on the last five fiscal years
LOSS_YEARS = 2            # this many loss years and earnings multiples have gaps
CONVERSION_LOW = 0.6      # FCF below 60% of net income: capex hides the earnings
CONVERSION_HIGH = 1.5     # FCF above 150% of net income: earnings understate cash
NET_DEBT_SHARE = 0.25     # net debt (or net cash) beyond 25% of market cap

_FIT_ORDER = {            # what to fall back to when the pick has no history
    "pe": ["pe", "ev_ebit", "p_fcf", "ev_sales"],
    "ev_ebit": ["ev_ebit", "pe", "p_fcf", "ev_sales"],
    "p_fcf": ["p_fcf", "pe", "ev_ebit", "ev_sales"],
    "ev_sales": ["ev_sales", "ev_ebit", "pe", "p_fcf"],
}


# SIC codes whose balance sheet IS the business: banks and other depository
# and credit institutions (6000-6199, card issuers such as AXP at 6199),
# brokers, dealers and exchanges (6200-6211), insurers (6300-6411). Not
# 6282 investment advice or 6500+ real estate: their debt is financing.
_BALANCE_SHEET_SIC = ((6000, 6211), (6300, 6411))


def balance_sheet_business(sic) -> bool:
    try:
        sic = int(sic)
    except (TypeError, ValueError):
        return False
    return any(lo <= sic <= hi for lo, hi in _BALANCE_SHEET_SIC)


def _last(fund, key, n=FIT_YEARS):
    seq = [_num(v) for v in (fund or {}).get(key) or []]
    return seq[-n:]


def _fit_rule(fund, current, is_float):
    """(key, reason) from the company's own figures; first matching rule wins."""
    if is_float:
        return "pe", ("A balance-sheet business (bank, broker, exchange or insurer): debt and cash "
                      "are its raw material, not its financing, so EV and free cash "
                      "flow say little. Earnings are the yardstick.")
    ni, oi = _last(fund, "net_income"), _last(fund, "operating_income")
    losses = sum(1 for a, b in zip(ni, oi)
                 if (a is not None and a <= 0) or (b is not None and b <= 0))
    if losses >= LOSS_YEARS:
        return "ev_sales", (f"Losses in {losses} of the last {len(ni)} years, so earnings "
                            "multiples have gaps. Revenue is the only steady base.")
    fcf = _last(fund, "fcf")
    pairs = [(f, n) for f, n in zip(fcf, ni) if f is not None and n is not None]
    sum_f, sum_n = sum(f for f, _ in pairs), sum(n for _, n in pairs)
    conv = sum_f / sum_n if pairs and sum_n > 0 else None
    if conv is not None and conv < CONVERSION_LOW:
        return "ev_ebit", (f"Invests heavily: free cash flow was {conv:.0%} of net income "
                           f"over {len(pairs)} years, so P/FCF reads expensive and swings with "
                           "the capex cycle. EV/EBIT looks at operating profit before that "
                           "spending and includes the debt that funds it.")
    if conv is not None and conv > CONVERSION_HIGH:
        return "p_fcf", (f"Cash runs well ahead of profit: free cash flow was {conv:.0%} of "
                         "net income (amortisation and other non-cash charges), so P/E "
                         "understates what it earns.")
    mcap, nd = (current or {}).get("mcap"), (current or {}).get("net_debt")
    if mcap and nd is not None and abs(nd) > NET_DEBT_SHARE * mcap:
        what = "net debt" if nd > 0 else "net cash"
        return "ev_ebit", (f"Its {what} is {abs(nd) / mcap:.0%} of the market cap. P/E "
                           f"ignores that; EV/EBIT counts it.")
    parts = (["Profitable every year"] if not losses else []) + \
        ([f"free cash flow {conv:.0%} of net income"] if conv is not None else []) + \
        ["little net debt or spare cash"]
    text = ", ".join(parts)
    return "pe", (text[0].upper() + text[1:]
                  + ": nothing distorts the earnings, so P/E is the most direct yardstick.")


def best_fit(fund, points, current, is_float=False, today=None):
    """{"key", "label", "reason", "fallback_from"} — the multiple that suits
    this company, by fixed rules on its own last five years, moved to the next
    candidate when the pick has under two years of history."""
    key, reason = _fit_rule(fund, current, is_float)
    for k in _FIT_ORDER[key]:
        if stats(points, current, k, 10, today):
            return {"key": k, "label": METRICS[k][0], "reason": reason,
                    "fallback_from": None if k == key else METRICS[key][0]}
    return {"key": key, "label": METRICS[key][0], "reason": reason, "fallback_from": None}


# ── presentation ───────────────────────────────────────────────────────────

NOTICE_NON_USD = ("Own multiples need EDGAR figures in US dollars; this company "
                  "reports in another currency or files outside EDGAR.")
NOTICE_SHORT = "Less than two years of months with a positive {label} — no history to compare."


def _fmt(x):
    return "—" if x is None else f"{x:.1f}×"


def figure(points, current, key, theme, years=10, today=None):
    """Monthly line of one multiple with the 10-year median and the
    25–75% band, and today's value as a dot."""
    import plotly.graph_objects as go
    from phase_page import CHART_LAYOUT

    today = today or date.today()
    cutoff = today.replace(year=today.year - years).isoformat()
    pts = [p for p in points if p["day"] >= cutoff]
    xs = [p["day"] for p in pts]
    ys = [p.get(key) for p in pts]
    st_ = stats(points, current, key, years, today)
    accent = theme.get("accent", "#81b29a")
    muted = theme.get("text_muted", "#888")
    fig = go.Figure()
    if st_ and xs:
        fig.add_trace(go.Scatter(x=[xs[0], xs[-1], xs[-1], xs[0]],
                                 y=[st_["p25"], st_["p25"], st_["p75"], st_["p75"]],
                                 fill="toself", mode="none", hoverinfo="skip",
                                 fillcolor="rgba(128,128,128,0.12)", name="25–75%"))
        fig.add_trace(go.Scatter(x=[xs[0], xs[-1]], y=[st_["median"]] * 2, mode="lines",
                                 line=dict(color=muted, dash="dash", width=1),
                                 name=f"Median {_fmt(st_['median'])}", hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", connectgaps=False,
                             line=dict(color=accent, width=2), name=METRICS[key][0],
                             hovertemplate="%{y:.1f}×<extra></extra>"))
    cur = (current or {}).get(key)
    if cur is not None:
        fig.add_trace(go.Scatter(x=[current["day"]], y=[cur], mode="markers",
                                 marker=dict(color=accent, size=9,
                                             line=dict(color=theme.get("text", "#222"), width=1)),
                                 name=f"Now {_fmt(cur)}",
                                 hovertemplate="Now %{y:.1f}×<extra></extra>"))
    fig.update_layout(**CHART_LAYOUT)
    fig.update_yaxes(ticksuffix="×", gridcolor="rgba(128,128,128,0.15)",
                     tickfont=dict(color=muted))
    fig.update_xaxes(showgrid=False, tickfont=dict(color=muted))
    return fig


def table_rows(points, current, today=None):
    """[(label, now, median 5y, median 10y, 25–75% 10y, percentile 10y)]."""
    rows = []
    for key, (label, _n, _d) in METRICS.items():
        s10 = stats(points, current, key, 10, today)
        s5 = stats(points, current, key, 5, today)
        cur = (current or {}).get(key)
        rows.append((label, _fmt(cur),
                     _fmt(s5["median"]) if s5 else "—",
                     _fmt(s10["median"]) if s10 else "—",
                     f'{_fmt(s10["p25"])} – {_fmt(s10["p75"])}' if s10 else "—",
                     "—" if not s10 or s10["percentile"] is None
                     else f'{s10["percentile"]:.0f}th'))
    return rows


def verdict(points, current, key, today=None):
    """One sentence: today against its own 10-year range."""
    s = stats(points, current, key, 10, today)
    label = METRICS[key][0]
    if not s or s["current"] is None:
        return None
    pct, vs = s["percentile"], s["vs_median_pct"]
    where = ("cheaper than almost always" if pct <= 10 else
             "in the cheap quarter" if pct <= 25 else
             "around its usual level" if pct < 75 else
             "in the expensive quarter" if pct < 90 else
             "more expensive than almost always")
    return (f"{label} {_fmt(s['current'])} is {where} of its own last "
            f"{round(s['n'] / 12)} years: {vs:+.0f}% vs the median {_fmt(s['median'])}, "
            f"cheaper than {100 - pct:.0f}% of months.")
