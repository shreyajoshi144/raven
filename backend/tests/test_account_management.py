"""Self-service account controls and review removal."""
from sqlalchemy import func, select

from app.core.db import new_session
from app.models import AnalysisJob, PrReview, User, UserSession
from tests.conftest import create_analysis, new_other_client, register

O = {"Origin": "http://testserver"}
PW = "correct-horse-battery"


def _post(c, path, body):
    return c.post(f"/api/v1{path}", json=body, headers=O)


def _login(app, email, pw):
    from fastapi.testclient import TestClient
    c = TestClient(app, base_url="http://testserver")
    return c, _post(c, "/auth/login", {"email": email, "password": pw})


def test_change_password_needs_the_old_one_and_ends_other_sessions(user_client, app):
    other, r = _login(app, "dev@example.com", PW)
    assert r.status_code == 200
    bad = _post(user_client, "/auth/change-password", {"current_password": "wrong-password", "new_password": "brand-new-secret-1"})
    assert bad.status_code == 403 and bad.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert _post(user_client, "/auth/change-password", {"current_password": PW, "new_password": "short"}).status_code == 422
    assert _post(user_client, "/auth/change-password", {"current_password": PW, "new_password": PW}).status_code == 422
    ok = _post(user_client, "/auth/change-password", {"current_password": PW, "new_password": "brand-new-secret-1"})
    assert ok.status_code == 200
    user_client.headers["X-CSRF-Token"] = user_client.cookies.get("raven_csrf")
    assert user_client.get("/api/v1/me").status_code == 200          # this browser stays signed in
    assert other.get("/api/v1/me").status_code == 401                # the other device is signed out
    assert _login(app, "dev@example.com", PW)[1].status_code == 401
    assert _login(app, "dev@example.com", "brand-new-secret-1")[1].status_code == 200


def test_delete_account_requires_password_and_word_and_removes_everything(user_client, app, gh_fake):
    create_analysis(user_client)
    keeper = new_other_client(app, "keeper@example.com")
    assert _post(user_client, "/auth/delete-account", {"password": "nope-nope-nope", "confirm": "DELETE"}).status_code == 403
    assert _post(user_client, "/auth/delete-account", {"password": PW, "confirm": "delete"}).status_code == 422
    assert _post(user_client, "/auth/delete-account", {"password": PW, "confirm": "DELETE"}).status_code == 200
    assert user_client.get("/api/v1/me").status_code == 401
    with new_session() as db:
        assert db.execute(select(User.email)).scalars().all() == ["keeper@example.com"]
        assert db.execute(select(func.count()).select_from(AnalysisJob)).scalar() == 0
        assert db.execute(select(func.count()).select_from(UserSession)).scalar() == 1
    assert keeper.get("/api/v1/me").status_code == 200
    register(user_client, "dev@example.com")  # the address can be used again


def test_the_only_administrator_cannot_delete_themselves(user_client):
    with new_session() as db:
        db.execute(select(User)).scalar_one().role = "admin"
        db.commit()
    r = _post(user_client, "/auth/delete-account", {"password": PW, "confirm": "DELETE"})
    assert r.status_code == 403 and "only administrator" in r.json()["error"]["message"]


def test_only_the_owner_can_delete_a_saved_review(user_client, app):
    import uuid

    from app.models import Repository
    with new_session() as db:
        u = db.execute(select(User)).scalar_one()
        repo = Repository(owner="o", name="r", full_name="o/r", full_name_lower="o/r", canonical_url="u", default_branch="main")
        db.add(repo)
        db.flush()
        pr = PrReview(owner_id=u.id, repository_id=repo.id, pr_number=1, title="t", pr_state="open", base_sha="a" * 40, head_sha="b" * 40, status="FAILED")
        db.add(pr)
        db.commit()
        rid = str(pr.id)
    stranger = new_other_client(app, "stranger@example.com")
    assert stranger.delete(f"/api/v1/pr-reviews/{rid}", headers=O).status_code == 404
    assert user_client.delete(f"/api/v1/pr-reviews/{rid}", headers=O).status_code == 204
    assert user_client.delete(f"/api/v1/pr-reviews/{uuid.uuid4()}", headers=O).status_code == 404


def test_forgot_password_says_whether_this_server_can_send_mail(client):
    r = _post(client, "/auth/forgot-password", {"email": "nobody@example.com"})
    assert r.status_code == 200 and r.json()["email_enabled"] is True  # test mode keeps an outbox
