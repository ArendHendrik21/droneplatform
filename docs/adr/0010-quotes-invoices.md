# 0010: Quotes, invoices and the quoted / executed / invoiced comparison

## Context

PROJECT_SPEC.md §8 (quote), §17 (invoice) and §18 (job completion): the job
holds the quote, the flights and the invoice, and shows quoted, executed and
invoiced area side by side, flagging differences. That comparison is the
core value of keeping all three in one dossier: it is where disputes
between contractor and grower start. A job without a quote must be an
explicit, recorded choice (§8, §23). Whether invoicing should follow the
quoted or the flown area is not validated (spec, "Not validated").

## Decision

### 1. Documents

`quotes` and `invoices` (alembic 0017), one row per document: status,
number, issue date, lines (validated JSON), frozen parties (sender,
addressee, job), totals in euro cents, notes, PDF reference. Quote: valid
until, terms, decided at. Invoice: due date, source quote, area basis, paid
at.

- A draft is edited freely. Sending a quote or issuing an invoice gives it a
  number, the issue date (organization's time zone), and freezes parties,
  lines and totals. A database trigger refuses any later change to those
  columns; only the status (accepted/declined/paid/cancelled) and the PDF
  reference can still change. There is no DELETE grant.
- Correcting an issued invoice is a new invoice (credit notes are not built
  yet); a draft can be discarded (cancelled, never numbered).
- Sending is the operator's own step (e-mail, WhatsApp, print): the platform
  records "sent" and renders the PDF in the worker (ARCHITECTURE.md §17).

### 2. Numbers

`O-YYYY-NNNN` for quotes and `F-YYYY-NNNN` for invoices, per organization
and calendar year, from `document_counters` with an upsert that locks the
row in the issuing transaction. A rolled-back issue rolls back the number,
so issued invoice numbers are consecutive without gaps (a Dutch invoicing
requirement).

### 3. Lines and money

A line has a description, a unit (area, volume, mass, hour, piece, km), a
quantity, a unit price in cents and a VAT rate. Area quantities are stored
in m2 like every area in the platform (ARCHITECTURE.md §14) and priced per
hectare; the editor shows hectares. Each line is rounded to the cent (half
up), VAT is calculated per rate over the rounded line totals. The VAT rate
is chosen per line (21, 9 or 0 in the editor); the platform does not decide
which rate applies to a service.

### 4. Billing details

The organization gets legal name, address, KvK and VAT number, IBAN and a
payment term (Settings); the customer gets a billing address and VAT
number. Sending refuses while the sender's details are incomplete (an
invoice also needs the IBAN and a customer). The details are copied into
the document when it is sent, so later changes never alter it.

### 5. The comparison

`GET /jobs/{id}/commercial` returns the three legs:

- quoted: the area lines of the accepted quote, else the latest sent one;
- executed: the parcel coverage of the job's application flights (area
  covered inside the parcel, ADR 0006);
- invoiced: the area lines of issued and paid invoices.

A difference above 2% between any two is a warning, as are executed work
without an issued invoice and a job with neither a quote nor a recorded
choice to skip it. Warnings never block anything (§18).

A new invoice starts from the quote, from the quote with the executed area,
or empty; the choice is stored as `area_basis`, and becomes `manual` when
the operator types a different area. That keeps the open question in §17
answerable from data later.

## Not done here

- Credit invoices, payment reminders, sending by e-mail from the platform.
- Volume comparison (intended versus applied product); only area for now.
- Job completion state (§18); the comparison is its main input.
- Export to accounting packages.

## Consequences

- The job page shows, for the first time, what was agreed, done and billed.
- An issued invoice is as fixed as a delivered report.

## Addendum (alembic 0019): credit invoices

An issued invoice is corrected by a credit invoice, not by changing or
cancelling it.

- `POST /invoices/{id}/credit` makes a draft credit invoice with the lines of
  the original (a full credit). The operator removes or lowers lines for a
  partial credit. One draft credit per invoice at a time.
- A credit invoice is a row in `invoices` with `credits_invoice_id` set. Its
  lines are written as on the original; its totals are stored negative, and
  its area counts negative in the comparison, so sums over a job's issued
  invoices are the net amount and area. A check constraint keeps the sign
  right; the reference is frozen with the rest once issued.
- It takes the next number in the same F- series. Issuing refuses a credit
  larger than what is left to credit on the original.
- The PDF is titled "Creditfactuur", names the invoice it corrects and shows
  negative amounts, without a payment instruction.
- A job whose invoices are fully credited shows "Fully credited, no invoice
  remains" as an open point at completion (ADR 0011).
