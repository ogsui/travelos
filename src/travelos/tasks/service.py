"""Staff work queue (task 017b).

`human_tasks` is the system's "a person must look at this" inbox: handoffs,
blocked approvals, owner pricing decisions, parsing failures and dead letters.
This module is a read-only view over it. It never claims, reassigns or closes a
task: those are human actions and none of them is wired yet.

Visibility is least privilege and is enforced here rather than in the dashboard:
the owner sees every task in the tenant; every other role sees only tasks
assigned to its role or to the user personally. An unassigned task is visible to
the owner only, because no role has a claim on it.
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import case, or_, select
from sqlalchemy.orm import Session

from travelos.core.models import HumanTask
from travelos.security.permissions import Role

MAX_LIMIT = 200
DEFAULT_LIMIT = 50

_PRIORITY_RANK = {"urgent": 0, "high": 1, "normal": 2, "low": 3}


class HumanTaskService:
    """Read model for the task queue. Ordering and visibility are data, not UI."""

    def list_tasks(
        self,
        db: Session,
        *,
        tenant_id: UUID,
        viewer_role: str,
        viewer_id: UUID,
        status: str | None = None,
        task_type: str | None = None,
        limit: int = DEFAULT_LIMIT,
    ) -> Sequence[HumanTask]:
        statement = select(HumanTask).where(HumanTask.tenant_id == tenant_id)

        if viewer_role != Role.OWNER:
            statement = statement.where(
                or_(
                    HumanTask.assignee_role == str(viewer_role),
                    HumanTask.assignee_user_id == viewer_id,
                )
            )
        if status is not None:
            statement = statement.where(HumanTask.status == status)
        if task_type is not None:
            statement = statement.where(HumanTask.task_type == task_type)

        priority = case(_PRIORITY_RANK, value=HumanTask.priority, else_=len(_PRIORITY_RANK))
        statement = statement.order_by(
            priority,
            # A due date sorts before "no due date"; an overdue task is still the
            # most urgent thing in its priority band.
            HumanTask.due_at.asc().nulls_last(),
            HumanTask.created_at,
            HumanTask.id,
        ).limit(max(1, min(limit, MAX_LIMIT)))
        return list(db.execute(statement).scalars())


__all__ = ["DEFAULT_LIMIT", "MAX_LIMIT", "HumanTaskService"]
