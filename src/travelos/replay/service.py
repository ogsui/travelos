"""Replay synthetic inquiries into real quote PDFs (task 018b).

This is a demo/verification tool: it runs only in MODE=test, uses only the
committed synthetic dataset and a synthetic presentation fixture, writes nothing
outside the chosen output directory, and never sends a message. The margins,
tax rows and brand text here are obviously fake engineering values, not owner
policy; the real owner config stays NEEDS_CONFIG until supplied and approved.
"""

from __future__ import annotations

import hashlib
import json
import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from travelos.core.audit import Actor
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.core.models import User
from travelos.inquiry.models import Inquiry, RequirementRow
from travelos.inquiry.requirement import Requirement
from travelos.packages.builder import build_package
from travelos.packages.models import ComponentType
from travelos.packages.store import ItineraryStore
from travelos.pricing.calculator import ItemCost, PriceRequest, PriceResult, price_quote
from travelos.pricing.models import (
    CompetitorPolicy,
    CustomerSegment,
    GatewayFeePolicy,
    GstBasis,
    MarginCombination,
    MarginRule,
    PricingProduct,
    PricingRuleSet,
    RevalidationTolerance,
    RoundingMode,
    RoundingRule,
    TcsPolicy,
)
from travelos.pricing.store import PricingStore
from travelos.pricing.tax import TaxRateRow, TaxTable
from travelos.quotes.pdf import render_pdf
from travelos.quotes.rendering import QuoteRenderer
from travelos.quotes.store import QuoteStore
from travelos.suppliers.models import CancellationRules, FareRules, Offer

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

DEFAULT_INQUIRIES = Path("data/synthetic/inquiries.jsonl")
DEFAULT_PRESENTATION = Path("data/synthetic/quote_presentation.yaml")
DEFAULT_COUNT = 20

_PRODUCTS: dict[ComponentType, PricingProduct] = {
    ComponentType.FLIGHT: PricingProduct.FLIGHT_DOMESTIC,
    ComponentType.HOTEL: PricingProduct.HOTEL,
    ComponentType.TRANSFER: PricingProduct.TRANSFER,
    ComponentType.ACTIVITY: PricingProduct.ACTIVITY,
    ComponentType.VISA: PricingProduct.VISA,
}


@dataclass(frozen=True, slots=True)
class ReplayCase:
    id: str
    requirement: Requirement
    raw_message: str
    channel: str
    language: str


@dataclass(frozen=True, slots=True)
class ReplayOutcome:
    case_id: str
    quote_id: UUID | None
    revision: int | None
    total_paise: int | None
    pdf_path: str | None
    pdf_sha256: str | None
    seconds: float
    status: str
    error: str | None
    components: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "case_id": self.case_id,
            "quote_id": str(self.quote_id) if self.quote_id else None,
            "revision": self.revision,
            "total_paise": self.total_paise,
            "pdf_path": self.pdf_path,
            "pdf_sha256": self.pdf_sha256,
            "seconds": round(self.seconds, 4),
            "status": self.status,
            "error": self.error,
            "components": list(self.components),
        }


@dataclass(frozen=True, slots=True)
class ReplayReport:
    generated_at: datetime
    mode: str
    outcomes: tuple[ReplayOutcome, ...]

    @property
    def ok_count(self) -> int:
        return sum(1 for item in self.outcomes if item.status == "ok")

    @property
    def p95_seconds(self) -> float:
        if not self.outcomes:
            return 0.0
        ordered = sorted(item.seconds for item in self.outcomes)
        return ordered[math.ceil(0.95 * len(ordered)) - 1]

    def to_dict(self) -> dict[str, object]:
        return {
            "generated_at": self.generated_at.isoformat(),
            "mode": self.mode,
            "case_count": len(self.outcomes),
            "ok_count": self.ok_count,
            "p95_seconds": round(self.p95_seconds, 4),
            "outcomes": [item.to_dict() for item in self.outcomes],
        }


def load_cases(
    path: Path = DEFAULT_INQUIRIES, limit: int = DEFAULT_COUNT
) -> tuple[ReplayCase, ...]:
    """Take the first N synthetic inquiries whose gold requirement is complete."""

    cases: list[ReplayCase] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or len(cases) >= limit:
            continue
        row = json.loads(line)
        if row.get("missing_fields") or not isinstance(row.get("gold_requirement"), dict):
            continue
        requirement = Requirement.model_validate(row["gold_requirement"])
        cases.append(
            ReplayCase(
                id=str(row["id"]),
                requirement=requirement,
                raw_message=str(row["raw_message"]),
                channel=str(row["channel"]),
                language=str(row["language"]),
            )
        )
    return tuple(cases)


def _rules() -> PricingRuleSet:
    """Synthetic pricing values for the demo only; never owner policy."""

    margins = {
        product: MarginRule(min_paise=5_000, min_bps=300, target_bps=800, max_bps=1_500)
        for product in PricingProduct
    }
    return PricingRuleSet(
        version=1,
        rounding=RoundingRule(mode=RoundingMode.NEAREST, step_paise=100),
        quote_validity_hours=168,
        revalidation=RevalidationTolerance(absolute_paise=50_000, percent_bps=200),
        forex_buffer_bps=150,
        gateway_fee_policy=GatewayFeePolicy.PASSTHROUGH,
        margin_combination=MarginCombination.MAX,
        margins=margins,
        segment_discount_budget_bps={segment: 200 for segment in CustomerSegment},
        competitor=CompetitorPolicy(
            max_age=timedelta(hours=24), min_comparability=80, undercut_paise=10_000
        ),
        tax_table_version=1,
        gst_basis_by_product={product: GstBasis.COMMISSION for product in PricingProduct},
        tcs=TcsPolicy(enabled=False),
    )


def _tax_table() -> TaxTable:
    return TaxTable(
        version=1,
        approved_by_accountant=True,
        approved_on=date(2026, 1, 1),
        rows=tuple(
            TaxRateRow(
                product=product,
                basis=GstBasis.COMMISSION,
                rate_bps=500,
                reference=f"synthetic-{product.value}",
            )
            for product in PricingProduct
        ),
    )


def _offers(case: ReplayCase, now: datetime) -> tuple[Offer, ...]:
    net = max(50_000, (case.requirement.budget_paise or 100_000) // 10)
    destination = case.requirement.destinations[0] if case.requirement.destinations else "Goa"
    origin = case.requirement.origin_city or "Delhi"
    fares = FareRules(
        cancellation=CancellationRules(refundable=True, cancellation_days=7, change_fee_paise=0)
    )
    return (
        Offer(
            supplier="Synthetic Air",
            offer_id=f"{case.id}-out",
            product_type="flight",
            name="Synthetic outbound flight",
            city=destination,
            route=f"{origin}-{destination}",
            net_paise=net,
            taxes_paise=0,
            available_count=9,
            fare_rules=fares,
            fetched_at=now,
            expires_at=now + timedelta(hours=1),
        ),
        Offer(
            supplier="Synthetic Air",
            offer_id=f"{case.id}-back",
            product_type="flight",
            name="Synthetic return flight",
            city=origin,
            route=f"{destination}-{origin}",
            net_paise=net,
            taxes_paise=0,
            available_count=9,
            fare_rules=fares,
            fetched_at=now,
            expires_at=now + timedelta(hours=1),
        ),
        Offer(
            supplier="Synthetic Hotels",
            offer_id=f"{case.id}-hotel",
            product_type="hotel",
            name="Synthetic hotel",
            city=destination,
            route=None,
            net_paise=net // 2,
            taxes_paise=0,
            available_count=9,
            fare_rules=fares,
            fetched_at=now,
            expires_at=now + timedelta(hours=1),
        ),
        Offer(
            supplier="Synthetic Transfers",
            offer_id=f"{case.id}-transfer",
            product_type="transfer",
            name="Synthetic transfer",
            city=destination,
            route=None,
            net_paise=net // 10,
            taxes_paise=0,
            available_count=9,
            fare_rules=fares,
            fetched_at=now,
            expires_at=now + timedelta(hours=1),
        ),
    )


def _prepare(db: Session, *, now: datetime) -> tuple[UUID, UUID]:
    """Store the synthetic rule set and tax table once for the whole replay."""

    user = User(
        tenant_id=DEFAULT_TENANT_ID,
        email=f"replay-{uuid4().hex[:8]}@example.test",
        password_hash="x" * 20,
        role="owner",
    )
    db.add(user)
    db.flush()
    pricing = PricingStore(db)
    rules = pricing.save_rule_set(
        _rules(), approved_by=user.id, approved_at=now, active_from=now - timedelta(hours=1)
    )
    tax = pricing.save_tax_table(
        _tax_table(), approved_by=user.id, active_from=now - timedelta(hours=1)
    )
    return rules.id, tax.id


def replay(
    db: Session,
    cases: tuple[ReplayCase, ...],
    *,
    presentation_path: Path,
    output_dir: Path,
    now: datetime | None = None,
    pdf_renderer: Callable[[str], bytes] = render_pdf,
    mode: str = "test",
) -> ReplayReport:
    """Run each case through inquiry -> package -> price -> quote -> PDF."""

    instant = now or datetime.now(UTC)
    output_dir.mkdir(parents=True, exist_ok=True)
    actor = Actor.system()
    rule_set_id, tax_table_id = _prepare(db, now=instant)
    outcomes: list[ReplayOutcome] = []

    for case in cases:
        started = time.perf_counter()
        try:
            inquiry = Inquiry(tenant_id=DEFAULT_TENANT_ID, trip_type=case.requirement.trip_type)
            db.add(inquiry)
            db.flush()
            db.add(
                RequirementRow(
                    tenant_id=DEFAULT_TENANT_ID,
                    inquiry_id=inquiry.id,
                    version=1,
                    data=case.requirement.model_dump(mode="json"),
                    field_confidence={},
                    source_spans={},
                    missing_fields=[],
                    prompt_name="synthetic-replay",
                    prompt_version=1,
                    provider="synthetic",
                    model="synthetic",
                )
            )
            build = build_package(case.requirement, _offers(case, instant), now=instant)
            if build.itinerary is None:
                raise ValueError("the synthetic package produced no itinerary")
            itinerary = ItineraryStore(db).record(build.itinerary, inquiry_id=inquiry.id)

            items = tuple(
                ItemCost(
                    reference=component.offer.offer_id,
                    product=_PRODUCTS[component.component_type],
                    net=component.cost,
                )
                for day in build.itinerary.days
                for component in day.components
            )
            if not items:
                raise ValueError("the synthetic package produced no priced items")
            pricing = PricingStore(db)
            stored_rules = pricing.get_rule_set(rule_set_id)
            stored_tax = pricing.get_tax_table(tax_table_id)
            if stored_rules is None or stored_tax is None:
                raise ValueError("the synthetic pricing fixture was not stored")
            request = PriceRequest(
                rules=stored_rules.rules,
                tax_table=stored_tax.table,
                items=items,
                segment=CustomerSegment.NEW,
                now=instant,
            )
            result: PriceResult = price_quote(request)
            calculation = pricing.record_calculation(
                request,
                result,
                rule_set_id=rule_set_id,
                tax_table_id=tax_table_id,
                actor=actor,
            )
            quote = QuoteStore(db).create(
                calculation_id=calculation.id,
                itinerary_id=itinerary.id,
                inquiry_id=inquiry.id,
            )
            total = QuoteStore(db).load(quote.id).current.total.paise
            rendered = QuoteRenderer(
                db,
                presentation_path=presentation_path,
                pdf_renderer=pdf_renderer,
            ).render_quote(quote.id, now=instant, actor=actor, as_pdf=True)
            pdf = rendered.pdf
            if not pdf:
                raise ValueError("the renderer returned no PDF")
            path = output_dir / f"{case.id}.pdf"
            path.write_bytes(pdf)
            outcomes.append(
                ReplayOutcome(
                    case_id=case.id,
                    quote_id=quote.id,
                    revision=1,
                    total_paise=total,
                    pdf_path=str(path),
                    pdf_sha256=hashlib.sha256(pdf).hexdigest(),
                    seconds=time.perf_counter() - started,
                    status="ok",
                    error=None,
                    components=tuple(
                        sorted(
                            {
                                component.component_type.value
                                for day in build.itinerary.days
                                for component in day.components
                            }
                        )
                    ),
                )
            )
        except Exception as exc:  # one bad synthetic case must not hide the others
            outcomes.append(
                ReplayOutcome(
                    case_id=case.id,
                    quote_id=None,
                    revision=None,
                    total_paise=None,
                    pdf_path=None,
                    pdf_sha256=None,
                    seconds=time.perf_counter() - started,
                    status="error",
                    error=f"{type(exc).__name__}: {exc}"[:300],
                )
            )
    return ReplayReport(generated_at=instant, mode=mode, outcomes=tuple(outcomes))


__all__ = [
    "DEFAULT_COUNT",
    "DEFAULT_INQUIRIES",
    "DEFAULT_PRESENTATION",
    "ReplayCase",
    "ReplayOutcome",
    "ReplayReport",
    "load_cases",
    "replay",
]
