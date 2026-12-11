"""Invoice HTML for the mock renderer. No legal wording or tax policy is invented."""

from __future__ import annotations

from html import escape

from travelos.billing.models import Invoice


def invoice_html(invoice: Invoice) -> str:
    """A minimal fixture document; the owner supplies the real format later."""

    rows = "".join(
        "<tr><td>{}</td><td>{}</td><td>{}</td></tr>".format(
            escape(str(line.get("label", ""))),
            escape(str(line.get("kind", ""))),
            escape(str(line.get("amount_paise", ""))),
        )
        for line in invoice.lines
    )
    return (
        "<!doctype html><html><head><meta charset='utf-8'><title>Invoice fixture</title></head>"
        "<body><h1>Invoice fixture</h1>"
        f"<p>{escape(invoice.series)}/{escape(invoice.financial_year)}/{invoice.number:06d} · "
        f"{escape(invoice.kind)} · {escape(invoice.status)}</p>"
        f"<p>Total: {invoice.total_paise} {escape(invoice.currency)}</p>"
        f"<table><thead><tr><th>Label</th><th>Kind</th><th>Paise</th></tr></thead>"
        f"<tbody>{rows}</tbody></table></body></html>"
    )


__all__ = ["invoice_html"]
