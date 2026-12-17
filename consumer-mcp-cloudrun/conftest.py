"""Gedeelde fixtures voor de consumer-MCP-tests (Moatpicker).

Zet de repo-root op sys.path zodat `import mcp_auth` werkt en levert een
minimale Starlette-app met de OAuth-routes van de gedeelde auth-brug.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))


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
