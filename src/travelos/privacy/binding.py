"""Approval binding for privacy export and erasure requests."""

from __future__ import annotations

import string
from collections.abc import Mapping
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.approval.models import ApprovalRequest
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.privacy.errors import (
    PrivacyConflictError,
    PrivacyNotFoundError,
    PrivacyValidationError,
)
from travelos.privacy.snapshot import CustomerSnapshot

COUNT_KEYS = frozenset(
    {
        "contacts",
        "consents",
        "travellers",
        "conversations",
        "messages",
        "inquiries",
        "message_drafts",
        "conversation_handoffs",
    }
)
_HEX = frozenset(string.hexdigits)


def proposal_for(snapshot: CustomerSnapshot, *, customer_id: UUID) -> dict[str, Any]:
    """The approval payload: exact snapshot digest plus aggregate counts only."""

    return {
        "customer_id": str(customer_id),
        "snapshot_digest": snapshot.digest,
        "counts": snapshot.counts,
    }


def load_approved_request(
    db: Session,
    *,
    approval_id: UUID,
    action_type: str,
    subject_type: str,
    tenant_id: UUID = DEFAULT_TENANT_ID,
    lock: bool = False,
) -> ApprovalRequest:
    statement = select(ApprovalRequest).where(
        ApprovalRequest.id == approval_id,
        ApprovalRequest.tenant_id == tenant_id,
    )
    if lock:
        statement = statement.with_for_update()
    approval = db.execute(statement).scalar_one_or_none()
    if approval is None:
        raise PrivacyNotFoundError("approval not found")
    if approval.action_type != action_type or approval.subject_type != subject_type:
        raise PrivacyConflictError("approval does not match this privacy action")
    if approval.status != "approved" or approval.final != approval.proposed:
        raise PrivacyConflictError("an approved request with an unchanged proposal is required")
    return approval


def parse_proposal(approval: ApprovalRequest) -> tuple[UUID, str, dict[str, int]]:
    """Validate and unpack the stored privacy proposal."""

    proposed: Mapping[str, Any] = approval.proposed or {}
    raw_customer = proposed.get("customer_id")
    try:
        customer_id = UUID(str(raw_customer))
    except (TypeError, ValueError) as exc:
        raise PrivacyValidationError("approved proposal has an invalid customer id") from exc
    if approval.subject_id != customer_id:
        raise PrivacyValidationError("approved proposal subject does not match the customer")

    digest = proposed.get("snapshot_digest")
    if (
        not isinstance(digest, str)
        or len(digest) != 64
        or any(character not in _HEX for character in digest)
    ):
        raise PrivacyValidationError("approved proposal has an invalid snapshot digest")

    raw_counts = proposed.get("counts")
    if not isinstance(raw_counts, Mapping) or set(raw_counts) != COUNT_KEYS:
        raise PrivacyValidationError("approved proposal has invalid snapshot counts")
    counts: dict[str, int] = {}
    for key in COUNT_KEYS:
        value = raw_counts.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise PrivacyValidationError("approved proposal has invalid snapshot counts")
        counts[key] = value
    return customer_id, digest.lower(), counts


__all__ = [
    "COUNT_KEYS",
    "load_approved_request",
    "parse_proposal",
    "proposal_for",
]
