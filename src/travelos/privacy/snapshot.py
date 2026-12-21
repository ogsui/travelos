"""Deterministic stored-data snapshot for customer export and erasure.

The snapshot contains only rows already stored for one customer and their
linked conversations, inquiries, drafts and handoffs. It never recomputes
prices or derives new facts. The approval request binds the exact snapshot by
SHA-256 over canonical JSON, while only aggregate counts and the digest enter
the approval payload (never PII).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, Select, or_, select
from sqlalchemy.orm import Session

from travelos.channels.models import Conversation, Message
from travelos.conversation.models import ConversationHandoff
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.crm.models import Consent, Contact, Customer, Traveller
from travelos.inquiry.models import Inquiry, MessageDraft
from travelos.privacy.errors import PrivacyNotFoundError


def _id(value: UUID | None) -> str | None:
    return str(value) if value is not None else None


def _iso(value: datetime | date | None) -> str | None:
    return value.isoformat() if value is not None else None


def canonical_json(payload: Any) -> bytes:
    """Canonical JSON bytes used for the snapshot digest."""

    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


@dataclass(frozen=True, slots=True)
class CustomerSnapshot:
    customer: dict[str, Any]
    contacts: list[dict[str, Any]]
    consents: list[dict[str, Any]]
    travellers: list[dict[str, Any]]
    conversations: list[dict[str, Any]]
    messages: list[dict[str, Any]]
    inquiries: list[dict[str, Any]]
    message_drafts: list[dict[str, Any]]
    conversation_handoffs: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "customer": self.customer,
            "contacts": self.contacts,
            "consents": self.consents,
            "travellers": self.travellers,
            "conversations": self.conversations,
            "messages": self.messages,
            "inquiries": self.inquiries,
            "message_drafts": self.message_drafts,
            "conversation_handoffs": self.conversation_handoffs,
        }

    @property
    def digest(self) -> str:
        return hashlib.sha256(canonical_json(self.to_dict())).hexdigest()

    @property
    def counts(self) -> dict[str, int]:
        return {
            "contacts": len(self.contacts),
            "consents": len(self.consents),
            "travellers": len(self.travellers),
            "conversations": len(self.conversations),
            "messages": len(self.messages),
            "inquiries": len(self.inquiries),
            "message_drafts": len(self.message_drafts),
            "conversation_handoffs": len(self.conversation_handoffs),
        }


def _customer_dict(row: Customer) -> dict[str, Any]:
    return {
        "id": _id(row.id),
        "customer_type": row.customer_type,
        "display_name": row.display_name,
        "segment": row.segment,
        "owner_user_id": _id(row.owner_user_id),
        "lifetime_value_paise": int(row.lifetime_value_paise),
        "lifetime_value_currency": row.lifetime_value_currency,
        "source_id": _id(row.source_id),
        "merged_into_customer_id": _id(row.merged_into_customer_id),
        "merged_at": _iso(row.merged_at),
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }


def _contact_dict(row: Contact) -> dict[str, Any]:
    return {
        "id": _id(row.id),
        "customer_id": _id(row.customer_id),
        "channel": row.channel,
        "value": row.value,
        "verified": bool(row.verified),
        "is_primary": bool(row.is_primary),
        "language": row.language,
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }


def _consent_dict(row: Consent) -> dict[str, Any]:
    return {
        "id": _id(row.id),
        "contact_id": _id(row.contact_id),
        "channel": row.channel,
        "purpose": row.purpose,
        "status": row.status,
        "source": row.source,
        "proof_ref": row.proof_ref,
        "granted_at": _iso(row.granted_at),
        "withdrawn_at": _iso(row.withdrawn_at),
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }


def _traveller_dict(row: Traveller) -> dict[str, Any]:
    return {
        "id": _id(row.id),
        "customer_id": _id(row.customer_id),
        "full_name_as_passport": row.full_name_as_passport,
        "dob": _iso(row.dob),
        "gender": row.gender,
        "passport_no": row.passport_no,
        "passport_expiry": _iso(row.passport_expiry),
        "nationality": row.nationality,
        "is_minor": bool(row.is_minor),
        "meal_pref": row.meal_pref,
        "seat_pref": row.seat_pref,
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }


def _conversation_dict(row: Conversation) -> dict[str, Any]:
    return {
        "id": _id(row.id),
        "customer_id": _id(row.customer_id),
        "contact_id": _id(row.contact_id),
        "channel": row.channel,
        "external_thread_id": row.external_thread_id,
        "status": row.status,
        "last_inbound_at": _iso(row.last_inbound_at),
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }


def _message_dict(row: Message) -> dict[str, Any]:
    return {
        "id": _id(row.id),
        "conversation_id": _id(row.conversation_id),
        "direction": row.direction,
        "channel": row.channel,
        "body": row.body,
        "media_refs": list(row.media_refs or []),
        "template_id": row.template_id,
        "external_id": row.external_id,
        "status": row.status,
        "occurred_at": _iso(row.occurred_at),
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }


def _inquiry_dict(row: Inquiry) -> dict[str, Any]:
    return {
        "id": _id(row.id),
        "customer_id": _id(row.customer_id),
        "conversation_id": _id(row.conversation_id),
        "source_id": _id(row.source_id),
        "state": row.state,
        "trip_type": row.trip_type,
        "urgency": row.urgency,
        "assigned_user_id": _id(row.assigned_user_id),
        "lost_reason": row.lost_reason,
        "duplicate_of_inquiry_id": _id(row.duplicate_of_inquiry_id),
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }


def _draft_dict(row: MessageDraft) -> dict[str, Any]:
    return {
        "id": _id(row.id),
        "inquiry_id": _id(row.inquiry_id),
        "conversation_id": _id(row.conversation_id),
        "contact_id": _id(row.contact_id),
        "channel": row.channel,
        "body": row.body,
        "kind": row.kind,
        "template_key": row.template_key,
        "question_codes": list(row.question_codes or []),
        "status": row.status,
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }


def _handoff_dict(row: ConversationHandoff) -> dict[str, Any]:
    return {
        "id": _id(row.id),
        "inquiry_id": _id(row.inquiry_id),
        "conversation_id": _id(row.conversation_id),
        "human_task_id": _id(row.human_task_id),
        "triggers": list(row.triggers or []),
        "summary": row.summary,
        "summary_version": int(row.summary_version),
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }


def _select(model: type[Any], lock: bool) -> Select[Any]:
    statement = select(model)
    return statement.with_for_update() if lock else statement


def load_customer_snapshot(
    db: Session,
    *,
    customer_id: UUID,
    tenant_id: UUID = DEFAULT_TENANT_ID,
    lock: bool = False,
) -> CustomerSnapshot:
    """Load every stored row linked to one customer, deterministically ordered."""

    customer: Customer | None = db.execute(
        _select(Customer, lock).where(
            Customer.id == customer_id,
            Customer.tenant_id == tenant_id,
        )
    ).scalar_one_or_none()
    if customer is None:
        raise PrivacyNotFoundError("customer not found")

    contacts: list[Contact] = list(
        db.execute(
            _select(Contact, lock)
            .where(Contact.tenant_id == tenant_id, Contact.customer_id == customer_id)
            .order_by(Contact.id)
        ).scalars()
    )
    contact_ids = [row.id for row in contacts]

    consents: list[Consent] = []
    if contact_ids:
        consents = list(
            db.execute(
                _select(Consent, lock)
                .where(Consent.tenant_id == tenant_id, Consent.contact_id.in_(contact_ids))
                .order_by(Consent.id)
            ).scalars()
        )

    travellers: list[Traveller] = list(
        db.execute(
            _select(Traveller, lock)
            .where(Traveller.tenant_id == tenant_id, Traveller.customer_id == customer_id)
            .order_by(Traveller.id)
        ).scalars()
    )

    conversation_filter = Conversation.customer_id == customer_id
    if contact_ids:
        conversation_filter = or_(conversation_filter, Conversation.contact_id.in_(contact_ids))
    conversations: list[Conversation] = list(
        db.execute(
            _select(Conversation, lock)
            .where(Conversation.tenant_id == tenant_id, conversation_filter)
            .order_by(Conversation.id)
        ).scalars()
    )
    conversation_ids = [row.id for row in conversations]

    messages: list[Message] = []
    if conversation_ids:
        messages = list(
            db.execute(
                _select(Message, lock)
                .where(
                    Message.tenant_id == tenant_id,
                    Message.conversation_id.in_(conversation_ids),
                )
                .order_by(Message.occurred_at, Message.id)
            ).scalars()
        )

    inquiry_filter = Inquiry.customer_id == customer_id
    if conversation_ids:
        inquiry_filter = or_(inquiry_filter, Inquiry.conversation_id.in_(conversation_ids))
    inquiries: list[Inquiry] = list(
        db.execute(
            _select(Inquiry, lock)
            .where(Inquiry.tenant_id == tenant_id, inquiry_filter)
            .order_by(Inquiry.id)
        ).scalars()
    )
    inquiry_ids = [row.id for row in inquiries]

    draft_filter: ColumnElement[bool] | None = (
        MessageDraft.inquiry_id.in_(inquiry_ids) if inquiry_ids else None
    )
    if conversation_ids:
        conversation_drafts = MessageDraft.conversation_id.in_(conversation_ids)
        draft_filter = (
            or_(draft_filter, conversation_drafts)
            if draft_filter is not None
            else conversation_drafts
        )
    drafts: list[MessageDraft] = []
    if draft_filter is not None:
        drafts = list(
            db.execute(
                _select(MessageDraft, lock)
                .where(MessageDraft.tenant_id == tenant_id, draft_filter)
                .order_by(MessageDraft.id)
            ).scalars()
        )

    handoffs: list[ConversationHandoff] = []
    if inquiry_ids:
        handoffs = list(
            db.execute(
                _select(ConversationHandoff, lock)
                .where(
                    ConversationHandoff.tenant_id == tenant_id,
                    ConversationHandoff.inquiry_id.in_(inquiry_ids),
                )
                .order_by(ConversationHandoff.id)
            ).scalars()
        )

    return CustomerSnapshot(
        customer=_customer_dict(customer),
        contacts=[_contact_dict(row) for row in contacts],
        consents=[_consent_dict(row) for row in consents],
        travellers=[_traveller_dict(row) for row in travellers],
        conversations=[_conversation_dict(row) for row in conversations],
        messages=[_message_dict(row) for row in messages],
        inquiries=[_inquiry_dict(row) for row in inquiries],
        message_drafts=[_draft_dict(row) for row in drafts],
        conversation_handoffs=[_handoff_dict(row) for row in handoffs],
    )


__all__ = [
    "CustomerSnapshot",
    "canonical_json",
    "load_customer_snapshot",
]
