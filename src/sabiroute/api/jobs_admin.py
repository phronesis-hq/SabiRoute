"""P-7 (phase 55) slice 3 — submit / poll / cancel / pause over HTTP.

The job facade (slice 1) and the bounded scheduler (slice 2) are library
code. This module is the operator surface the spec's §3 acceptance names:

* ``POST /admin/jobs`` submits one job. The body is the request the job will
  replay, stored through the FS-013 queue's own redaction path — never a
  second store (D-P7-B).
* ``GET /admin/jobs`` lists jobs, optionally narrowed to one client scope.
* ``GET /admin/jobs/{job_id}`` polls one job.
* ``POST /admin/jobs/{job_id}/pause``, ``/resume`` and ``/cancel`` are the
  first-class lifecycle verbs.

Every route is admin-authenticated and off unless ``queue.enabled`` is set:
an unconfigured deployment has no job surface at all, which is the same
posture as the queue itself. A refusal is a typed 4xx/5xx carrying the
facade's named reason, never a silent success.
"""

from __future__ import annotations

from typing import Any, cast

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from ..gateway import GatewayState
from ..queue.jobs import JobFacade, JobRefusal, SubmitResult
from ..queue.store import QueueStore
from ..security.auth import require_admin_key
from ..security.keys import authenticate_api_key

router = APIRouter(
    tags=["admin-jobs"],
    dependencies=[Depends(require_admin_key)],
)

#: The refusal kinds that are the caller's fault, and the status each maps to.
_REFUSAL_STATUS: dict[JobRefusal, int] = {
    JobRefusal.BUDGET: 429,
    JobRefusal.HEALTH: 503,
    JobRefusal.DEADLINE: 400,
    JobRefusal.QUEUE_ERROR: 503,
}


class JobSubmitRequest(BaseModel):
    """One job submission. ``body`` is the request the job will replay."""

    idempotency_key: str | None = Field(default=None, min_length=1, max_length=256)
    body: dict[str, Any]
    ttl_hours: float | None = Field(default=None, gt=0, le=168)
    model_config = ConfigDict(extra="forbid")


def _state(request: Request) -> GatewayState:
    return cast(GatewayState, request.app.state.gateway)


def _facade(request: Request) -> JobFacade:
    """The job facade over the app's queue store, or a typed 503.

    The store is created once per app (``app.state.job_queue_store``) so the
    admin surface and any worker share one SQLite file, not two.
    """
    state = _state(request)
    queue = getattr(getattr(state, "config", None), "queue", None)
    if queue is None or not getattr(queue, "enabled", False):
        raise HTTPException(
            status_code=503,
            detail={
                "error": {
                    "message": "The job queue is not enabled for this deployment.",
                    "type": "queue_disabled",
                }
            },
        )
    store = getattr(request.app.state, "job_queue_store", None)
    if store is None:
        store = QueueStore(getattr(queue, "path", None))
        request.app.state.job_queue_store = store
    return JobFacade(store, default_ttl_hours=float(getattr(queue, "ttl_hours", 24.0)))


def _refusal(result: SubmitResult) -> HTTPException:
    """A typed failure carrying the facade's named reason."""
    reason = result.refusal or JobRefusal.QUEUE_ERROR
    return HTTPException(
        status_code=_REFUSAL_STATUS.get(reason, 503),
        detail={
            "error": {
                "message": "The job request was refused.",
                "type": f"job_{reason.value}",
                "detail": result.detail,
            }
        },
    )


def _scope_for(request: Request) -> str:
    """The client scope a job belongs to: the submitting key's project.

    The admin key authenticates the operator; the job still belongs to a
    client, so the submission must also carry a valid client key. Without
    one there is no scope to enqueue under, and the request is refused
    rather than filed under the operator's own identity.

    The client key travels in the ``X-SabiRoute-Client-Key`` header, because
    ``Authorization`` already carries the admin credential on this route.
    """
    project = _project_for_client_key(request)
    if not project:
        raise HTTPException(
            status_code=403,
            detail={
                "error": {
                    "message": "A client identity is required to submit a job.",
                    "type": "job_identity_required",
                }
            },
        )
    return project


#: The header a job submission carries its client key in.
CLIENT_KEY_HEADER = "X-SabiRoute-Client-Key"


def _project_for_client_key(request: Request) -> str | None:
    """Resolve the submitting client's project from its own key.

    The key is validated through the same store the ``/v1`` path uses, so a
    revoked or unknown key cannot file a job. A store fault is a typed 503,
    never a silent fallback to the operator's identity.
    """
    supplied = (request.headers.get(CLIENT_KEY_HEADER) or "").strip()
    if not supplied:
        return None
    state = _state(request)
    store = getattr(state, "key_store", None)
    if store is None:
        raise HTTPException(
            status_code=503,
            detail={
                "error": {
                    "message": "Authentication is unavailable.",
                    "type": "authentication_unavailable",
                }
            },
        )
    try:
        record = authenticate_api_key(store, supplied)
    except Exception:
        raise HTTPException(
            status_code=503,
            detail={
                "error": {
                    "message": "Authentication is unavailable.",
                    "type": "authentication_unavailable",
                }
            },
        ) from None
    if record is None or getattr(record, "revoked_at", None) is not None:
        return None
    project = getattr(record, "project_id", None)
    return str(project) if project else None


@router.post("/admin/jobs", status_code=201)
def submit_job(request: Request, payload: JobSubmitRequest) -> dict[str, Any]:
    """Reject all new admin jobs until independent provenance exists."""
    _facade(request)
    raise HTTPException(
        status_code=409,
        detail={
            "error": {
                "message": (
                    "Admin job replay is temporarily unavailable until "
                    "independent provenance authority exists."
                ),
                "type": "job_admin_replay_not_supported",
            }
        },
    )


@router.get("/admin/jobs")
def list_jobs(request: Request, scope: str | None = None) -> dict[str, Any]:
    """Jobs in enqueue order, optionally narrowed to one client scope."""
    facade = _facade(request)
    return {"jobs": [job.as_dict() for job in facade.list_jobs(scope=scope)]}


@router.get("/admin/jobs/{job_id}")
def poll_job(request: Request, job_id: str) -> dict[str, Any]:
    """One job's current view, or a typed 404."""
    facade = _facade(request)
    job = facade.poll(job_id)
    if job is None:
        raise HTTPException(
            status_code=404,
            detail={"error": {"message": "No such job.", "type": "job_not_found"}},
        )
    return {"job": job.as_dict()}


def _lifecycle(request: Request, job_id: str, verb: str) -> dict[str, Any]:
    facade = _facade(request)
    action = getattr(facade, verb)
    result: SubmitResult = action(job_id)
    if not result.accepted or result.job is None:
        raise _refusal(result)
    return {"job": result.job.as_dict()}


@router.post("/admin/jobs/{job_id}/pause")
def pause_job(request: Request, job_id: str) -> dict[str, Any]:
    """Hold a queued job out of drain until resumed."""
    return _lifecycle(request, job_id, "pause")


@router.post("/admin/jobs/{job_id}/resume")
def resume_job(request: Request, job_id: str) -> dict[str, Any]:
    """Return a paused job to the queue."""
    return _lifecycle(request, job_id, "resume")


@router.post("/admin/jobs/{job_id}/cancel")
def cancel_job(request: Request, job_id: str) -> dict[str, Any]:
    """Terminal: the job will never replay."""
    return _lifecycle(request, job_id, "cancel")


__all__ = ["JobSubmitRequest", "router"]
