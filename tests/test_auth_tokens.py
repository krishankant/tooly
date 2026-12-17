import pytest

from tooly.auth.tokens import TokenSigner, signing_key
from tooly.state import var_dir

KEY = b"k" * 32
RES = "http://127.0.0.1:8001/mcp"


def test_issue_and_verify_round_trip():
    s = TokenSigner(KEY)
    token = s.issue("ana", ["orders:read"], RES, ttl_s=900, now=1000.0)
    claims = s.verify(token, now=1500.0)
    assert claims.subject == "ana" and claims.scopes == ["orders:read"]
    assert claims.resource == RES and claims.expires_at == 1900 and claims.issued_at == 1000


def test_flipped_signature_is_rejected():
    s = TokenSigner(KEY)
    token = s.issue("ana", ["orders:read"], RES, ttl_s=900, now=1000.0)
    last = "A" if token[-1] != "A" else "B"
    assert s.verify(token[:-1] + last, now=1000.0) is None


def test_expired_is_rejected():
    s = TokenSigner(KEY)
    token = s.issue("ana", ["orders:read"], RES, ttl_s=900, now=1000.0)
    assert s.verify(token, now=1901.0) is None


@pytest.mark.parametrize("bad", ["abc", "a.b", "a.b.c", "", "....", "a.b.\u00e9"])
def test_malformed_is_rejected(bad):
    assert TokenSigner(KEY).verify(bad, now=0.0) is None


def test_token_from_another_key_is_rejected():
    token = TokenSigner(b"x" * 32).issue("ana", ["orders:read"], RES, ttl_s=900, now=1000.0)
    assert TokenSigner(KEY).verify(token, now=1000.0) is None


def test_var_dir_blank_is_error(monkeypatch):
    monkeypatch.setenv("TOOLY_VAR", "")
    with pytest.raises(ValueError, match="TOOLY_VAR is set but empty"):
        var_dir()


def test_var_dir_created(monkeypatch, tmp_path):
    monkeypatch.setenv("TOOLY_VAR", str(tmp_path / "state"))
    assert var_dir() == tmp_path / "state" and (tmp_path / "state").is_dir()


def test_signing_key_never_overwritten(monkeypatch, tmp_path):
    monkeypatch.setenv("TOOLY_VAR", str(tmp_path))
    first = signing_key()
    assert len(first) == 32
    assert signing_key() == first
    assert (tmp_path / "auth.key").stat().st_mode & 0o777 == 0o600


def test_issuer_round_trip():
    s = TokenSigner(KEY)
    token = s.issue("ana", ["orders:read"], RES, ttl_s=900, now=1000.0, issuer="http://auth.test")
    assert s.verify(token, now=1000.0).issuer == "http://auth.test"
