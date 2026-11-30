"""Quote and invoice PDFs (docs/adr/0010-quotes-invoices.md), rendered from
the frozen document only - parties, lines and totals as stored - in Dutch,
deterministic bytes like the customer report."""

import io
from decimal import Decimal
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.commercial.lines import UNIT_LABELS_NL, LineUnit, parse_lines, totals
from app.reports.pdf import INK, MUTED, PANEL, RULE, STYLES, fmt_date


def euro(cents: int) -> str:
    whole, part = divmod(abs(cents), 100)
    grouped = f"{whole:,}".replace(",", ".")
    return f"{'-' if cents < 0 else ''}€ {grouped},{part:02d}"


def _quantity(value: Decimal) -> str:
    text = f"{value:,.3f}".rstrip("0").rstrip(".")
    return text.replace(",", "\u0000").replace(".", ",").replace("\u0000", ".") or "0"


def _p(text: str, style: str = "body") -> Paragraph:
    return Paragraph(escape(text), STYLES[style])


def _address(party: dict | None) -> list[str]:
    if not party:
        return []
    lines = [party.get("name") or ""]
    if party.get("address_line"):
        lines.append(party["address_line"])
    place = " ".join(p for p in (party.get("postal_code"), party.get("city")) if p)
    if place:
        lines.append(place)
    if party.get("country_code") and party["country_code"] != "NL":
        lines.append(party["country_code"])
    return [line for line in lines if line]


def render_document_pdf(document: dict) -> bytes:
    """`document`: kind ("quote"/"invoice"), number, issue_date, valid_until or
    due_date, parties, lines, notes, terms."""
    kind = document["kind"]
    parties = document["parties"]
    sender, customer, job = parties["sender"], parties.get("customer"), parties.get("job") or {}
    lines = parse_lines(document["lines"])
    result = totals(lines)
    credits = document.get("credits_number")  # a credit invoice: amounts count negative
    factor = -1 if credits else 1

    story: list = []
    sender_block = _address(sender)
    ids = [
        f"KvK {sender['kvk_number']}" if sender.get("kvk_number") else None,
        f"btw {sender['vat_number']}" if sender.get("vat_number") else None,
        f"IBAN {sender['iban']}" if kind == "invoice" and sender.get("iban") else None,
    ]
    header = Table(
        [
            [
                Paragraph("<br/>".join(escape(x) for x in _address(customer)) or "&nbsp;", STYLES["body"]),
                Paragraph(
                    "<br/>".join(escape(x) for x in sender_block + [i for i in ids if i]), STYLES["small"]
                ),
            ]
        ],
        colWidths=[95 * mm, 75 * mm],
    )
    header.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    story += [header, Spacer(1, 10 * mm)]

    title = "Offerte" if kind == "quote" else ("Creditfactuur" if credits else "Factuur")
    story.append(_p(f"{title} {document['number']}", "title"))
    meta = [("Datum", fmt_date(document["issue_date"]))]
    if kind == "quote" and document.get("valid_until"):
        meta.append(("Geldig tot", fmt_date(document["valid_until"])))
    if credits:
        meta.append(("Credit op", f"factuur {credits} van {fmt_date(document.get('credits_issue_date'))}"))
    if kind == "invoice" and document.get("due_date") and not credits:
        meta.append(("Vervaldatum", fmt_date(document["due_date"])))
    if job.get("reference"):
        meta.append(("Opdracht", job["reference"]))
    if job.get("property_name"):
        meta.append(("Perceel", job["property_name"]))
    if customer and customer.get("vat_number"):
        meta.append(("Btw-nummer klant", customer["vat_number"]))
    meta_table = Table(
        [[_p(k, "cell_head"), _p(v or "", "cell")] for k, v in meta],
        colWidths=[40 * mm, 130 * mm],
        hAlign="LEFT",
    )
    meta_table.setStyle(
        TableStyle(
            [
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 1),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
            ]
        )
    )
    story += [meta_table, Spacer(1, 8 * mm)]

    rows = [[_p(h, "cell_head") for h in ("Omschrijving", "Aantal", "Prijs", "Btw", "Bedrag")]]
    for line in lines:
        unit = UNIT_LABELS_NL[line.unit]
        quantity = line.priced_quantity()
        if line.unit == LineUnit.AREA:
            quantity = quantity.quantize(Decimal("0.01"))
        rows.append(
            [
                _p(line.description, "cell"),
                _p(f"{_quantity(quantity)} {unit}", "cell"),
                _p(f"{euro(line.unit_price_cents)} / {unit}", "cell"),
                _p(f"{_quantity(line.vat_rate)}%", "cell"),
                _p(euro(factor * line.total_cents()), "cell"),
            ]
        )
    table = Table(rows, colWidths=[70 * mm, 28 * mm, 32 * mm, 14 * mm, 26 * mm], hAlign="LEFT", repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), PANEL),
                ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
            ]
        )
    )
    story += [table, Spacer(1, 4 * mm)]

    sums = [("Subtotaal", euro(factor * result.subtotal_cents))]
    for rate, amounts in result.vat_by_rate.items():
        sums.append(
            (
                f"Btw {rate.replace('.', ',')}% over {euro(factor * amounts['base_cents'])}",
                euro(factor * amounts["vat_cents"]),
            )
        )
    sums.append(("Totaal", euro(factor * result.total_cents)))
    sums_table = Table(
        [[_p(k, "cell"), _p(v, "cell")] for k, v in sums], colWidths=[60 * mm, 30 * mm], hAlign="RIGHT"
    )
    sums_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("LINEABOVE", (0, -1), (-1, -1), 0.8, INK),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
            ]
        )
    )
    story += [sums_table, Spacer(1, 8 * mm)]

    if credits:
        story.append(_p(f"Deze creditfactuur corrigeert factuur {credits}."))
    elif kind == "invoice":
        due = fmt_date(document.get("due_date")) or "de vervaldatum"
        iban = sender.get("iban") or "het rekeningnummer van de uitvoerder"
        story.append(
            _p(
                f"Graag {euro(result.total_cents)} voor {due} overmaken op {iban} "
                f"t.n.v. {sender.get('name')}, onder vermelding van {document['number']}."
            )
        )
    if kind == "quote" and document.get("terms"):
        story += [Spacer(1, 3 * mm), _p("Voorwaarden", "cell_head"), _p(document["terms"])]
    if document.get("notes"):
        story += [Spacer(1, 3 * mm), _p(document["notes"])]

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=18 * mm,
        bottomMargin=20 * mm,
        title=f"{title} {document['number']}",
        author=sender.get("name") or "",
        invariant=1,
    )

    def footer(canvas, _doc) -> None:
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(20 * mm, 12 * mm, f"{sender.get('name')}  ·  {title.lower()} {document['number']}")

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
