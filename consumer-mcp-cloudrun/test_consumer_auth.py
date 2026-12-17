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


def _capture_otp_body(monkeypatch):
    """Call oauth_authorize_magic with a stubbed httpx client; return the posted JSON."""
    import httpx
    from starlette.applications import Starlette
    from starlette.routing import Route
    from starlette.testclient import TestClient

    import mcp_auth

    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon")
    sent = {}

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, json=None, headers=None):
            sent["url"], sent["json"] = url, json
            return httpx.Response(200, json={})

    monkeypatch.setattr(mcp_auth.httpx, "AsyncClient", FakeClient)
    state = mcp_auth.sign_jwt({"type": "auth_state"}, ttl_seconds=600)
    app = Starlette(routes=[
        Route("/oauth/authorize/magic", mcp_auth.oauth_authorize_magic, methods=["POST"]),
    ])
    r = TestClient(app).post("/oauth/authorize/magic",
                             data={"email": "a@b.nl", "state_jwt": state})
    assert r.status_code == 200
    return sent["json"]


def test_magic_link_default_allows_signup(monkeypatch):
    monkeypatch.delenv("MCP_ALLOW_SIGNUP", raising=False)
    body = _capture_otp_body(monkeypatch)
    assert "create_user" not in body
    assert body["email"] == "a@b.nl"


def test_magic_link_signup_disabled_sets_create_user_false(monkeypatch):
    monkeypatch.setenv("MCP_ALLOW_SIGNUP", "false")
    body = _capture_otp_body(monkeypatch)
    assert body["create_user"] is False
