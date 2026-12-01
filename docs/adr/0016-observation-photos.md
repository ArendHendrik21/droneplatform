# 0016: Observation photos

## Context

docs/BACKLOG.md "Observation photos": attach images to an observation, with
storage, size limits, and the photo's EXIF location as a check against the
picked spot. A photo of what the operator saw is often the most convincing
part of a finding, for the operator and for the customer.

## Decision

- `observation_photos` (alembic 0022): one row per photo, the file stored
  unchanged with SHA-256, size, sniffed type, original name, pixel size,
  uploader and time (SECURITY.md §13). No DELETE; a photo is withdrawn with
  a reason, once (trigger). Only the caption and the withdrawal columns can
  be updated.
- JPEG, PNG and WebP up to 20 MB and 60 megapixels; the type and size are
  decided by decoding the header with Pillow, never by the name.
- From the photo's own EXIF data: the time it was taken (DateTimeOriginal,
  stored without a zone because EXIF has none) and the GPS position. When
  present, the distance to the observation's spot is stored and shown;
  above 100 m it is shown as a warning. The spot is never moved to the
  photo's position: the operator's picked spot is the record.
- A photo can be added to any observation at any time; each one records who
  added it and when, and the audit log records the checksum.
- Downloads are checked against the stored checksum and proxied through the
  frontend, like documents (ADR 0012).
- On the job page each observation shows its photos with time and distance;
  on a phone the file picker offers the camera.

## In the customer report

Snapshot schema 3 lists, per signed observation, its current (not withdrawn)
photos: id, SHA-256, caption, EXIF time as written in the photo (no zone, not
converted) and distance to the recorded spot. A photo withdrawn later stays in
a report already made; a new version leaves it out.

The worker loads each original from storage and checks it against the
checksum in the snapshot before it goes into the PDF. A photo that is missing
or does not match is not left out silently: the PDF names it as not available,
with the start of its checksum. In the PDF the photo is turned upright from
its EXIF orientation and scaled down to at most 1600 px as JPEG; the original
stays unchanged in storage. The report page in the app shows how many photos
each observation has in the PDF.

## Not done here

- Thumbnails; the browser scales the original.
- Removing EXIF location before sharing outside the organization.
