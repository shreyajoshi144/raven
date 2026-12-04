from sqlalchemy import select

from app.core.db import new_session
from app.models import AnalysisFile
from app.services import file_ai
from app.services.explain import explain_file
from tests.conftest import new_other_client
from tests.test_sprint1 import run

LAUNCHER = '''"""One-command launcher. Starts the API and opens the browser."""
import os, subprocess, sys, time, webbrowser
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).parent
PORT = int(os.environ.get("PORT", 7860))
if not (ROOT / ".env").exists():
    sys.exit(1)
backend = subprocess.Popen([sys.executable, "-m", "uvicorn", "deploy.space_app:app", "--port", str(PORT)])
for _ in range(30):
    with urlopen("http://localhost/health") as r:
        break
webbrowser.open("http://localhost")
backend.wait()
'''
SERVICE = '''class MetricsService:
    def __init__(self, repository=None):
        self.repository = repository

    def get_overview(self, user_id=None):
        try:
            totals = self.repository.analytics.get_totals(user_id=user_id)
            return {"total_reports": totals, "total_sources": 1}
        except Exception:
            return {}
'''
FILES = {"start.py": LAUNCHER, "deploy/__init__.py": "", "deploy/space_app.py": '''from fastapi import FastAPI
from services.metrics_service import MetricsService

app = FastAPI()


@app.get("/health")
def health():
    """Report that the server is alive."""
    return {"ok": True}
''', "services/__init__.py": "", "services/metrics_service.py": SERVICE,
         "README.md": "# Demo\n\nDemo is a small research assistant that answers questions and keeps score of how good each answer was.\n",
         "scripts/seed.py": "if __name__ == '__main__':\n    print('seed')\n"}


def test_launcher_is_recognised_with_its_steps_in_order():
    d = explain_file("start.py", LAUNCHER)
    assert d["category"] == "Launcher: starts the project" and d["purpose_source"] == "author" and d["run"] == ["python start.py"]
    text = " | ".join(s["text"] for s in d["steps"])
    order = ["Checks that `.env` exists", "Starts the web server for `deploy.space_app:app` with uvicorn", "health check", "web browser", "Keeps running"]
    assert all(o in text for o in order) and sorted(order, key=text.index) == order
    assert {"name": "PORT", "line": 7} in d["env"]


def test_undocumented_class_is_described_from_what_it_does():
    d = explain_file("services/metrics_service.py", SERVICE)
    m = next(m for m in d["classes"][0]["methods"] if m["name"].endswith("get_overview"))
    joined = " ".join(m["detail"])
    assert "get totals" in joined and "total reports, total sources" in joined and "Handles errors" in joined and m["source"] == "code"
    assert "get_overview" in d["purpose"] and d["purpose_source"] == "code"


def test_never_invents_and_survives_bad_input():
    assert "could not parse" in explain_file("x.py", "def (:").get("purpose", "")
    assert explain_file("logo.bin", None)["category"] == "Not stored"
    assert explain_file("web/a.js", "export function loadUsers() { return fetch('/api/users') }")["endpoints"][0]["route"] == "CALL /api/users"


def test_project_guide_finds_the_real_start_file_and_endpoints(user_client, gh_fake, app):
    aid = run(user_client, gh_fake, FILES, "b" * 40)
    g = user_client.get(f"/api/v1/analyses/{aid}/project-guide").json()
    assert g["entry_points"][0]["path"] == "start.py" and "launches" in g["entry_points"][0]["why"]
    assert any(e["path"] == "deploy/space_app.py" and "`start.py` starts it" in e["why"] for e in g["entry_points"])
    assert all(e["path"] != "scripts/seed.py" for e in g["entry_points"][:2])
    assert g["about"].startswith("Demo is a small research assistant") and any(e["route"] == "GET /health" for e in g["endpoints"])
    assert any(p["area"] == "start" for p in g["parts"])
    m = user_client.get(f"/api/v1/analyses/{aid}/map").json()
    assert next(f for f in m["files"] if f["path"] == "start.py")["area"] == "start"
    fg = user_client.get(f"/api/v1/analyses/{aid}/file-guide", params={"path": "deploy/space_app.py"}).json()
    assert fg["depends_on"] == ["services/metrics_service.py"] and fg["endpoints"][0]["summary"] == "Report that the server is alive."
    assert user_client.get(f"/api/v1/analyses/{aid}/file-guide", params={"path": "nope.py"}).status_code == 404
    other = new_other_client(app, "other@example.com")
    assert other.get(f"/api/v1/analyses/{aid}/project-guide").status_code == 404
    assert other.get(f"/api/v1/analyses/{aid}/file-guide", params={"path": "start.py"}).status_code == 404


def test_ai_walkthrough_without_a_provider_is_a_clear_error(user_client, gh_fake):
    aid = run(user_client, gh_fake, FILES, "b" * 40)
    r = user_client.post(f"/api/v1/analyses/{aid}/file-guide/ai", params={"path": "start.py"}, json={}, headers={"Origin": "http://testserver"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "LLM_NOT_CONFIGURED"


def test_ai_walkthrough_is_validated_cached_and_skips_secret_files(user_client, gh_fake, monkeypatch):
    from app.core.config import get_settings
    from app.models import AnalysisJob, User

    aid = run(user_client, gh_fake, FILES, "b" * 40)
    calls = {"n": 0}

    class Fake:
        class budget:
            input_tokens = 10
            output_tokens = 5
        model = "fake-model"

        def __init__(self, *a, **k):
            pass

        def structured(self, schema, system, user, **kw):
            calls["n"] += 1
            out = schema(summary="It launches things.", how_it_works=["checks", "starts"], parts=[{"name": "top", "start_line": 1, "end_line": 3, "explanation": "docstring"}])
            assert kw["semantic_check"](out) is None
            assert kw["semantic_check"](schema(summary="x", parts=[{"name": "bad", "start_line": 1, "end_line": 999, "explanation": "y"}]))
            return out

    monkeypatch.setattr(file_ai, "StructuredLLM", Fake)
    monkeypatch.setattr(file_ai, "build_provider", lambda s: None)
    s = get_settings().model_copy(update={"llm_api_key": "k" * 20, "llm_model": "m"})
    with new_session() as db:
        job, user = db.execute(select(AnalysisJob)).scalar_one(), db.execute(select(User)).scalar_one()
        f = db.execute(select(AnalysisFile).where(AnalysisFile.path == "start.py")).scalar_one()
        first = file_ai.explain_with_ai(db, user, job, f, s)
        again = file_ai.explain_with_ai(db, user, job, f, s)
        assert first["cached"] is False and again["cached"] is True and calls["n"] == 1 and first["parts"][0]["name"] == "top"
        f.has_secret_like = True
        try:
            file_ai.explain_with_ai(db, user, job, f, s)
            raise AssertionError("secret-bearing files must not be sent")
        except Exception as exc:
            assert getattr(exc, "code", "") == "INVALID_STATE"


def test_structural_questions_are_answered_from_the_code_without_a_model(user_client, orch, gh_fake, monkeypatch):
    from app.services import direct_answers
    from tests.test_chat import ask, wire

    assert direct_answers.intent("Where are the database models defined?") == "models"
    assert direct_answers.intent("Which environment variables does the app need?") == "env"
    assert direct_answers.intent("What are the main entry points of this application?") == "entry"
    assert direct_answers.intent("List all API endpoints") == "routes"
    assert direct_answers.intent("Which routes require authentication?") is None and direct_answers.intent("What does get_current_user do?") is None

    files = {**FILES, "database/store.py": 'import sqlite3\n\ndef init():\n    sqlite3.connect("x").execute("CREATE TABLE IF NOT EXISTS reports (id TEXT)")\n'}
    aid = run(user_client, gh_fake, files, "b" * 40)
    wire(orch, user_client, None, monkeypatch)  # no AI provider
    a = ask(user_client, aid, "Where are the database models defined?").json()["answer"]
    assert a["model"] == "code-analysis" and "Table `reports`" in a["content"] and a["citations"][0]["path"] == "database/store.py"
    assert a["evidence_sufficiency"] == "sufficient" and a["answer_source"] == "retrieval_only"
    e = ask(user_client, aid, "What are the main entry points of this application?").json()["answer"]
    assert e["content"].split("\n")[1].startswith("- start.py:")
    v = ask(user_client, aid, "Which environment variables does the app need?").json()["answer"]
    assert "`PORT`" in v["content"]


def test_prose_about_create_table_is_not_reported_as_a_table():
    import re

    from app.services.direct_answers import SQL_TABLE

    text = '"""CREATE TABLE IF NOT EXISTS never adds columns; the CREATE TABLE below does."""\nq = "CREATE TABLE IF NOT EXISTS reports (id TEXT)"\nv = "CREATE VIRTUAL TABLE docs USING fts5(x)"'
    assert [m.group(1) for m in re.finditer(SQL_TABLE, text, re.I)] == ["reports", "docs"]


def test_models_answer_warns_about_sql_files_it_does_not_read(user_client, orch, gh_fake):
    from app.core.db import new_session as session
    from app.services import direct_answers
    from app.models import AnalysisFile as AF

    files = {"app/__init__.py": "", "app/db.py": 'from pydantic import BaseModel\n\nSCHEMA = "schema.sql"\n\n\nclass Row(BaseModel):\n    id: int\n\n\ndef init(c):\n    c.execute("CREATE TABLE IF NOT EXISTS logs (id TEXT)")\n'}
    aid = run(user_client, gh_fake, files, "b" * 40)
    with session() as db:
        job_id = db.execute(select(AF.analysis_id)).scalars().first()
        out = direct_answers.answer(db, job_id, "Where are the database models defined?", "b" * 40)
    assert aid and "Table `logs`" in out["answer"] and "schema.sql" in out["answer"] and "Data shapes" in out["answer"]
