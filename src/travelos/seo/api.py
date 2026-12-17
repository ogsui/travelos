"""Public read endpoint for approved SEO pages (no PII, no auth)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from travelos.api.deps import get_db
from travelos.seo.service import SeoService

router = APIRouter(prefix="/seo", tags=["seo"])


class SeoPageOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: str
    kind: str
    title: str
    body: str
    sources: list[str]
    updated_at: str


@router.get("/pages", response_model=list[SeoPageOut])
def list_published_pages(
    db: Annotated[Session, Depends(get_db)],
) -> list[SeoPageOut]:
    return [SeoPageOut(**row) for row in SeoService(db).published_pages()]
