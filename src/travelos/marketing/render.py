"""Template slot filling, AI-image labels and short-video scripts (task 027b).

Only approved slots are replaced; no provider text or asset is invented. Video
output is a deterministic script, not a rendered media file.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

from travelos.marketing.models import ContentAsset

if TYPE_CHECKING:
    from travelos.marketing.models import ContentIdea

_SLOT = re.compile(r"\{\{([a-z_][a-z0-9_]*)\}\}")


class TemplateError(Exception):
    """A template references a slot that was not supplied."""


def fill_slots(template: str, slots: Mapping[str, str]) -> str:
    required = set(_SLOT.findall(template))
    missing = sorted(required - slots.keys())
    unknown = sorted(set(slots) - required)
    if missing or unknown:
        raise TemplateError(f"missing={','.join(missing)} unknown={','.join(unknown)}")
    return _SLOT.sub(lambda match: slots[match.group(1)], template)


def asset_label(asset: ContentAsset) -> str | None:
    """Platform-visible label for AI-generated imagery; None for licensed/own."""

    return "AI-generated" if asset.ai_generated else None


def video_script(
    idea: ContentIdea,
    *,
    template: str,
    slots: Mapping[str, str],
    assets: Sequence[ContentAsset],
) -> dict[str, object]:
    """Deterministic short-video script from an approved template."""

    if not template.strip():
        raise TemplateError("empty_template")
    for asset in assets:
        if not asset.licence.strip():
            raise TemplateError("asset_without_licence")
    return {
        "idea_id": str(idea.id),
        "title": idea.title,
        "scenes": [
            {
                "caption": fill_slots(template, slots),
                "assets": [
                    {
                        "ref": asset.ref,
                        "source": asset.source,
                        "licence": asset.licence,
                        "label": asset_label(asset),
                    }
                    for asset in assets
                ],
            }
        ],
    }


__all__ = ["TemplateError", "asset_label", "fill_slots", "video_script"]
