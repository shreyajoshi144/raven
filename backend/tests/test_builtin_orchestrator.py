"""ORCHESTRATOR=builtin performs the n8n workflows' steps inside Raven."""
import threading
import time

import pytest

from app.core.config import Settings, get_settings
from app.services import builtin_orchestrator
from app.services.orchestrator import Orchestrator
from tests.conftest import create_analysis, run_next_task
from tests.fakes import FakeLLM

O = {"Origin": "http://testserver"}


@pytest.fixture()
def builtin(app, monkeypatch):
    from app.api.deps import orchestrator_dep
    monkeypatch.setattr(get_settings(), "orchestrator", "builtin")
    monkeypatch.setattr(builtin_orchestrator, "POLL_SECONDS", 0.05)
    app.dependency_overrides[orchestrator_dep] = lambda: Orchestrator(get_settings())


def _drive(client, aid, gh_fake, until, timeout=60):
    """Act as the worker while the built-in orchestrator runs in its threads."""
    end = time.time() + timeout
    while time.time() < end:
        run_next_task(gh_fake, FakeLLM())
        body = client.get(f"/api/v1/analyses/{aid}").json()
        if body["status"] == until and not builtin_orchestrator._running:
            return body
        time.sleep(0.05)
    raise AssertionError(f"still {body['status']}; running={builtin_orchestrator._running}")


def test_an_analysis_finishes_with_documentation_and_answers_without_n8n(builtin, user_client, gh_fake):
    aid = create_analysis(user_client).json()["analysis_id"]
    _drive(user_client, aid, gh_fake, "READY")
    assert user_client.get(f"/api/v1/analyses/{aid}/docs").status_code == 200
    r = user_client.post(f"/api/v1/analyses/{aid}/chat", json={"message": "Where are the API routes?"}, headers=O)
    assert r.status_code == 200 and r.json()["answer"]["content"]


def test_the_same_job_is_not_run_twice(monkeypatch):
    release, started = threading.Event(), []
    monkeypatch.setattr(builtin_orchestrator, "_analysis", lambda *a: (started.append(1), release.wait(5)))
    payload = {"analysis_id": "00000000-0000-0000-0000-000000000001"}
    for _ in range(3):
        assert builtin_orchestrator.start("raven_repository_analysis", payload, get_settings())
    release.set()
    for t in [t for t in threading.enumerate() if t.name == "raven-orchestrator"]:
        t.join(5)
    assert len(started) == 1 and not builtin_orchestrator._running


def test_production_needs_no_n8n_settings_in_builtin_mode():
    s = Settings(app_env="production", orchestrator="builtin", database_url="postgresql://u:p@h/d", app_secret_key="a" * 40,
                 internal_service_secret="b" * 40, n8n_base_url="", n8n_webhook_secret="", n8n_encryption_key="")
    assert s.orchestrator == "builtin" and Orchestrator(s).health() == {"reachable": True, "mode": "builtin"}


def test_a_step_that_keeps_failing_marks_the_analysis_failed(builtin, user_client, gh_fake, monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("database hiccup")
    monkeypatch.setattr(builtin_orchestrator.jobsvc, "internal_dispatch", broken)
    monkeypatch.setattr(builtin_orchestrator.time, "sleep", lambda _s: None)
    aid = create_analysis(user_client).json()["analysis_id"]
    for t in [t for t in threading.enumerate() if t.name == "raven-orchestrator"]:
        t.join(10)
    body = user_client.get(f"/api/v1/analyses/{aid}").json()
    assert body["status"] == "FAILED"
