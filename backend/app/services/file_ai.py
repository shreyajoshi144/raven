"""Optional AI walk-through of one file. The model sees only that file's (already redacted) source; its line references are
validated against the file, results are cached per commit, and everything works without it."""
from __future__ import annotations

import hashlib
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.analysis.secrets import scrub_text
from app.core.config import Settings
from app.core.errors import ApiError, JobError, info
from app.models import AnalysisFile, AnalysisJob, AnswerCache, User, utcnow
from app.services.llm import INJECTION_GUARD, LLMBudget, StructuredLLM, build_provider, prompt_version
from app.services.security import rate_limit

MAX_CHARS = 40_000


class Part(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str = Field(max_length=120)
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    explanation: str = Field(max_length=900)


class FileExplanationAI(BaseModel):
    model_config = ConfigDict(extra="ignore")
    summary: str = Field(max_length=1200)
    how_it_works: list[str] = Field(default_factory=list, max_length=12)
    parts: list[Part] = Field(default_factory=list, max_length=30)


SYSTEM = ("You explain one source file to a developer who is new to the project. Be concrete and plain: what it is for, how it works step by step, and what each important "
          "function or class does. Use only the code shown; if something depends on code you cannot see, say so instead of guessing. Each part must give the exact line range. "
          'JSON schema: {"summary":str,"how_it_works":[str],"parts":[{"name":str,"start_line":int,"end_line":int,"explanation":str}]}.')
PROMPT_VERSION = prompt_version(SYSTEM, INJECTION_GUARD)


def _key(job: AnalysisJob, f: AnalysisFile, s: Settings) -> str:
    raw = "\x1f".join(["file", str(job.repository_id), job.commit_sha, f.path, f.content_sha256 or "", PROMPT_VERSION, s.llm_model])
    return hashlib.sha256(raw.encode()).hexdigest()


def cached(db: Session, job: AnalysisJob, f: AnalysisFile, s: Settings) -> dict[str, Any] | None:
    row = db.get(AnswerCache, _key(job, f, s)) if s.llm_configured else None
    return row.payload | {"cached": True} if row else None


def explain_with_ai(db: Session, user: User, job: AnalysisJob, f: AnalysisFile, s: Settings) -> dict[str, Any]:
    if f.content is None:
        raise ApiError("INVALID_STATE", "The text of this file is not stored, so it cannot be explained.")
    if f.has_secret_like:
        raise ApiError("INVALID_STATE", "This file contains secret-like text, so it is never sent to an AI provider.")
    if not s.llm_configured:
        raise ApiError("LLM_NOT_CONFIGURED", info("LLM_NOT_CONFIGURED").message)
    hit = cached(db, job, f, s)
    if hit:
        return hit
    rate_limit(db, "file_ai", str(user.id), s.daily_questions, 86_400)  # cost control: same daily ceiling as questions
    db.commit()
    lines = f.content[:MAX_CHARS].split("\n")
    numbered = "\n".join(f"{i}| {t}" for i, t in enumerate(lines, 1))
    total = f.line_count or len(lines)

    def check(a: FileExplanationAI) -> str | None:
        bad = next((p for p in a.parts if not 1 <= p.start_line <= p.end_line <= total), None)
        return f"part {bad.name} has a line range outside the file" if bad else None

    try:
        llm = StructuredLLM(build_provider(s), LLMBudget(max_calls=2, max_tokens=s.llm_max_tokens_per_request), 2000)
        out = llm.structured(FileExplanationAI, SYSTEM, f"<repository_data>\nFile: {f.path}\n{numbered}\n</repository_data>\n\nExplain this file.", max_repairs=1, semantic_check=check)
    except JobError as exc:
        raise ApiError(exc.code, info(exc.code).message) from None
    payload = {"summary": scrub_text(out.summary, 1200), "how_it_works": [scrub_text(x, 400) for x in out.how_it_works],
               "parts": [{"name": p.name, "start_line": p.start_line, "end_line": p.end_line, "explanation": scrub_text(p.explanation, 900)} for p in out.parts],
               "model": llm.model or None, "truncated": len(f.content) > MAX_CHARS}
    db.execute(pg_insert(AnswerCache).values(key=_key(job, f, s), repository_id=job.repository_id, payload=payload, input_tokens=llm.budget.input_tokens,
                                             output_tokens=llm.budget.output_tokens, hits=0, created_at=utcnow()).on_conflict_do_nothing(index_elements=["key"]))
    db.commit()
    return payload | {"cached": False}
