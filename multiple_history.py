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
            current = {"day": (today or date.today()).isoformat(), "fy": fy["year"],
                       **_multiples(price, fy, latest if latest and latest > 0 else None)}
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
