"""Share-link tokens and link status for report deliveries
(docs/adr/0008-report-delivery.md)."""

import hashlib
import secrets
from datetime import datetime

from app.reports.models import ReportDelivery, ReportDeliveryChannel

TOKEN_BYTES = 32  # 256 bits: not guessable (SECURITY.md §12)


def new_link_token() -> tuple[str, str]:
    """A fresh URL-safe token and its SHA-256. Only the hash is stored."""
    token = secrets.token_urlsafe(TOKEN_BYTES)
    return token, token_sha256(token)


def token_sha256(token: str) -> str:
    return hashlib.sha256(token.encode("ascii", errors="ignore")).hexdigest()


def looks_like_token(token: str) -> bool:
    return 40 <= len(token) <= 64 and all(c.isalnum() or c in "-_" for c in token)


def link_status(delivery: ReportDelivery, now: datetime) -> str | None:
    if delivery.channel != ReportDeliveryChannel.SHARE_LINK:
        return None
    if delivery.revoked_at is not None:
        return "revoked"
    if delivery.link_expires_at is not None and delivery.link_expires_at <= now:
        return "expired"
    return "active"
