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

## Not done here

- Photos in the customer report (snapshot and PDF): the report freezes what
  it contains, so this needs the report snapshot to reference photo
  checksums (ADR 0007). Next step.
- Thumbnails; the browser scales the original.
- Removing EXIF location before sharing outside the organization.
