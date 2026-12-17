import base64
import hashlib
from urllib.parse import parse_qs, urlparse

import pytest
from starlette.testclient import TestClient

from tooly.auth.login import obtain_token
from tooly.auth.server import build_auth_app
from tooly.auth.tokens import TokenSigner

KEY = b"k" * 32
ISSUER = "http://auth.test"
ORDERS = "http://127.0.0.1:8001/mcp"
DOCS = "http://127.0.0.1:8002/mcp"
VERIFIER = "v" * 50
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).rstrip(b"=").decode()
REDIRECT = "http://127.0.0.1/callback"


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def http(clock):
    app = build_auth_app(TokenSigner(KEY), ISSUER, [ORDERS, DOCS], now=clock)
    return TestClient(app, base_url=ISSUER, follow_redirects=False)


def authorize(http, **overrides):
    params = {"response_type": "code", "client_id": "tooly-cli", "redirect_uri": REDIRECT,
              "code_challenge": CHALLENGE, "code_challenge_method": "S256",
              "scope": "orders:read", "resource": ORDERS, "login_as": "ana"}
    params.update(overrides)
    return http.get("/authorize", params=params)


def code_from(reply) -> str:
    assert reply.status_code == 302, reply.text
    return parse_qs(urlparse(reply.headers["location"]).query)["code"][0]


def exchange(http, code, **overrides):
    form = {"grant_type": "authorization_code", "code": code, "code_verifier": VERIFIER,
            "client_id": "tooly-cli", "redirect_uri": REDIRECT, "resource": ORDERS}
    form.update(overrides)
    return http.post("/token", data=form)


def assert_oauth_error(reply, error):
    assert reply.status_code == 400, reply.text
    assert reply.json()["error"] == error


def test_metadata():
    http = TestClient(build_auth_app(TokenSigner(KEY), ISSUER, [ORDERS]), base_url=ISSUER)
    meta = http.get("/.well-known/oauth-authorization-server").json()
    assert meta["issuer"] == ISSUER
    assert meta["authorization_endpoint"] == ISSUER + "/authorize"
    assert meta["token_endpoint"] == ISSUER + "/token"
    assert meta["code_challenge_methods_supported"] == ["S256"]
    assert meta["grant_types_supported"] == ["authorization_code"]


def test_happy_path_token_carries_resource_and_scopes(http, clock):
    reply = exchange(http, code_from(authorize(http)))
    assert reply.status_code == 200
    body = reply.json()
    assert body["token_type"] == "Bearer" and body["scope"] == "orders:read" and body["expires_in"] == 900
    claims = TokenSigner(KEY).verify(body["access_token"], now=clock())
    assert claims.subject == "ana" and claims.resource == ORDERS and claims.scopes == ["orders:read"]


def test_unknown_client(http):
    assert_oauth_error(authorize(http, client_id="stranger"), "invalid_client")


def test_unregistered_redirect_uri(http):
    assert_oauth_error(authorize(http, redirect_uri="http://evil.example/cb"), "invalid_request")


def test_plain_challenge_method_refused(http):
    assert_oauth_error(authorize(http, code_challenge_method="plain"), "invalid_request")


def test_unknown_user(http):
    assert_oauth_error(authorize(http, login_as="mallory"), "invalid_request")


def test_scope_user_may_not_have(http):
    assert_oauth_error(authorize(http, scope="orders:refund"), "invalid_scope")


def test_resource_not_registered(http):
    assert_oauth_error(authorize(http, resource="http://elsewhere.example/mcp"), "invalid_target")


def test_wrong_verifier(http):
    assert_oauth_error(exchange(http, code_from(authorize(http)), code_verifier="w" * 50), "invalid_grant")


def test_code_used_twice(http):
    code = code_from(authorize(http))
    assert exchange(http, code).status_code == 200
    assert_oauth_error(exchange(http, code), "invalid_grant")


def test_code_older_than_60s(http, clock):
    code = code_from(authorize(http))
    clock.t += 61
    assert_oauth_error(exchange(http, code), "invalid_grant")


def test_token_resource_must_match_authorize(http):
    assert_oauth_error(exchange(http, code_from(authorize(http)), resource=DOCS), "invalid_target")


def test_unsupported_grant_type(http):
    assert_oauth_error(exchange(http, code_from(authorize(http)), grant_type="password"), "unsupported_grant_type")


def test_obtain_token_runs_the_whole_flow(http, clock):
    token = obtain_token(http, ISSUER, "sam", ORDERS, "orders:read orders:read:all")
    claims = TokenSigner(KEY).verify(token, now=clock())
    assert claims.subject == "sam" and set(claims.scopes) == {"orders:read", "orders:read:all"}
