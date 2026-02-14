from app.ad_auth import _normalize_username
from app.config import Settings


def test_parse_ldap_servers():
    settings = Settings(ldap_servers="a:389,b:1389,c")
    assert settings.parsed_ldap_servers() == [("a", 389), ("b", 1389), ("c", 389)]


def test_normalize_username_variants():
    result = set(_normalize_username("KINGSTAR\\alice"))
    assert "alice" in result
    assert "alice@kingstar.com" in result


def test_parse_local_users():
    settings = Settings(local_users="admin:123,ops:sha256$abcd")
    assert settings.parsed_local_users() == {"admin": "123", "ops": "sha256$abcd"}


def test_auth_mode_normalized_and_switch():
    settings = Settings(auth_mode=" AD ")
    assert settings.auth_mode_normalized() == "ad"
    assert settings.is_provider_enabled("ad") is True
    assert settings.is_provider_enabled("local") is False
