# 0020: Customer report in the grower's language

## Context

ADR 0007 made the customer report Dutch: the first market was the
Netherlands and Flanders. The first operator works in Tuscany, with a
partner in South Tyrol, and the platform is meant to work EU-wide. A report
the grower cannot read does not do its job.

## Decision

- Languages: Dutch, English, Italian, German (`app/reports/i18n.py`). German
  covers South Tyrol and Austria; Italian the rest of Italy.
- `customer_reports.language` (alembic 0025): the language of one version,
  frozen with it by the existing trigger. `customers.report_language`: the
  language new reports for that customer start in; empty means Dutch. The
  operator can choose another language per version.
- Only fixed wording is translated. Names, descriptions, captions and the
  operator's note stay as the operator wrote them; the platform does not
  machine-translate the operator's words.
- The code keeps the Dutch text and wraps it in `T()`; the catalog maps each
  Dutch text to English, Italian and German. A text without a translation
  raises instead of falling back to Dutch, and a unit test checks every text
  in the report code against the catalog and that every translation keeps
  the same placeholders.
- Dates and numbers follow the language: 14-06-2026 / 14/06/2026 /
  14.06.2026; decimal comma except in English.
- Snapshot schema 4 carries `language`; labels and texts are written into
  the snapshot in that language, so a later change of a translation never
  changes an existing report (as ADR 0007). Older snapshots are Dutch.
- `GET /report-texts/{language}`: the catalog in one language, so the web
  preview shows the same words as the PDF without a second copy of the
  translations in the frontend.
- The application UI stays English.

## Not done here

- Review of the Italian and German wording by native speakers who know the
  trade. The translations are careful but not checked by a translator; terms
  such as the application record's field names should match what growers
  and inspectors use in each country.
- Quotes and invoices are still Dutch. In Italy, invoices between businesses
  go through the national e-invoicing system (SDI, FatturaPA XML); a PDF in
  Italian alone would not be enough there. That needs its own research
  before building.
- More languages (French, Spanish).
