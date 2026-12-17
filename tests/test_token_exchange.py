import pytest
from starlette.testclient import TestClient

from tooly.auth.exchange import ACCESS_TOKEN_TYPE, EXCHANGE_GRANT, ExchangeError, exchange_token
from tooly.auth.server import build_auth_app
from tooly.auth.tokens import TokenSigner, gateway_secret

KEY = b"k" * 32
ISSUER = "http://auth.test"
GATEWAY = "http://127.0.0.1:8010/mcp"
ORDERS = "http://127.0.0.1:8001/mcp"
SECRET = "s3cret-for-tests"


class Clock:
    t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def http(clock):
    app = build_auth_app(TokenSigner(KEY), ISSUER, [ORDERS, GATEWAY], now=clock,
                         gateway_resource=GATEWAY, gateway_secret=SECRET)
    return TestClient(app, base_url=ISSUER)


def ana_for_gateway(ttl=900, now=1000.0, resource=GATEWAY, issuer=ISSUER) -> str:
    return TokenSigner(KEY).issue("ana", ["orders:read"], resource, ttl, now, issuer=issuer)


def form(**overrides) -> dict:
    data = {"grant_type": EXCHANGE_GRANT, "subject_token": ana_for_gateway(),
            "subject_token_type": ACCESS_TOKEN_TYPE, "resource": ORDERS,
            "client_id": "tooly-gateway", "client_secret": SECRET}
    data.update(overrides)
    return {k: v for k, v in data.items() if v is not None}


def test_exchange_gives_upstream_audience_same_subject(http, clock):
    reply = http.post("/token", data=form())
    assert reply.status_code == 200, reply.text
    body = reply.json()
    assert body["issued_token_type"] == ACCESS_TOKEN_TYPE and body["token_type"] == "Bearer"
    claims = TokenSigner(KEY).verify(body["access_token"], clock.t)
    assert (claims.subject, claims.resource, claims.scopes, claims.issuer) == ("ana", ORDERS, ["orders:read"], ISSUER)


def test_exchanged_token_never_outlives_subject(http, clock):
    clock.t = 1800.0                      # the subject token (issued at 1000, ttl 900) has 100 s left
    body = http.post("/token", data=form()).json()
    assert body["expires_in"] == 100
    assert TokenSigner(KEY).verify(body["access_token"], 1899.0) is not None
    assert TokenSigner(KEY).verify(body["access_token"], 1900.0) is None


@pytest.mark.parametrize("overrides,error", [
    ({"client_secret": "wrong"}, "invalid_client"),
    ({"client_secret": None}, "invalid_client"),
    ({"client_secret": "s3cret-for-testé"}, "invalid_client"),
    ({"client_id": "tooly-cli"}, "invalid_client"),
    ({"subject_token": ana_for_gateway(resource=ORDERS)}, "invalid_grant"),       # not a gateway token
    ({"subject_token": ana_for_gateway(now=0.0, ttl=10)}, "invalid_grant"),       # expired
    ({"subject_token": ana_for_gateway(issuer="http://evil.test")}, "invalid_grant"),
    ({"subject_token": "garbage"}, "invalid_grant"),
    ({"subject_token": "a.b.é"}, "invalid_grant"),
    ({"subject_token": None}, "invalid_request"),
    ({"subject_token_type": "urn:ietf:params:oauth:token-type:id_token"}, "invalid_request"),
    ({"resource": "http://127.0.0.1:9999/mcp"}, "invalid_target"),
    ({"resource": GATEWAY}, "invalid_target"),                                     # no token for itself
    ({"grant_type": "client_credentials"}, "unsupported_grant_type"),
])
def test_exchange_refusals_are_400_with_codes(http, overrides, error):
    reply = http.post("/token", data=form(**overrides))
    assert reply.status_code == 400, reply.text
    assert reply.json()["error"] == error and "access_token" not in reply.json()


def test_without_a_gateway_configured_exchange_is_unsupported(clock):
    http = TestClient(build_auth_app(TokenSigner(KEY), ISSUER, [ORDERS], now=clock), base_url=ISSUER)
    assert http.post("/token", data=form()).json()["error"] == "unsupported_grant_type"


def test_exchange_token_client_returns_token_and_expiry(http, clock):
    token, expires_at = exchange_token(http, ISSUER, ana_for_gateway(), ORDERS, SECRET, now=clock)
    assert TokenSigner(KEY).verify(token, clock.t).resource == ORDERS and expires_at == 1900.0


def test_exchange_token_client_raises_on_refusal(http):
    with pytest.raises(ExchangeError, match="invalid_grant"):
        exchange_token(http, ISSUER, "garbage", ORDERS, SECRET)


def test_gateway_secret_is_created_once_owner_only(monkeypatch, tmp_path):
    monkeypatch.setenv("TOOLY_VAR", str(tmp_path))
    first = gateway_secret()
    assert first == gateway_secret() and len(first) >= 32
    assert (tmp_path / "gateway.secret").stat().st_mode & 0o777 == 0o600


def test_audience_names_the_resource_too(http, clock):
    # RFC 8693 2.1 has both `resource` (a URI) and `audience` (a logical name); some gateways send only audience.
    reply = http.post("/token", data=form(resource=None, audience=ORDERS))
    assert reply.status_code == 200, reply.text
    assert TokenSigner(KEY).verify(reply.json()["access_token"], clock()).resource == ORDERS


@pytest.mark.parametrize("extra", [{"audience": GATEWAY}, {"audience": "http://elsewhere/mcp"},
                                   {"audience": ORDERS + "x"}])
def test_resource_and_audience_must_agree(http, extra):
    reply = http.post("/token", data=form(**extra))      # resource=ORDERS, audience something else
    assert reply.status_code == 400 and reply.json()["error"] == "invalid_target"


def test_audience_cannot_name_the_gateway(http):
    reply = http.post("/token", data=form(resource=None, audience=GATEWAY))
    assert reply.status_code == 400 and reply.json()["error"] == "invalid_target"
