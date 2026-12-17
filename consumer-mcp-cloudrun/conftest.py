"""Gedeelde fixtures voor de consumer-MCP-tests (Moatpicker).

Zet de repo-root op sys.path zodat `import mcp_auth` werkt en levert een
minimale Starlette-app met de OAuth-routes van de gedeelde auth-brug.

consumer_handler.py doet `import mcp_handler` en hoort dan LazyTheta's
dispatcher te krijgen (in de Docker-image staat die naast consumer_handler).
notes-mcp-cloudrun heeft een eigen `mcp_handler.py`; wie als eerste in
sys.modules staat zou anders winnen. Daarom laden we beide bestanden hier
expliciet per pad, met een tijdelijke sys.modules-wissel (zelfde patroon als
lazytheta-mcp-cloudrun/conftest.py). consumer_handler houdt daarna zelf een
verwijzing naar de juiste mcp_handler-module; alleen de unieke naam
`consumer_handler` blijft in sys.modules staan.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))

_LAZYTHETA_HANDLER = REPO_ROOT / "lazytheta-mcp-cloudrun" / "mcp_handler.py"


def _load_consumer_handler():
    if "consumer_handler" in sys.modules:
        return sys.modules["consumer_handler"]
    saved = sys.modules.pop("mcp_handler", None)
    try:
        spec = importlib.util.spec_from_file_location("mcp_handler", _LAZYTHETA_HANDLER)
        handler = importlib.util.module_from_spec(spec)
        sys.modules["mcp_handler"] = handler
        spec.loader.exec_module(handler)

        spec = importlib.util.spec_from_file_location(
            "consumer_handler", HERE / "consumer_handler.py")
        consumer = importlib.util.module_from_spec(spec)
        sys.modules["consumer_handler"] = consumer
        try:
            spec.loader.exec_module(consumer)
        except BaseException:
            sys.modules.pop("consumer_handler", None)
            raise
        return consumer
    finally:
        if saved is None:
            sys.modules.pop("mcp_handler", None)
        else:
            sys.modules["mcp_handler"] = saved


# Zonder consumer_handler.py (vóór de implementatie) faalt de import in de
# testfile zelf luid; de overige consumer-tests blijven dan draaien.
if (HERE / "consumer_handler.py").exists():
    _load_consumer_handler()


_main_module = None


def _load_main():
    """consumer-mcp-cloudrun/main.py als `main`, zonder sys.modules te vervuilen."""
    global _main_module
    if _main_module is None:
        saved = sys.modules.pop("main", None)
        try:
            spec = importlib.util.spec_from_file_location("main", HERE / "main.py")
            module = importlib.util.module_from_spec(spec)
            sys.modules["main"] = module
            spec.loader.exec_module(module)
            _main_module = module
        finally:
            if saved is None:
                sys.modules.pop("main", None)
            else:
                sys.modules["main"] = saved
    return _main_module


@pytest.fixture(autouse=True)
def _own_main():
    """`import main` levert in deze map de consumer-service, per test."""
    mine = _load_main()
    previous = sys.modules.get("main")
    sys.modules["main"] = mine
    try:
        yield
    finally:
        if previous is None:
            sys.modules.pop("main", None)
        else:
            sys.modules["main"] = previous


@pytest.fixture(autouse=True)
def _set_jwt_key(monkeypatch):
    monkeypatch.setenv("JWT_SIGNING_KEY", "test-key-not-for-production")


@pytest.fixture
def authorize_params():
    """Geldige /oauth/authorize-parameters (geregistreerde client + PKCE)."""
    from mcp_auth import sign_jwt

    client_id = sign_jwt(
        {"type": "client", "redirect_uris": ["https://claude.ai/cb"]},
        ttl_seconds=3600,
    )
    return {
        "redirect_uri": "https://claude.ai/cb",
        "code_challenge": "abc123",
        "code_challenge_method": "S256",
        "client_id": client_id,
        "state": "claude-state-xyz",
    }


@pytest.fixture
def client():
    from starlette.applications import Starlette
    from starlette.routing import Route
    from starlette.testclient import TestClient

    import mcp_auth

    app = Starlette(routes=[
        Route("/oauth/authorize", mcp_auth.oauth_authorize, methods=["GET"]),
    ])
    return TestClient(app)


@pytest.fixture
def mock_store(monkeypatch):
    """config_store + Supabase-client van mcp_server vervangen door mocks."""
    import mcp_server

    store = MagicMock()
    monkeypatch.setattr(mcp_server, "config_store", store)
    monkeypatch.setattr(mcp_server, "get_supabase_client", lambda: MagicMock())
    return store


@pytest.fixture
def mock_base_config(monkeypatch):
    """build_base_config zonder EDGAR: een minimale feitenconfig."""
    import mcp_server

    def fake(ticker, stock_price=0):
        return {"ticker": ticker.upper(), "company": f"{ticker.upper()} Inc."}

    monkeypatch.setattr(mcp_server.gather_data, "build_base_config", fake)
    return fake
