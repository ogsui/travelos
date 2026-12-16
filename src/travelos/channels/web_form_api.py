"""Public web-form submission endpoint."""

from __future__ import annotations

import re
from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator
from sqlalchemy.orm import Session

from travelos.api.deps import get_audit_writer, get_db
from travelos.channels.web_form import (
    RateLimitStore,
    WebFormRateLimited,
    WebFormRateLimitUnavailable,
    WebFormService,
)
from travelos.core.audit import AuditWriter
from travelos.inquiry.attribution import (
    LeadAttribution,
    clean_attribution_value,
    clean_referral_code,
    clean_referrer,
)
from travelos.inquiry.attribution_service import link_web_form_submission

router = APIRouter(prefix="/channels", tags=["channels"])
_EMAIL_SHAPE = re.compile(r"^[^\s@]{1,64}@[^\s@.]{1,63}(?:\.[^\s@.]{1,63})+$")


class WebFormSubmissionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    submission_id: UUID
    name: Annotated[str, Field(min_length=1, max_length=200)]
    email: Annotated[str | None, Field(default=None, max_length=320)]
    phone: Annotated[str | None, Field(default=None, max_length=40)]
    message: Annotated[str, Field(min_length=1, max_length=5000)]
    website: Annotated[str, Field(default="", max_length=500)]

    # CH-3: UTM/campaign, referrer and referral code are captured on every lead.
    utm_source: Annotated[str | None, Field(default=None, max_length=200)] = None
    utm_medium: Annotated[str | None, Field(default=None, max_length=200)] = None
    utm_campaign: Annotated[str | None, Field(default=None, max_length=200)] = None
    utm_term: Annotated[str | None, Field(default=None, max_length=200)] = None
    utm_content: Annotated[str | None, Field(default=None, max_length=200)] = None
    referrer: Annotated[str | None, Field(default=None, max_length=500)] = None
    referral_code: Annotated[str | None, Field(default=None, max_length=64)] = None

    @field_validator(
        "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "referral_code"
    )
    @classmethod
    def clean_bounded_attribution(cls, value: str | None, info: ValidationInfo) -> str | None:
        if info.field_name == "referral_code":
            return clean_referral_code(value)
        return clean_attribution_value(value, field=info.field_name or "attribution")

    @field_validator("referrer")
    @classmethod
    def clean_referrer_origin(cls, value: str | None) -> str | None:
        return clean_referrer(value)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not _EMAIL_SHAPE.fullmatch(normalized):
            raise ValueError("email address is invalid")
        return normalized

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        from travelos.crm.fingerprints import normalize_contact_value

        try:
            return normalize_contact_value("phone", value)
        except ValueError as exc:
            raise ValueError("phone number is invalid") from exc

    @field_validator("name", "message")
    @classmethod
    def trim_required_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("field must not be blank")
        return normalized

    @model_validator(mode="after")
    def require_contact(self) -> WebFormSubmissionIn:
        if self.email is None and self.phone is None:
            raise ValueError("provide an email address or phone number")
        return self


class WebFormSubmissionOut(BaseModel):
    accepted: bool = True
    duplicate: bool = False


def _rate_limiter(request: Request) -> RateLimitStore:
    return cast(RateLimitStore, request.app.state.web_form_rate_limiter)


@router.post("/web-form", response_model=WebFormSubmissionOut, status_code=status.HTTP_202_ACCEPTED)
def submit_web_form(
    payload: WebFormSubmissionIn,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
    limiter: Annotated[RateLimitStore, Depends(_rate_limiter)],
) -> WebFormSubmissionOut:
    # Honeypot responses intentionally match successful responses and create no records.
    if payload.website:
        return WebFormSubmissionOut(duplicate=False)
    source_ip = request.client.host if request.client is not None else "unknown"
    try:
        result = WebFormService(limiter).submit(
            db,
            submission_id=payload.submission_id,
            message=payload.message,
            source_ip=source_ip,
        )
    except WebFormRateLimited as exc:
        raise HTTPException(status_code=429, detail="submission_rate_limited") from exc
    except WebFormRateLimitUnavailable as exc:
        raise HTTPException(status_code=503, detail="submission_temporarily_unavailable") from exc
    if not result.duplicate:
        link_web_form_submission(
            db,
            result=result,
            attribution=LeadAttribution(
                utm_source=payload.utm_source,
                utm_medium=payload.utm_medium,
                utm_campaign=payload.utm_campaign,
                utm_term=payload.utm_term,
                utm_content=payload.utm_content,
                referrer=payload.referrer,
                referral_code=payload.referral_code,
            ),
            audit=audit,
        )
    db.commit()
    return WebFormSubmissionOut(duplicate=result.duplicate)
