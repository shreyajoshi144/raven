"""Built-in orchestration for small hosts where n8n does not fit (ORCHESTRATOR=builtin).

It performs the same sequence as the three n8n workflows and calls the same job services, so the backend still owns
every state transition. Runs in background threads; if the process restarts, the worker's recovery loop re-triggers.
"""
from __future__ import annotations

import logging
import threading
import time
import uuid
from typing import Any, Callable

from app.core.config import Settings
from app.core.db import session_scope
from app.core.errors import ApiError
from app.core.logging import log
from app.services import jobs as jobsvc
from app.services import qa as qasvc

logger = logging.getLogger("raven.orchestrator")

MAX_TRIES = 4
POLL_SECONDS = 2.0
REJECTED = {"INVALID_STATE", "NOT_FOUND", "VALIDATION_ERROR"}  # the job moved on (cancelled, deleted, already handled): stop quietly

_running: set[str] = set()
_lock = threading.Lock()


class _Stop(Exception):
    pass


class _Fail(Exception):
    def __init__(self, code: str, stage: str):
        self.code, self.stage = code, stage


def start(workflow: str, payload: dict[str, Any], s: Settings) -> bool:
    """Start a run in the background. A run already in progress for the same job is not started twice."""
    aid = uuid.UUID(payload["analysis_id"])
    doc_id = uuid.UUID(payload["doc_id"]) if payload.get("doc_id") else None
    key = f"{workflow}:{doc_id or aid}"
    with _lock:
        if key in _running:
            return True
        _running.add(key)
    threading.Thread(target=_run, args=(key, workflow, aid, doc_id, s), name="raven-orchestrator", daemon=True).start()
    return True


def _run(key: str, workflow: str, aid: uuid.UUID, doc_id: uuid.UUID | None, s: Settings) -> None:
    execution = f"builtin-{uuid.uuid4().hex[:12]}"
    try:
        if doc_id is None:
            _analysis(aid, execution, s)
        else:
            _documentation(aid, doc_id, execution, s)
    except _Stop:
        pass
    except _Fail as failure:
        _report_failure(aid, doc_id, workflow, execution, failure.code, failure.stage)
    except Exception as exc:  # noqa: BLE001 - the worker's recovery loop picks the job up again
        log(logger, "orchestration_crashed", logging.ERROR, workflow=workflow, error_type=type(exc).__name__)
    finally:
        with _lock:
            _running.discard(key)


def _report_failure(aid: uuid.UUID, doc_id: uuid.UUID | None, workflow: str, execution: str, code: str, stage: str) -> None:
    _step(lambda db: jobsvc.internal_fail(db, aid, error_code=code, stage=stage, workflow=workflow, execution_id=execution,
                                          idempotency_key=f"{execution}:fail:{stage}", doc_id=doc_id), "report-failure", quiet=True)


def _step(call: Callable[[Any], dict[str, Any]], stage: str, quiet: bool = False) -> dict[str, Any]:
    """One committed call into the job services, retried on unexpected errors like the n8n HTTP nodes."""
    for attempt in range(MAX_TRIES):
        try:
            with session_scope() as db:
                return call(db)
        except ApiError as exc:
            if exc.code in REJECTED:
                raise _Stop() from None
            log(logger, "orchestration_step_rejected", logging.WARNING, stage=stage, code=exc.code)
        except Exception as exc:  # noqa: BLE001
            log(logger, "orchestration_step_error", logging.WARNING, stage=stage, error_type=type(exc).__name__)
        time.sleep(min(30, 2 ** attempt))
    if quiet:
        return {}
    raise _Fail("WORKFLOW_FAILED", stage)


def _dispatch_analysis(aid: uuid.UUID, execution: str, attempt: int) -> None:
    _step(lambda db: jobsvc.internal_dispatch(db, aid, kind="analysis", workflow="raven_repository_analysis", execution_id=execution,
                                              idempotency_key=f"{execution}:dispatch:{attempt}"), "dispatch")


def _analysis(aid: uuid.UUID, execution: str, s: Settings) -> None:
    wf = "raven_repository_analysis"
    deadline = time.monotonic() + s.max_analysis_seconds + 120
    attempt = 0

    _dispatch_analysis(aid, execution, attempt)
    while True:
        time.sleep(POLL_SECONDS)
        st = _step(lambda db: jobsvc.internal_status(db, aid), "poll")
        if st["state"] in ("FAILED", "CANCELLED", "READY"):
            return
        if st["state"] == "RETRYING":
            time.sleep(max(1.0, st["retry_in_seconds"] or 1.0))
            attempt = st["attempt"] + 1
            _dispatch_analysis(aid, execution, attempt)
        elif (st["state"] == "BUILDING_GRAPH" and st["graph_complete"]) or st["state"] == "GENERATING_DOCS":
            break
        elif time.monotonic() > deadline:
            raise _Fail("WORKFLOW_TIMEOUT", "poll")
    done = _step(lambda db: jobsvc.internal_stage_result(db, aid, stage="graph", workflow=wf, execution_id=execution,
                                                         idempotency_key=f"{execution}:graph"), "stage-result")
    if done.get("doc_id"):
        start("raven_documentation_generation", {"analysis_id": str(aid), "doc_id": done["doc_id"]}, s)


def _dispatch_docs(aid: uuid.UUID, doc_id: uuid.UUID, kind: str, execution: str, attempt: int) -> None:
    _step(lambda db: jobsvc.internal_dispatch(db, aid, kind=kind, workflow="raven_documentation_generation", execution_id=execution,
                                              doc_id=doc_id, idempotency_key=f"{execution}:{kind}:{attempt}"), "dispatch-docs")


def _documentation(aid: uuid.UUID, doc_id: uuid.UUID, execution: str, s: Settings) -> None:
    wf = "raven_documentation_generation"
    for kind in ("docs_explain", "docs_assemble"):
        deadline = time.monotonic() + s.max_docs_seconds + 60
        attempt = 0

        _dispatch_docs(aid, doc_id, kind, execution, attempt)
        while True:
            time.sleep(POLL_SECONDS)
            st = _step(lambda db: jobsvc.internal_status(db, aid, doc_id=doc_id), "poll-docs")
            task = st["doc_tasks"].get(kind)
            if st["state"] in ("FAILED", "CANCELLED"):
                return
            if st["state"] == "RETRYING":
                time.sleep(max(1.0, st["retry_in_seconds"] or 1.0))
                attempt = st["attempt"] + 1
                _dispatch_docs(aid, doc_id, kind, execution, attempt)
                continue
            if task == "failed":
                raise _Fail("WORKFLOW_FAILED", kind)
            if task == "done" and (kind == "docs_explain" or (st["docs"] or {}).get("status") in ("READY", "PARTIAL")):
                break
            if time.monotonic() > deadline:
                raise _Fail("WORKFLOW_TIMEOUT", kind)
    _step(lambda db: jobsvc.internal_complete(db, aid, doc_id=doc_id, workflow=wf, execution_id=execution,
                                              idempotency_key=f"{execution}:complete"), "complete")


def answer_question(payload: dict[str, Any]) -> dict[str, Any]:
    """The Q&A workflow: retrieve evidence, commit, then answer."""
    aid, message_id = uuid.UUID(payload["analysis_id"]), uuid.UUID(payload["message_id"])
    execution = f"builtin-{uuid.uuid4().hex[:12]}"
    wf = "raven_codebase_qa"
    try:
        with session_scope() as db:
            jobsvc._record_run(db, aid, wf, execution, "retrieve")
            qasvc.internal_retrieve(db, aid, message_id)
        with session_scope() as db:
            out = qasvc.internal_answer(db, message_id)
            jobsvc._record_run(db, aid, wf, execution, "answer", "succeeded")
        return out
    except ApiError:
        raise
    except Exception as exc:  # noqa: BLE001
        log(logger, "orchestration_step_error", logging.ERROR, stage="qa", error_type=type(exc).__name__)
        raise ApiError("WORKFLOW_FAILED") from None
