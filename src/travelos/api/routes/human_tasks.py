"""Read-only staff work queue (task 017b).

The dashboard needs one place that answers "what needs a person right now?".
This route exposes `human_tasks` without letting anyone claim, reassign or close
one: the only verb is GET. Visibility is decided by `HumanTaskService`, so the
owner sees every task in the tenant and other roles see only tasks assigned to
their role or to them personally.

The response carries the task's own title (written by the system, never customer
text) and no payload, customer contact detail or free-form body.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from travelos.api.deps import AuthContext, get_db, require
from travelos.core.models import HumanTask
from travelos.security.permissions import Permission
from travelos.tasks.service import DEFAULT_LIMIT, MAX_LIMIT, HumanTaskService

router = APIRouter(prefix="/human-tasks", tags=["human-tasks"])

TaskStatus = Literal["open", "in_progress", "done", "cancelled"]


class HumanTaskOut(BaseModel):
    """One queued task. No payload, no customer text, no assignee email."""

    id: UUID
    task_type: str
    subject_type: str | None
    subject_id: UUID | None
    title: str
    assignee_role: str | None
    assignee_user_id: UUID | None
    due_at: datetime | None
    priority: str
    status: str
    created_at: datetime

    @classmethod
    def from_model(cls, task: HumanTask) -> HumanTaskOut:
        return cls.model_validate(task, from_attributes=True)


@router.get("", response_model=list[HumanTaskOut])
def list_human_tasks(
    auth: Annotated[AuthContext, Depends(require(Permission.TASKS_READ))],
    db: Annotated[Session, Depends(get_db)],
    task_status: Annotated[TaskStatus | None, Query(alias="status")] = None,
    task_type: Annotated[str | None, Query(max_length=80)] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
) -> list[HumanTaskOut]:
    rows = HumanTaskService().list_tasks(
        db,
        tenant_id=auth.user.tenant_id,
        viewer_role=auth.user.role,
        viewer_id=auth.user.id,
        status=task_status,
        task_type=task_type,
        limit=limit,
    )
    return [HumanTaskOut.from_model(row) for row in rows]


__all__ = ["HumanTaskOut", "router"]
