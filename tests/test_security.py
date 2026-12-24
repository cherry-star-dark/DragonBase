from app import security


def test_password_hashing_and_verification():
    password = "DragonBase-Local-Strong-Pass-2026"
    encoded = security.hash_password(password)
    assert encoded.startswith("pbkdf2_sha256$")
    assert security.verify_password(password, encoded)
    assert not security.verify_password("wrong-password", encoded)


def test_password_minimum_length():
    try:
        security.hash_password("short")
    except ValueError as exc:
        assert "12 caracteres" in str(exc)
    else:
        raise AssertionError("Short password unexpectedly accepted")


def test_signed_tokens_bind_to_project_and_expire(monkeypatch):
    secret = "a" * 64
    token = security.issue_token({"sub": "user-1", "project_id": "project-1"}, secret, 60)
    claims = security.verify_token(token, secret, audience_project="project-1")
    assert claims["sub"] == "user-1"
    try:
        security.verify_token(token, secret, audience_project="other-project")
    except ValueError:
        pass
    else:
        raise AssertionError("Token accepted for another project")
    try:
        security.verify_token(token, "b" * 64)
    except ValueError:
        pass
    else:
        raise AssertionError("Token accepted with a different signing secret")


def test_api_key_hashing_and_project_runtime_credentials():
    pepper = "p" * 64
    key = security.new_api_key("public")
    assert key.startswith("dbp_live_")
    assert security.digest_secret(key, pepper) != security.digest_secret("different", pepper)
    role, password = security.derive_runtime_password("r" * 64, "12345678-1234-1234-1234-123456789abc")
    assert role == "db_runtime_1234567812341234"
    assert len(password) >= 40
