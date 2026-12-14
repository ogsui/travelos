"""Document bundle HTML for the mock renderer.

Visa wording is only shown when a verified, staff-approved source supplies it;
otherwise the section says "To be confirmed". Weather and FX values are displayed
only when supplied by the caller — no provider data is invented here.
"""

from __future__ import annotations

import json
from html import escape

from travelos.documents.models import DocumentBundle, TravelDocument


def bundle_html(
    bundle: DocumentBundle,
    documents: tuple[TravelDocument, ...],
    *,
    weather: str | None = None,
    fx: str | None = None,
    visa_source_verified: bool = False,
    visa_text: str | None = None,
) -> str:
    parts = [
        "<!doctype html><html><head><meta charset='utf-8'><title>Travel documents</title></head><body>",
        f"<h1>Travel documents bundle {escape(str(bundle.id))}</h1>",
    ]
    for document in documents:
        data = json.dumps(document.data, ensure_ascii=False, sort_keys=True)
        parts.append(
            f"<section><h2>{escape(document.kind)} · {escape(document.reference)}</h2>"
            f"<pre>{escape(data)}</pre></section>"
        )
    parts.append(f"<section><h2>Weather</h2><p>{escape(weather or 'Not available')}</p></section>")
    parts.append(f"<section><h2>Currency</h2><p>{escape(fx or 'Not available')}</p></section>")
    visa = visa_text if visa_source_verified and visa_text else "To be confirmed"
    parts.append(f"<section><h2>Visa</h2><p>{escape(visa)}</p></section>")
    parts.append("</body></html>")
    return "".join(parts)


__all__ = ["bundle_html"]
