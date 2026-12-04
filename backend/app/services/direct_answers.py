"""Answers to common structural questions, computed from the code itself. Answers carry only names, paths and line numbers, never
repository prose (comments or docstrings), because that text is untrusted and may contain planted instructions. Used when no AI model can answer, so questions such as
"where are the database models?" get a real, cited list instead of a handful of text matches. Nothing is inferred by a model."""
from __future__ import annotations

import re
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.secrets import scrub_text
from app.models import AnalysisFile
from app.services.areas import is_test_path
from app.services.explain import explain_python
from app.services.project_guide import entry_points, load

MAX_CITES = 12
SQL_TABLE = r"CREATE\s+(?:VIRTUAL\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[\"'`]?([A-Za-z_]\w*)[\"'`]?\s*(?:\(|USING\b)"

_INTENTS = [
    ("models", re.compile(r"\b(database|db|data|orm|sqlalchemy)\b.{0,30}\b(models?|tables?|schemas?|entities)\b|\b(models?|tables?)\b.{0,20}\b(defined|stored)\b", re.I)),
    ("env", re.compile(r"\b(environment|env)\b.{0,10}\b(variables?|vars?|settings)\b", re.I)),
    ("entry", re.compile(r"\bentry[ -]?points?\b|\bhow (do|can|to)( i| we)? (run|start|launch)\b|\bwhere does\b.{0,30}\b(start|begin)\b|\bstart(ing)? (file|point)\b", re.I)),
    ("routes", re.compile(r"^(?!.*(auth|login|permission|/\w)).*\b(list|what|which|show|all)\b.{0,30}\b(routes|endpoints|apis)\b", re.I)),
]


def intent(question: str) -> str | None:
    return next((name for name, rx in _INTENTS if rx.search(question)), None)


def _cite(contents: dict[str, str], path: str, start: int, end: int, sha: str, symbol: str | None = None) -> dict[str, Any]:
    lines = (contents.get(path) or "").split("\n")
    excerpt = next((scrub_text(x.strip(), 160) for x in lines[start - 1:end] if x.strip()), "")
    return {"path": path, "start_line": start, "end_line": max(start, end), "symbol": symbol, "commit_sha": sha, "excerpt": excerpt}


def answer(db: Session, analysis_id: uuid.UUID, question: str, commit_sha: str) -> dict[str, Any] | None:
    kind = intent(question)
    if not kind:
        return None
    files = load(db, analysis_id)
    contents = {f.path: f.content or "" for f in files}
    py = [f for f in files if f.path.endswith(".py") and not is_test_path(f.path)]
    explained = {f.path: explain_python(f.path, f.content or "") for f in py}
    rows: list[tuple[str, dict[str, Any]]] = []  # (sentence, citation)
    extra = ""
    if kind == "models":
        shapes: dict[str, list[str]] = {}
        for f in py:
            for m in re.finditer(SQL_TABLE, f.content or "", re.I):  # needs "(" or USING: prose such as "CREATE TABLE below" is not a table
                line = (f.content or "").count("\n", 0, m.start()) + 1
                rows.append((f"Table `{m.group(1)}` is created with SQL in {f.path} (line {line}).", _cite(contents, f.path, line, line, commit_sha, m.group(1))))
            for c in explained[f.path]["classes"]:
                if c["summary"].startswith("Database table") or {"Base", "SQLModel", "DeclarativeBase", "Document"} & set(c["bases"]):
                    fields = ", ".join(x for x in c["fields"] if x != "__tablename__")[:140]
                    rows.append((f"`{c['name']}` in {f.path}" + (f" with fields {fields}." if fields else "."), _cite(contents, f.path, c["line"], c["end_line"], commit_sha, c["name"])))
                elif c["summary"].startswith("Data shape"):
                    shapes.setdefault(f.path, []).append(c["name"])
        sql_files = [p for p in db.execute(select(AnalysisFile.path).where(AnalysisFile.analysis_id == analysis_id, AnalysisFile.path.ilike("%.sql"))).scalars()]
        # SQL files may not be listed at all: also catch the ones the Python code loads by name
        named = sorted({m.group(0).split("/")[-1] for f in py for m in re.finditer(r"[\w./-]*\w\.sql\b", f.content or "")})
        sql_files = sql_files or named
        if sql_files:
            extra += (" " if extra else "") + f"Note: this project also has SQL files Raven does not read ({', '.join(sql_files[:4])}); tables defined there are not listed."
        title = f"The database is defined in these places ({len(rows)} table definition(s) or model(s)):" if rows else "Raven found no database tables or ORM models."
        if shapes:
            extra += (" " if extra else "") + "Data shapes (not database tables) are defined in: " + "; ".join(f"{p} ({', '.join(n[:4])}{'…' if len(n) > 4 else ''})" for p, n in list(shapes.items())[:6]) + "."
            if not rows:
                rows = [(f"{p}: {', '.join(n[:6])}", _cite(contents, p, 1, 1, commit_sha)) for p, n in list(shapes.items())[:8]]
    elif kind == "env":
        seen: dict[str, tuple[str, int]] = {}
        for p, d in explained.items():
            for e in d["env"]:
                seen.setdefault(e["name"], (p, e["line"]))
        rows = [(f"`{k}` is read in {p} (line {ln}).", _cite(contents, p, ln, ln, commit_sha, k)) for k, (p, ln) in sorted(seen.items())]
        title = f"The code reads {len(rows)} environment variable(s):" if rows else "Raven found no environment variables read directly by the code."
    elif kind == "entry":
        for e in entry_points(files, explained):
            rows.append((f"{e['path']}: {e['why']}.", _cite(contents, e["path"], 1, 1 + min(8, contents[e["path"]].count("\n")), commit_sha)))
        title = "The project starts here, most likely first:" if rows else "Raven found no obvious starting file."
    else:
        for p, d in explained.items():
            for r in d["endpoints"]:
                rows.append((f"{r['route']} in {p}" + (f", handled by {r['handler']}()." if r["handler"] else "."), _cite(contents, p, r["line"], r["line"], commit_sha, r["handler"])))
        title = f"The backend defines {len(rows)} endpoint(s):" if rows else "Raven found no web endpoints."
    if not rows:
        return None
    shown = rows[:30]
    text = title + "\n" + "\n".join(f"- {s}" for s, _ in shown) + (f"\n…and {len(rows) - 30} more (see the Overview tab)." if len(rows) > 30 else "") + (f"\n\n{extra}" if extra else "")
    cites = [c for _, c in rows][:MAX_CITES]
    return {"answer": text, "citations": cites, "evidence_sufficiency": "sufficient", "inferred": [], "confidence": "medium", "answer_source": "retrieval_only", "model": "code-analysis",
            "limitations": ["Worked out by Raven from the source code, without an AI model. Definitions created dynamically may be missed."]}
