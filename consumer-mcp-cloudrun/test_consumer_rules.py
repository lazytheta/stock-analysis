"""Regels voor toevoegen: alleen Amerikaanse 10-K-filers, maximaal 10 tickers."""


import consumer_rules
import gather_data


def _subs(forms):
    return lambda cik: {"filings": {"recent": {"form": forms}}}


def _set(monkeypatch, forms):
    monkeypatch.setattr(gather_data, "get_cik", lambda t: "0000789019")
    monkeypatch.setattr(gather_data, "fetch_company_submissions", _subs(forms))


def test_10k_filer_is_accepted(monkeypatch):
    _set(monkeypatch, ["10-Q", "10-K", "8-K"])
    assert consumer_rules.us_filer_error("MSFT") is None


def test_10q_only_recent_window_is_accepted(monkeypatch):
    _set(monkeypatch, ["4", "4", "8-K", "10-Q"])
    assert consumer_rules.us_filer_error("MSFT") is None


def test_20f_filer_is_refused(monkeypatch):
    _set(monkeypatch, ["20-F", "6-K"])
    assert "US" in consumer_rules.us_filer_error("ASML")


def test_unknown_ticker_is_refused(monkeypatch):
    def boom(t):
        raise ValueError("not found")

    monkeypatch.setattr(gather_data, "get_cik", boom)
    msg = consumer_rules.us_filer_error("ENX.PA")
    assert msg is not None and "US" in msg


def test_network_error_is_not_silently_accepted(monkeypatch):
    def boom(cik):
        raise OSError("network down")

    monkeypatch.setattr(gather_data, "get_cik", lambda t: "0000789019")
    monkeypatch.setattr(gather_data, "fetch_company_submissions", boom)
    msg = consumer_rules.us_filer_error("MSFT")
    assert msg is not None and "verify" in msg and "try again" in msg


def test_network_error_in_get_cik_is_not_silently_accepted(monkeypatch):
    def boom(t):
        raise OSError("network down")

    monkeypatch.setattr(gather_data, "get_cik", boom)
    assert "verify" in consumer_rules.us_filer_error("MSFT")


def test_missing_forms_key_is_refused(monkeypatch):
    monkeypatch.setattr(gather_data, "get_cik", lambda t: "1")
    monkeypatch.setattr(gather_data, "fetch_company_submissions", lambda c: {})
    assert "US" in consumer_rules.us_filer_error("XYZ")


def test_ticker_is_uppercased(monkeypatch):
    seen = []
    monkeypatch.setattr(gather_data, "get_cik", lambda t: seen.append(t) or "1")
    monkeypatch.setattr(gather_data, "fetch_company_submissions", _subs(["10-K"]))
    assert consumer_rules.us_filer_error(" msft ") is None
    assert seen == ["MSFT"]


def test_limit():
    ten = [f"T{i}" for i in range(10)]
    assert consumer_rules.limit_error(ten[:9], "NEW") is None
    assert "10" in consumer_rules.limit_error(ten, "NEW")
    assert consumer_rules.limit_error(ten, "T3") is None


def test_limit_is_case_insensitive():
    ten = [f"T{i}" for i in range(10)]
    assert consumer_rules.limit_error(ten, "t3") is None
    assert consumer_rules.limit_error([t.lower() for t in ten], "T3") is None
    assert consumer_rules.limit_error(ten, "new") is not None


def test_ticker_limit_constant():
    assert consumer_rules.TICKER_LIMIT == 10
