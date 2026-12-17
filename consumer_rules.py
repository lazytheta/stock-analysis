"""Regels voor het toevoegen van tickers in de consumentenversie (Moatpicker).

Versie 1 ondersteunt alleen Amerikaanse bedrijven die 10-K's/10-Q's indienen
en maximaal TICKER_LIMIT tickers per gebruiker. Meldingen zijn in het Engels;
de AI vertaalt ze voor de gebruiker.
"""

from __future__ import annotations

import gather_data

TICKER_LIMIT = 10

# Binnenlandse (US) filers dienen 10-K's en 10-Q's in; buitenlandse
# (20-F/40-F/6-K) nooit een 10-Q. Beide meenemen beschermt tegen een
# "recent"-venster dat vol Form 4's staat.
_DOMESTIC_FORMS = frozenset({"10-K", "10-K/A", "10-KT", "10-Q", "10-Q/A"})

_NOT_US_MSG = (
    "Moatpicker v1 only supports US companies that file 10-Ks with the SEC. "
    "{ticker} was not found as such a company (non-US, foreign private "
    "issuers and unknown tickers are not supported yet)."
)
_UNVERIFIED_MSG = (
    "Could not verify right now whether {ticker} is a US company filing "
    "10-Ks (SEC lookup failed). Please try again in a moment."
)


def us_filer_error(ticker: str) -> str | None:
    """None als ticker een Amerikaanse 10-K-filer is, anders een melding."""
    ticker = ticker.strip().upper()
    try:
        cik = gather_data.get_cik(ticker)
    except ValueError:
        return _NOT_US_MSG.format(ticker=ticker)
    except Exception:
        return _UNVERIFIED_MSG.format(ticker=ticker)
    try:
        submissions = gather_data.fetch_company_submissions(cik)
    except Exception:
        return _UNVERIFIED_MSG.format(ticker=ticker)
    forms = ((submissions or {}).get("filings") or {}).get("recent", {}).get("form") or []
    if _DOMESTIC_FORMS.intersection(forms):
        return None
    return _NOT_US_MSG.format(ticker=ticker)


def limit_error(existing_tickers: list[str], ticker: str) -> str | None:
    """None als ticker al aanwezig is of er nog ruimte is, anders een melding."""
    existing = {t.upper() for t in existing_tickers}
    if ticker.strip().upper() in existing or len(existing) < TICKER_LIMIT:
        return None
    return (
        f"The watchlist is full: at most {TICKER_LIMIT} tickers per user. "
        "Remove one before adding another."
    )
