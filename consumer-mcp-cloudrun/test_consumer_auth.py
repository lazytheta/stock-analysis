"""Login-pagina van de OAuth-brug is instelbaar per omgeving."""


def test_login_page_default_text_unchanged(client, authorize_params):
    html = client.get("/oauth/authorize", params=authorize_params).text
    assert "<h1>LazyTheta MCP</h1>" in html
    assert "lazytheta.io account" in html
    assert '<a href="https://lazytheta.io">lazytheta.io</a>' in html


def test_login_page_uses_brand_env(client, authorize_params, monkeypatch):
    monkeypatch.setenv("MCP_BRAND_NAME", "Moatpicker")
    monkeypatch.setenv("MCP_ACCOUNT_HINT", "Log in met je Moatpicker-account.")
    monkeypatch.setenv("MCP_SIGNUP_HTML", "")
    html = client.get("/oauth/authorize", params=authorize_params).text
    assert "<h1>Moatpicker</h1>" in html
    assert "Moatpicker-account" in html
    assert "lazytheta.io" not in html


def test_brand_name_and_hint_are_escaped(client, authorize_params, monkeypatch):
    monkeypatch.setenv("MCP_BRAND_NAME", "<script>x</script>")
    monkeypatch.setenv("MCP_ACCOUNT_HINT", "a<b")
    html = client.get("/oauth/authorize", params=authorize_params).text
    assert "<script>x</script>" not in html
    assert "&lt;script&gt;" in html
