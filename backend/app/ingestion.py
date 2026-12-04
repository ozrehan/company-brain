"""Document ingestion: validation, magic-byte check, extraction, chunking,
PII flagging, SHA-256 dedup, lineage. No file is trusted by extension alone.
"""
import hashlib
import io
import re
from dataclasses import dataclass

ALLOWED_EXT = {".txt", ".md", ".csv", ".pdf", ".docx", ".xlsx"}
MAX_BYTES = 25 * 1024 * 1024

MAGIC = {
    b"%PDF": ".pdf",
    b"PK\x03\x04": ".zip",  # docx/xlsx are zip containers
}

PII_PATTERNS = {
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "phone_in": re.compile(r"(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}"),
    "aadhaar": re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b"),
}


@dataclass
class ExtractedDoc:
    text: str
    pii_types: list[str]


def detect_ext(filename: str, data: bytes) -> str:
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXT:
        raise ValueError(f"Unsupported file type: {ext or '(none)'}")
    # Magic-byte check for the binary formats.
    if ext == ".pdf" and not data.startswith(b"%PDF"):
        raise ValueError("File content does not match .pdf (magic bytes)")
    if ext in {".docx", ".xlsx"} and not data.startswith(b"PK\x03\x04"):
        raise ValueError(f"File content does not match {ext} (not a zip container)")
    return ext


def extract_text(filename: str, data: bytes) -> ExtractedDoc:
    ext = detect_ext(filename, data)
    if ext in {".txt", ".md", ".csv"}:
        text = data.decode("utf-8", errors="replace")
    elif ext == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        text = "\n".join((p.extract_text() or "") for p in reader.pages)
    elif ext == ".docx":
        from docx import Document as DocxDocument

        doc = DocxDocument(io.BytesIO(data))
        text = "\n".join(p.text for p in doc.paragraphs)
        for table in doc.tables:
            for row in table.rows:
                text += "\n" + " | ".join(c.text for c in row.cells)
    elif ext == ".xlsx":
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
        parts = []
        for ws in wb.worksheets:
            parts.append(f"Sheet: {ws.title}")
            for row in ws.iter_rows(values_only=True):
                parts.append(" | ".join("" if v is None else str(v) for v in row))
        text = "\n".join(parts)
    else:  # pragma: no cover - guarded by detect_ext
        raise ValueError(f"Unsupported file type: {ext}")
    if not text.strip():
        raise ValueError("No extractable text found in document")
    pii = sorted({name for name, pat in PII_PATTERNS.items() if pat.search(text)})
    return ExtractedDoc(text=text, pii_types=pii)


def chunk_text(text: str, size: int = 800, overlap: int = 100) -> list[str]:
    """Character-window chunking with overlap; never returns empty chunks."""
    chunks, start = [], 0
    text = text.strip()
    while start < len(text):
        end = min(start + size, len(text))
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(text):
            break
        start = end - overlap
    return chunks


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
