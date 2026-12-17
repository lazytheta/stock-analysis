"""Rooktests voor de Moatpicker-service (main.py): routes en auth-poort."""

import pytest
from starlette.testclient import TestClient


@pytest.fixture
def client():
    import main

    return TestClient(main.app)


def test_main_is_consumer_service():
    import consumer_handler
    import main

    assert main.consumer_mcp_endpoint is consumer_handler.consumer_mcp_endpoint


def test_health(client):
    assert client.get("/health").json() == {"status": "ok", "service": "moatpicker-mcp"}


def test_mcp_without_token_is_401_with_resource_metadata(client):
    r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert r.status_code == 401
    assert "oauth-protected-resource" in r.headers["www-authenticate"]


def test_oauth_discovery_routes_present(client):
    for path in ("/.well-known/oauth-authorization-server",
                 "/.well-known/oauth-protected-resource"):
        assert client.get(path).status_code == 200


def test_create_app_refuses_lazytheta_supabase_project(monkeypatch):
    import main

    monkeypatch.setenv("SUPABASE_URL", "https://dacmqkjvofqqjfsfrtlp.supabase.co")
    with pytest.raises(RuntimeError, match="LazyTheta"):
        main.create_app()


def test_create_app_accepts_moatpicker_supabase_project(monkeypatch):
    import main

    monkeypatch.setenv("SUPABASE_URL", "https://pkikwcafzbyonuugtbvj.supabase.co")
    assert main.create_app() is not None
