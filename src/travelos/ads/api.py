"""Read-only ads endpoints for the staff dashboard.

Writes remain service-layer operations behind A1/Locked owner approvals; no
endpoint here creates campaigns, changes budgets or contacts an ad platform.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.ads.models import AdCampaign, AdConversion
from travelos.api.deps import AuthContext, get_db, require
from travelos.security.permissions import Permission

router = APIRouter(prefix="/ads", tags=["ads"])


class AdCampaignOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    platform: str
    name: str
    status: str
    daily_cap_paise: int
    monthly_cap_paise: int
    currency: str


class AdConversionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    booking_id: UUID
    campaign_id: UUID
    value_paise: int
    currency: str
    attribution_key: str
    status: str


@router.get("/campaigns", response_model=list[AdCampaignOut])
def list_campaigns(
    auth: Annotated[AuthContext, Depends(require(Permission.CRM_READ))],
    db: Annotated[Session, Depends(get_db)],
) -> list[AdCampaignOut]:
    rows = db.execute(
        select(AdCampaign)
        .where(AdCampaign.tenant_id == auth.user.tenant_id)
        .order_by(AdCampaign.created_at.desc())
    ).scalars()
    return [
        AdCampaignOut(
            id=row.id,
            platform=row.platform,
            name=row.name,
            status=row.status,
            daily_cap_paise=row.daily_cap_paise,
            monthly_cap_paise=row.monthly_cap_paise,
            currency=row.currency,
        )
        for row in rows
    ]


@router.get("/conversions", response_model=list[AdConversionOut])
def list_conversions(
    auth: Annotated[AuthContext, Depends(require(Permission.CRM_READ))],
    db: Annotated[Session, Depends(get_db)],
) -> list[AdConversionOut]:
    rows = db.execute(
        select(AdConversion)
        .where(AdConversion.tenant_id == auth.user.tenant_id)
        .order_by(AdConversion.created_at.desc())
    ).scalars()
    return [
        AdConversionOut(
            id=row.id,
            booking_id=row.booking_id,
            campaign_id=row.campaign_id,
            value_paise=row.value_paise,
            currency=row.currency,
            attribution_key=row.attribution_key,
            status=row.status,
        )
        for row in rows
    ]
