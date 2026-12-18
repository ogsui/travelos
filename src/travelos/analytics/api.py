"""Role-gated analytics read endpoint for the staff dashboard."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from travelos.analytics.metrics import margin_visible
from travelos.analytics.service import AnalyticsService
from travelos.api.deps import AuthContext, get_current_auth, get_db
from travelos.security.permissions import Permission, permissions_for

router = APIRouter(prefix="/analytics", tags=["analytics"])


def analytics_access(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
) -> AuthContext:
    """Agents and finance roles may read dashboards; other roles may not."""

    permissions = permissions_for(auth.user.role)
    if Permission.CRM_READ not in permissions and Permission.REPORTS_READ not in permissions:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="permission_denied")
    return auth


class AnalyticsOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revenue_paise: int
    margin_paise: int | None
    margin_bps: int | None
    product_mix: list[dict[str, object]]
    funnel: list[dict[str, object]]
    lead_sources: list[dict[str, object]]
    destinations: list[dict[str, object]]
    campaign_roi: list[dict[str, object]]
    repeat_rate_bps: int | None
    agent_performance: list[dict[str, object]]
    outstanding_payments: list[dict[str, object]]
    response_times: list[dict[str, object]]


@router.get("/summary", response_model=AnalyticsOut)
def analytics_summary(
    auth: Annotated[AuthContext, Depends(analytics_access)],
    db: Annotated[Session, Depends(get_db)],
) -> AnalyticsOut:
    include_margins = margin_visible(auth.user.role)
    return AnalyticsOut(
        **AnalyticsService(db, tenant_id=auth.user.tenant_id).summary(
            include_margins=include_margins
        )
    )
