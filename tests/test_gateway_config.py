from pathlib import Path

import pytest

from tooly.gateway.config import ConfigError, Limits, Team, allowed, load_config, team_of

OPS = Path(__file__).parents[1] / "ops" / "tooly.toml"
BASE = '''
resource = "http://127.0.0.1:8010/mcp"
[upstreams.orders]
url = "http://127.0.0.1:8001/mcp"
[teams.support]
users = ["sam"]
tools = ["orders.*"]
'''


def write(tmp_path, text: str) -> Path:
    p = tmp_path / "gw.toml"
    p.write_text(text)
    return p


def test_loads_ops_config():
    config = load_config(OPS)
    assert set(config.upstreams) == {"orders", "docs", "tickets", "inventory", "vendor"}
    assert config.upstreams["vendor"].trust == "third-party" and config.upstreams["vendor"].url is None
    assert config.teams["support"].users == frozenset({"sam"})
    assert config.teams["support"].tools == ("orders.*", "tickets.*", "docs.*", "inventory.*", "vendor.*")
    assert config.teams["storefront"].users == frozenset({"ana", "ben"})
    assert config.teams["storefront"].tools == ("orders.lookup_order", "orders.list_orders", "docs.*", "inventory.*")
    assert team_of(config, "ana").name == "storefront" and team_of(config, "zoe") is None
    assert config.max_result_chars == 4000


def test_user_in_two_teams_is_error(tmp_path):
    with pytest.raises(ConfigError, match="sam"):
        load_config(write(tmp_path, BASE + '[teams.other]\nusers = ["sam"]\ntools = ["orders.*"]\n'))


def test_allow_pattern_naming_unknown_upstream_is_error(tmp_path):
    with pytest.raises(ConfigError, match=r"teams\.support\.tools"):
        load_config(write(tmp_path, BASE.replace('tools = ["orders.*"]', 'tools = ["billing.*"]')))


def test_upstream_with_both_url_and_command_is_error(tmp_path):
    with pytest.raises(ConfigError, match=r"upstreams\.orders"):
        load_config(write(tmp_path, BASE.replace('url = "http://127.0.0.1:8001/mcp"',
                                                 'url = "http://127.0.0.1:8001/mcp"\ncommand = ["x"]')))


@pytest.mark.parametrize("old,new,key", [
    ('url = "http://127.0.0.1:8001/mcp"', 'url = ""', "upstreams.orders.url"),
    ('users = ["sam"]', "users = []", "teams.support.users"),
    ('resource = "http://127.0.0.1:8010/mcp"', 'resource = "http://127.0.0.1:8010/mcp"\nmax_result_chars = 0',
     "max_result_chars"),
])
def test_blank_or_missing_fields_are_errors_naming_the_key(tmp_path, old, new, key):
    with pytest.raises(ConfigError, match=key.replace(".", r"\.")):
        load_config(write(tmp_path, BASE.replace(old, new)))


TEAM = Team("t", frozenset({"u"}), ("orders.*", "docs.search_policies"), Limits(None, {}))


@pytest.mark.parametrize("name,expected", [
    ("orders.lookup_order", True),
    ("orders.lookup_order.extra", True),   # the pattern allows it; the upstream then has no such tool
    ("docs.search_policies", True),
    ("docs.search", False),
    ("ordersx.lookup_order", False),
    ("orders.", False),
    (".lookup_order", False),
    ("lookup_order", False),
    ("", False),
    ("Orders.lookup_order", False),
    ("DOCS.search_policies", False),
])
def test_allowed_patterns(name, expected):
    assert allowed(TEAM, name) is expected


@pytest.mark.parametrize("value", ["0", "-1", '"5"', "1.5", '""'])
@pytest.mark.parametrize("where", ["calls_per_minute = {v}", 'per_tool = {{ "orders.lookup_order" = {v} }}'])
def test_bad_limits_are_errors(tmp_path, value, where):
    text = BASE + "[teams.support.limits]\n" + where.format(v=value) + "\n"
    with pytest.raises(ConfigError, match=r"teams\.support\.limits"):
        load_config(write(tmp_path, text))


def test_good_limits_load(tmp_path):
    text = BASE + '[teams.support.limits]\ncalls_per_minute = 60\nper_tool = { "orders.lookup_order" = 5 }\n'
    limits = load_config(write(tmp_path, text)).teams["support"].limits
    assert (limits.calls_per_minute, limits.per_tool) == (60, {"orders.lookup_order": 5})


def test_per_tool_limit_must_name_an_allowed_tool(tmp_path):
    text = BASE + '[teams.support.limits]\nper_tool = { "docs.search_policies" = 5 }\n'
    with pytest.raises(ConfigError, match=r"teams\.support\.limits"):
        load_config(write(tmp_path, text))


@pytest.mark.parametrize("command, ok", [
    (["uvx", "pkg"], False), (["npx", "-y", "pkg"], False), (["uvx", "pkg>=1"], False),
    (["npx", "-y", "@acme/pkg@latest"], False), (["uvx", "--from", "pkg", "cmd"], False),
    (["uvx", "pkg==1.2.3"], True), (["npx", "-y", "@acme/pkg@1.2.3"], True),
    (["uvx", "--from", "pkg==1.2.3", "cmd"], True), (["/usr/local/bin/uvx", "pkg"], False),
    (["python", "-m", "x"], True),
])
def test_unpinned_uvx_and_npx_are_errors(tmp_path, command, ok):
    text = BASE + f"[upstreams.vendor]\ncommand = {command!r}\n".replace("'", '"')
    if ok:
        assert load_config(write(tmp_path, text)).upstreams["vendor"].command == tuple(command)
    else:
        with pytest.raises(ConfigError, match=r"upstreams\.vendor\.command: pin an exact package version"):
            load_config(write(tmp_path, text))


@pytest.mark.parametrize("key", ["A=B", "1X", "", "SP ACE", "-x"])
def test_env_keys_must_be_names(tmp_path, key):
    text = BASE + f'[upstreams.vendor]\ncommand = ["python", "-m", "x"]\nenv = {{ "{key}" = "v" }}\n'
    with pytest.raises(ConfigError, match=r"upstreams\.vendor\.env"):
        load_config(write(tmp_path, text))


def test_upstream_with_env_keeps_its_name():
    config = load_config(OPS)
    assert all(upstream.name == key for key, upstream in config.upstreams.items())
    assert config.upstreams["vendor"].env == {"ACME_REGION": "eu"}
