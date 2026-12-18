"""Deterministic digest/alerts/recommendations with no LLM-generated figures.

Every rendered number is a `Metric` carrying the query reference that produced
it. No date or free-form numeric text is interpolated into the body, so a test
can verify that every digit in a digest traces back to a query.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Metric:
    label: str
    value: int
    unit: str
    query_ref: str


@dataclass(frozen=True, slots=True)
class DigestSection:
    title: str
    metrics: tuple[Metric, ...]


@dataclass(frozen=True, slots=True)
class Digest:
    title: str
    sections: tuple[DigestSection, ...]


@dataclass(frozen=True, slots=True)
class RecommendationIn:
    kind: str
    reason_codes: tuple[str, ...]
    metric_refs: tuple[str, ...]

    @property
    def approval_proposed(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "reason_codes": list(self.reason_codes),
            "metric_refs": list(self.metric_refs),
        }


def _int(summary: Mapping[str, object], key: str) -> int:
    value = summary.get(key)
    return int(value) if isinstance(value, int) else 0


def build_digest(summary: Mapping[str, object]) -> Digest:
    headline: list[Metric] = [
        Metric("Revenue", _int(summary, "revenue_paise"), "paise", "analytics.revenue_paise"),
    ]
    for key, label, unit in (
        ("margin_paise", "Margin", "paise"),
        ("margin_bps", "Margin rate", "bps"),
        ("repeat_rate_bps", "Repeat rate", "bps"),
    ):
        value = summary.get(key)
        if isinstance(value, int):
            headline.append(Metric(label, value, unit, f"analytics.{key}"))

    funnel = summary.get("funnel", [])
    if not isinstance(funnel, list):
        funnel = []
    funnel_metrics = tuple(
        Metric(
            str(row.get("state", "unknown")),
            int(row.get("count", 0)),
            "inquiries",
            "analytics.funnel.count",
        )
        for row in funnel
        if isinstance(row, Mapping)
    ) or (Metric("No funnel data", 0, "inquiries", "analytics.funnel.count"),)

    sources = summary.get("lead_sources", [])
    if not isinstance(sources, list):
        sources = []
    source_metrics = tuple(
        Metric(
            str(row.get("source", "unknown")),
            int(row.get("leads", 0)),
            "leads",
            "analytics.lead_sources.leads",
        )
        for row in sources
        if isinstance(row, Mapping)
    ) or (Metric("No lead sources", 0, "leads", "analytics.lead_sources.leads"),)

    campaigns = summary.get("campaign_roi", [])
    if not isinstance(campaigns, list):
        campaigns = []
    campaign_metrics: list[Metric] = []
    for row in campaigns:
        if not isinstance(row, Mapping):
            continue
        campaign_metrics.extend(
            (
                Metric(
                    "Campaign spend",
                    int(row.get("spend_paise", 0)),
                    "paise",
                    "analytics.campaign_roi.spend_paise",
                ),
                Metric(
                    "Campaign conversions",
                    int(row.get("conversions", 0)),
                    "conversions",
                    "analytics.campaign_roi.conversions",
                ),
            )
        )
    if not campaign_metrics:
        campaign_metrics.append(
            Metric("No campaign data", 0, "paise", "analytics.campaign_roi.spend_paise")
        )

    return Digest(
        title="Weekly operations digest",
        sections=(
            DigestSection("Headline figures", tuple(headline)),
            DigestSection("Conversion funnel", funnel_metrics),
            DigestSection("Lead sources", source_metrics),
            DigestSection("Campaign ROI", tuple(campaign_metrics)),
        ),
    )


def render_digest(digest: Digest) -> str:
    lines = [digest.title]
    for section in digest.sections:
        lines.append(section.title)
        for metric in section.metrics:
            lines.append(
                f"{metric.label}: {metric.value} {metric.unit} [query: {metric.query_ref}]"
            )
    return "\n".join(lines)


def build_alerts(
    summary: Mapping[str, object], *, min_margin_bps: int, min_repeat_bps: int
) -> tuple[str, ...]:
    if min_margin_bps < 0 or min_repeat_bps < 0:
        raise ValueError("thresholds cannot be negative")
    reasons: list[str] = []
    margin = summary.get("margin_bps")
    repeat = summary.get("repeat_rate_bps")
    if isinstance(margin, int) and margin < min_margin_bps:
        reasons.append("margin_below_threshold")
    if isinstance(repeat, int) and repeat < min_repeat_bps:
        reasons.append("repeat_rate_below_threshold")
    return tuple(reasons)


def build_recommendations(
    summary: Mapping[str, object], *, min_margin_bps: int, min_repeat_bps: int
) -> tuple[RecommendationIn, ...]:
    reasons = build_alerts(summary, min_margin_bps=min_margin_bps, min_repeat_bps=min_repeat_bps)
    recommendations: list[RecommendationIn] = []
    if "margin_below_threshold" in reasons:
        recommendations.append(
            RecommendationIn(
                kind="review_ad_spend",
                reason_codes=("margin_below_threshold",),
                metric_refs=("analytics.margin_bps", "analytics.campaign_roi.spend_paise"),
            )
        )
    if "repeat_rate_below_threshold" in reasons:
        recommendations.append(
            RecommendationIn(
                kind="review_destination_focus",
                reason_codes=("repeat_rate_below_threshold",),
                metric_refs=("analytics.repeat_rate_bps", "analytics.funnel.count"),
            )
        )
    return tuple(recommendations)
