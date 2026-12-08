"""Market & runway (2026-12-08): the optional TAM block in Growth Cards and
the Growth-tab section that sets revenue against it."""

import json

import pytest

import growth_cards
import growth_page

THEME = {"text_muted": "#888"}

_POINTS = [{"label": "a", "text": "b"}] * 3


def _content(market=None):
    data = {"analysis": {"score": 3, "summary": "s", "points": _POINTS},
            "cards": [{"source": "industry", "pick": 2, "summary": "s", "points": _POINTS},
                      {"source": "optionality", "pick": 1, "summary": "s", "points": _POINTS}]}
    if market is not None:
        data["market"] = market
    return "```json\n" + json.dumps(data) + "\n```"


MARKET = {"tam_usd_b": 100, "year": 2025, "cagr_pct": 10.0,
          "definition": "Cloud security", "source": "Investor day, 2025-09-16"}
FUND = {"years": [2024, 2025], "revenue": [4000.0, 5000.0], "net_income": [1, 2]}
CFG = {"base_year": 2025, "base_revenue": 5000.0, "revenue_growth": [0.20] * 10}


def test_market_is_optional():
    assert growth_cards.parse_growth_cards(_content())["market"] is None


def test_market_validates():
    m = growth_cards.parse_growth_cards(_content(MARKET))["market"]
    assert m["tam_usd_b"] == 100.0 and m["year"] == 2025 and m["cagr_pct"] == 10.0


@pytest.mark.parametrize("bad", [
    {**MARKET, "tam_usd_b": 0}, {**MARKET, "tam_usd_b": "100"},
    {**MARKET, "year": 1999}, {**MARKET, "cagr_pct": 500},
    {**MARKET, "definition": ""}, {**MARKET, "source": "x" * 121}, "100B"])
def test_bad_market_is_refused(bad):
    with pytest.raises(ValueError, match="market"):
        growth_cards.parse_growth_cards(_content(bad))


def test_market_null_cagr_allowed():
    m = growth_cards.parse_growth_cards(_content({**MARKET, "cagr_pct": None}))["market"]
    assert m["cagr_pct"] is None


def test_prompt_asks_for_market():
    assert '"market"' in growth_cards.PROMPT and "tam_usd_b" in growth_cards.PROMPT


def test_runway_numbers():
    m = growth_cards._validate_market(MARKET)
    r = growth_page.market_runway(m, FUND, CFG)
    assert r["rev_year"] == 2025 and r["share_now"] == pytest.approx(5.0)
    assert r["dcf_year"] == 2035
    assert r["dcf_revenue"] == pytest.approx(5000 * 1.2 ** 10)
    assert r["tam_dcf"] == pytest.approx(100_000 * 1.1 ** 10)
    assert r["share_dcf"] == pytest.approx(5000 * 1.2 ** 10 / (100_000 * 1.1 ** 10) * 100)


def test_runway_without_cagr_only_dates_matching_year():
    m = growth_cards._validate_market({**MARKET, "cagr_pct": None, "year": 2024})
    r = growth_page.market_runway(m, FUND, CFG)
    assert r["share_now"] is None and r["share_dcf"] is None
    assert r["dcf_revenue"] is not None


def test_runway_without_dcf():
    m = growth_cards._validate_market(MARKET)
    r = growth_page.market_runway(m, FUND, {})
    assert r["share_now"] == pytest.approx(5.0) and r["dcf_year"] is None


def test_runway_rating_parse():
    text = "x\n**Runway: Long ↗️ · 4/5**\n\nlead\n\n**Biggest assumption:** demand holds.\n"
    assert growth_page.runway_rating(text) == ("Long", 4, "demand holds.")
    assert growth_page.runway_rating("free text without the line") is None
    assert growth_page.runway_rating(None) is None


def test_section_renders_all_parts():
    ltp = "**Runway: Moderate ➡️ · 3/5**\n**Biggest assumption:** it holds."
    html = growth_page.market_runway_section_html(_content(MARKET), FUND, CFG, ltp, THEME)
    assert "Market &amp; runway" in html and "Cloud security" in html
    assert "&#36;100B" in html and "5.0% of TAM" in html
    assert "DCF revenue FY2035" in html and "Moderate · 3/5" in html
    assert "it holds." in html


def test_section_without_market_shows_notice_and_rating():
    ltp = "**Runway: Short ↘️ · 1/5**"
    html = growth_page.market_runway_section_html(_content(), FUND, CFG, ltp, THEME)
    assert "No TAM yet" in html and "Short · 1/5" in html


def test_section_non_usd_hides_shares():
    html = growth_page.market_runway_section_html(_content(MARKET), FUND, CFG, None, THEME,
                                                  usd=False)
    assert "of TAM" not in html and "another currency" in html


def test_section_handles_missing_content():
    html = growth_page.market_runway_section_html(None, {}, {}, None, THEME)
    assert "No TAM yet" in html


def test_growth_tab_renders_the_section():
    src = open("streamlit_app.py").read()
    assert "growth_page.market_runway_section_html(" in src


def test_company_claim_is_optional_and_compared():
    m = growth_cards._validate_market(
        {**MARKET, "company_tam_usd_b": 250, "company_source": "Investor day, 2025"})
    assert m["company_tam_usd_b"] == 250.0 and m["company_source"] == "Investor day, 2025"
    assert growth_cards._validate_market(MARKET)["company_tam_usd_b"] is None
    html = growth_page.market_runway_section_html(
        _content({**MARKET, "company_tam_usd_b": 250, "company_source": "Investor day, 2025"}),
        FUND, CFG, None, THEME)
    assert "Company claims" in html and "2.5× independent" in html
    # The share uses the independent figure, never the company's claim.
    assert "5.0% of TAM" in html


def test_company_claim_needs_its_source():
    with pytest.raises(ValueError, match="company_source"):
        growth_cards._validate_market({**MARKET, "company_tam_usd_b": 250})


@pytest.mark.parametrize("mill", ["Grand View Research, 2025", "MarketsandMarkets 2024",
                                  "Precedence Research", "Mordor Intelligence 2026"])
def test_report_mills_are_refused(mill):
    with pytest.raises(ValueError, match="report mill"):
        growth_cards._validate_market({**MARKET, "source": mill})


def test_prompt_demands_independent_source():
    assert "INDEPENDENT" in growth_cards.PROMPT and "Grand View" in growth_cards.PROMPT
    assert "company_tam_usd_b" in growth_cards.PROMPT
