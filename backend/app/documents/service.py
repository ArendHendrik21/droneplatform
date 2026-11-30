"""Upload rules for documents (SECURITY.md §8, §13)."""

import hashlib
import re

MAX_DOCUMENT_BYTES = 25 * 1024 * 1024

# Extension -> (mime type, accepted leading bytes). The content is sniffed;
# the extension or the browser's claimed type alone is not trusted.
_PDF = (b"%PDF-",)
_ZIP = (b"PK\x03\x04",)
ALLOWED: dict[str, tuple[str, tuple[bytes, ...]]] = {
    ".pdf": ("application/pdf", _PDF),
    ".png": ("image/png", (b"\x89PNG\r\n\x1a\n",)),
    ".jpg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".jpeg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", _ZIP),
    ".xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", _ZIP),
}


class DocumentUploadError(ValueError):
    pass


def safe_filename(filename: str) -> str:
    name = filename.replace("\\", "/").rsplit("/", 1)[-1].strip() or "document"
    name = re.sub(r"[^\w.\- ()]+", "_", name)
    return name[:200]


def validate(*, filename: str, content: bytes) -> str:
    """The mime type to store, or DocumentUploadError."""
    if not content:
        raise DocumentUploadError("The file is empty")
    if len(content) > MAX_DOCUMENT_BYTES:
        raise DocumentUploadError("The file is larger than 25 MB")
    lowered = filename.lower()
    extension = next((ext for ext in ALLOWED if lowered.endswith(ext)), None)
    if extension is None:
        raise DocumentUploadError("Upload a PDF, image (PNG, JPG), Word or Excel file")
    mime_type, magic = ALLOWED[extension]
    if not any(content.startswith(prefix) for prefix in magic):
        raise DocumentUploadError("The file content does not match its type")
    return mime_type


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()
