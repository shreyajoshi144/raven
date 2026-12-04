"""Regressions for defects found by the pre-deployment audit."""
from tests.test_sprint1 import run

BASE = {"app/__init__.py": "", "app/lib.py": "def helper(x):\n    return x\n\n\ndef other():\n    return 1\n",
        "app/main.py": "from app.lib import helper\n\n\ndef go():\n    return helper(1)\n"}
REMOVED = "def other():\n    return 1\n"


def _drift(user_client, gh_fake, head_main: str):
    a1 = run(user_client, gh_fake, BASE, "b" * 40)
    a2 = run(user_client, gh_fake, {**BASE, "app/lib.py": REMOVED, "app/main.py": head_main}, "c" * 40)
    d = user_client.get(f"/api/v1/analyses/{a2}/architecture/drift").json()
    assert a1 and d["available"]
    return next(f for f in d["findings"] if f["kind"] == "breaking_symbol_removed")


def test_removed_function_still_called_by_an_edited_file_is_high(user_client, gh_fake):
    # the caller was ALSO modified in the change, but still calls the removed function: this breaks at runtime
    f = _drift(user_client, gh_fake, "from app.lib import helper\n\n\ndef go():\n    print('edited')\n    return helper(1)\n")
    assert f["severity"] == "high"


def test_removed_function_whose_caller_was_updated_is_low(user_client, gh_fake):
    f = _drift(user_client, gh_fake, "def go():\n    return 1\n")
    assert f["severity"] == "low"


def test_validation_errors_are_plain_sentences(client):
    r = client.post("/api/v1/auth/register", json={"email": "", "password": ""}, headers={"Origin": "http://testserver"})
    msg = r.json()["error"]["message"]
    assert r.status_code == 422 and msg == "Enter your email address. Enter your password."
    assert "String should" not in client.post("/api/v1/auth/login", json={}, headers={"Origin": "http://testserver"}).text


def test_weak_password_and_markup_email_are_rejected(client):
    for body in ({"email": "a@example.com", "password": "aaaaaaaaaa"}, {"email": "<script>@x.co", "password": "correct-horse-battery"}):
        assert client.post("/api/v1/auth/register", json=body, headers={"Origin": "http://testserver"}).status_code == 422


def test_missing_pull_request_is_not_reported_as_missing_repository(user_client, gh_fake):
    r = user_client.post("/api/v1/pr-reviews", json={"url": "https://github.com/owner/sample/pull/999999"}, headers={"Origin": "http://testserver"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "PR_NOT_FOUND"


def test_core_config_is_configuration_not_business_logic():
    from app.services.areas import area_of
    assert area_of("app/core/config.py") == "config" and area_of("app/core/engine.py") == "logic"


def test_compose_passes_every_operator_limit_to_the_containers():
    from pathlib import Path
    compose = (Path(__file__).resolve().parents[2] / "docker-compose.yml").read_text()
    for name in ("DAILY_ANALYSES", "DAILY_QUESTIONS", "DAILY_LLM_TOKENS", "DAILY_SPEND_USD", "RL_READ_PER_MINUTE", "RL_WRITE_PER_MINUTE", "ANSWER_CACHE_ENABLED",
                 "ANSWER_CACHE_TTL_HOURS", "LOGIN_MAX_ATTEMPTS", "ANALYSES_PER_HOUR", "CHAT_PER_MINUTE", "SESSION_TTL_HOURS", "SMTP_STARTTLS"):
        assert f"{name}: ${{{name}" in compose, name


def test_null_characters_and_broken_json_are_bad_input_not_server_errors(user_client):
    h = {"Origin": "http://testserver"}
    bad_login = user_client.post("/api/v1/auth/login", json={"email": "a\u0000@example.com", "password": "x"}, headers=h)
    bad_name = user_client.post("/api/v1/auth/register", json={"email": "n@example.com", "password": "correct-horse-battery", "display_name": "a\u0000b"}, headers=h)
    for r in (bad_login, bad_name):
        assert r.status_code == 422 and "not allowed" in r.json()["error"]["message"]
    r = user_client.post("/api/v1/auth/login", content=b"{{", headers={**h, "Content-Type": "application/json"})
    assert r.status_code == 422 and r.json()["error"]["message"] == "The request body is not valid JSON."


def test_sign_in_limit_holds_when_the_client_address_changes(user_client, app, monkeypatch):
    from fastapi.testclient import TestClient

    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "login_max_attempts", 2)
    codes = [TestClient(app, base_url="http://testserver", client=(f"10.0.0.{i}", 1)).post(
        "/api/v1/auth/login", json={"email": "dev@example.com", "password": "wrong-password"}, headers={"Origin": "http://testserver"}).status_code for i in range(25)]
    assert codes[0] == 401 and codes[-1] == 429


def test_two_factor_setup_needs_the_password(user_client):
    h = {"Origin": "http://testserver"}
    assert user_client.post("/api/v1/auth/2fa/setup", json={"password": "wrong-password"}, headers=h).status_code == 403
    assert user_client.post("/api/v1/auth/2fa/setup", json={"password": "correct-horse-battery"}, headers=h).status_code == 200


def test_a_pull_request_with_nothing_readable_is_not_called_routine():
    from app.services import pr_review
    assert pr_review._verdict([], 0)["level"] == "not_checked"
    assert pr_review._verdict([], 3)["level"] == "quick_look"
