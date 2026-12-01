# 0015: What needs attention

## Context

The operator opens the platform to see what to do. Until now the open points
of a job were only visible on that job's page (ADR 0011), the validity of
permits and insurance only under Settings (ADR 0012), and overdue invoices
nowhere.

## Decision

`GET /attention` computes, at request time, in the organization's time zone:

- organization authorizations, registrations, certificates and insurance
  (current versions) that have expired or expire within 30 days;
- issued, unpaid, non-credit invoices past their due date, with days overdue;
- per open job, the number of open completion points and their labels.

The Jobs page shows a "Needs attention" list for the first two, each linking
to where it is dealt with, and the number of open points next to each open
job (the labels as a tooltip). Nothing is shown when nothing needs attention.

Completion is evaluated per job, so the cost grows with the number of open
jobs; at most 100 are evaluated and the response says how many were not.
Caching or storing the result is for when that limit is reached.

An Application record with missing Annex fields is now an open completion
point naming the fields (docs/BACKLOG.md).

## Not done here

- Notifications (e-mail, push) for the same signals.
- Quotes without an answer after some time; reports not delivered after the
  2023/564 period.
