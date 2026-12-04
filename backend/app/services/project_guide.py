"""Project-level explanation: what the repository is, where it starts, how to run it and what each part is responsible for.
Built from the stored files only (README, start commands, source); nothing is executed."""
from __future__ import annotations

import json
import re
import uuid
from pathlib import PurePosixPath
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AnalysisFile
from app.services.areas import AREAS, area_of, is_test_path
from app.services.explain import explain_other, explain_python

_ENTRY_NAMES = {"start", "run", "main", "app", "manage", "server", "wsgi", "asgi", "serve", "launch", "__main__"}


def _sentence(text: str, limit: int = 220) -> str:
    m = re.match(r"(.+?[.!?])(\s|$)", text or "")
    out = m.group(1) if m else (text or "")
    return out[:limit]


def load(db: Session, analysis_id: uuid.UUID) -> list[AnalysisFile]:
    return list(db.execute(select(AnalysisFile).where(AnalysisFile.analysis_id == analysis_id, AnalysisFile.content.is_not(None)).order_by(AnalysisFile.path)).scalars())


def _commands(files: list[AnalysisFile]) -> list[dict[str, str]]:
    """Start commands the repository itself declares (Dockerfile, Procfile, compose, package.json, hosting files)."""
    out: list[dict[str, str]] = []
    for f in files:
        name, text = PurePosixPath(f.path).name.lower(), f.content or ""
        if name == "dockerfile" or name.endswith(".dockerfile"):
            for m in re.finditer(r"^\s*(CMD|ENTRYPOINT)\s+(.+)$", text, re.M):
                cmd = m.group(2).strip()
                if cmd.startswith("["):
                    try:
                        cmd = " ".join(json.loads(cmd))
                    except ValueError:
                        pass
                out.append({"command": cmd[:200], "from": f.path})
        elif name == "procfile":
            out += [{"command": ln.split(":", 1)[1].strip()[:200], "from": f.path} for ln in text.split("\n") if ":" in ln and not ln.startswith("#")]
        elif name == "package.json":
            try:
                scripts = json.loads(text).get("scripts") or {}
            except ValueError:
                continue
            out += [{"command": f"npm run {k}  →  {v}"[:200], "from": f.path} for k, v in scripts.items() if k in ("start", "dev", "build", "serve")]
        elif name in ("render.yaml", "railway.toml", "app.yaml", "vercel.json", "docker-compose.yml", "compose.yaml", "compose.yml"):
            out += [{"command": m.group(1).strip().strip('"\'')[:200], "from": f.path} for m in re.finditer(r"(?:startCommand|command)\s*[:=]\s*(.+)$", text, re.M)]
    return out[:12]


def _targets(command: str) -> set[str]:
    """Files a start command points at: `uvicorn deploy.space_app:app` -> deploy/space_app.py, `python start.py` -> start.py."""
    found = {m.group(1) for m in re.finditer(r"([\w./-]+\.py)\b", command)}
    found |= {m.group(1).replace(".", "/") + ".py" for m in re.finditer(r"\b([A-Za-z_][\w.]*):[A-Za-z_]\w*", command)}
    found |= {m.group(1).replace(".", "/") + ".py" for m in re.finditer(r"-m\s+([A-Za-z_][\w.]+)", command)}
    return found


def entry_points(files: list[AnalysisFile], explained: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    py = [f for f in files if f.path.endswith(".py") and not is_test_path(f.path)]
    explained = explained if explained is not None else {f.path: explain_python(f.path, f.content or "") for f in py}
    commands = _commands(files)
    declared: dict[str, str] = {}
    for c in commands:
        for t in _targets(c["command"]):
            declared.setdefault(t, c["from"])
    # programs started by a launcher script count as entry points too
    started: dict[str, str] = {}
    for p, d in explained.items():
        for step in d["steps"]:
            for m in re.finditer(r"`([\w.]+):\w+`", step["text"]):
                started.setdefault(m.group(1).replace(".", "/") + ".py", p)
    out = []
    for f in py:
        d = explained.get(f.path)
        if not d:
            continue
        path, stem, depth = f.path, PurePosixPath(f.path).stem, len(PurePosixPath(f.path).parts) - 1
        why, score = [], 0
        if d["category"].startswith("Launcher"):
            score += 100; why.append("it launches the project's servers")
        if d["category"] == "Application entry point":
            score += 60; why.append("it creates the web application")
        hit = next((src for t, src in declared.items() if path == t or path.endswith("/" + t)), None)
        if hit:
            score += 70; why.append(f"`{hit}` starts it")
        by = next((src for t, src in started.items() if (path == t or path.endswith("/" + t)) and src != path), None)
        if by:
            score += 50; why.append(f"`{by}` starts it")
        if stem in _ENTRY_NAMES and (d["run"] or score):
            score += 30; why.append("its name and `__main__` block mark it as something you run")
        if score <= 0:
            continue
        score -= 15 * depth
        if {p.lower() for p in PurePosixPath(path).parts[:-1]} & {"scripts", "tools", "examples", "evaluation", "evals", "benchmarks", "e2e", "docs"}:
            score -= 80
        if score > 0:
            out.append({"path": path, "score": score, "why": "; ".join(dict.fromkeys(why)), "summary": _sentence(d["purpose"], 400), "run": d["run"], "steps": d["steps"][:10]})
    return sorted(out, key=lambda e: (-e["score"], e["path"]))[:6]


def project_guide(db: Session, analysis_id: uuid.UUID) -> dict[str, Any]:
    files = load(db, analysis_id)
    explained = {f.path: (explain_python(f.path, f.content or "") if f.path.endswith(".py") else explain_other(f.path, f.content or "")) for f in files}
    readme = next((f for f in sorted(files, key=lambda f: len(PurePosixPath(f.path).parts)) if PurePosixPath(f.path).name.lower() == "readme.md"), None)
    about = ""
    if readme:
        paras = [p.strip() for p in re.split(r"\n\s*\n", re.sub(r"```.*?```|<!--.*?-->", "", readme.content or "", flags=re.S))]
        text = [p for p in paras if p and not p.lstrip().startswith(("#", "!", "[!", "<", "|", "-", "*", "```", "[")) and len(p) > 40]
        about = " ".join(re.sub(r"\[([^\]]+)\]\([^)]*\)|[*_`>]", lambda m: m.group(1) or "", t).replace("\n", " ") for t in text[:2])
        about = re.sub(r"\s*(Live demo|Demo|Try it)\s*:.*$", "", about, flags=re.I)
        if len(about) > 700:  # end on a whole sentence, never mid-word or mid-link
            cut = about[:700]
            about = cut[: cut.rfind(". ") + 1] or cut.rsplit(" ", 1)[0] + "…"
    entries = entry_points(files, {p: d for p, d in explained.items() if p.endswith(".py")})
    entry_paths = {e["path"] for e in entries}
    areas: dict[str, list[dict[str, Any]]] = {}
    uses: dict[str, str] = {}
    endpoints = []
    for f in files:
        d = explained[f.path]
        if f.kind == "support":
            continue
        for u in d["uses"]:
            if u["what"] not in ("imported library", "script loaded by this page"):
                uses.setdefault(u["name"], u["what"])
        endpoints += [{"route": e["route"], "path": f.path, "summary": e["summary"], "line": e["line"]} for e in d["endpoints"] if f.path.endswith(".py") and not is_test_path(f.path)]
        if PurePosixPath(f.path).name == "__init__.py":
            continue
        role = "entry" if f.path in entry_paths else "router" if d["category"] == "API endpoints" else "model" if d["category"] in ("Database models", "Data shapes (schemas)") else None
        area = area_of(f.path, role, f.kind == "web")
        weight = len(d["endpoints"]) * 3 + len(d["functions"]) + len(d["classes"]) * 2
        areas.setdefault(area, []).append({"path": f.path, "category": d["category"], "summary": _sentence(d["purpose"]), "weight": weight})
    parts = [{"area": a, "label": AREAS[a]["label"], "blurb": AREAS[a]["blurb"], "count": len(fs), "files": sorted(fs, key=lambda x: (-x["weight"], x["path"]))[:60]}
             for a in AREAS if (fs := areas.get(a))]
    return {"about": about, "about_from": readme.path if about and readme else None, "entry_points": entries, "commands": _commands(files), "parts": parts,
            "technology": [{"name": k, "what": v} for k, v in uses.items() if k not in ("socket", "csv", "asyncio", "threading")][:24],
            "endpoints": endpoints[:200], "counts": {"files": len(files), "endpoints": len(endpoints)}}
