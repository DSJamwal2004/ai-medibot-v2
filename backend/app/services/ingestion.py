"""Knowledge-base ingestion: text extraction (PDF/TXT/MD), chunking, embedding, storage."""
from __future__ import annotations

import io
import re
from dataclasses import dataclass
from typing import Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import DocumentChunk, DocumentSource
from app.services.embeddings import embed_passages

CHUNK_CHARS = 1100
CHUNK_OVERLAP = 150
ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md"}


class IngestionError(Exception):
    pass


@dataclass
class ChunkInput:
    content: str
    heading: Optional[str] = None
    meta: Optional[dict] = None


def clean_text(text: str) -> str:
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_text(text: str, size: int = CHUNK_CHARS, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Paragraph-aware splitting; long paragraphs are split on sentence boundaries."""
    text = clean_text(text)
    if len(text) <= size:
        return [text] if text else []
    pieces: list[str] = []
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        if len(para) <= size:
            pieces.append(para)
            continue
        sentences = re.split(r"(?<=[.!?])\s+", para)
        buf = ""
        for s in sentences:
            while len(s) > size:  # pathological sentence with no punctuation
                pieces.append(s[:size])
                s = s[size - overlap:]
            if len(buf) + len(s) + 1 > size and buf:
                pieces.append(buf)
                buf = buf[-overlap:].split(" ", 1)[-1] + " " + s if overlap else s
            else:
                buf = f"{buf} {s}".strip()
        if buf:
            pieces.append(buf)
    # merge small neighbours
    chunks: list[str] = []
    for p in pieces:
        if chunks and len(chunks[-1]) + len(p) + 2 <= size:
            chunks[-1] = f"{chunks[-1]}\n\n{p}"
        else:
            chunks.append(p)
    return chunks


def extract_text(filename: str, data: bytes) -> str:
    name = filename.lower()
    ext = name[name.rfind("."):] if "." in name else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise IngestionError("Only PDF, TXT and MD files are accepted.")
    if len(data) > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise IngestionError(f"File is larger than {settings.MAX_UPLOAD_MB} MB.")
    if ext == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise IngestionError("File is not a valid PDF.")
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError

        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise IngestionError("Encrypted PDFs are not supported.")
            if len(reader.pages) > 500:
                raise IngestionError("PDF has too many pages (max 500).")
            text = "\n\n".join((page.extract_text() or "") for page in reader.pages)
        except PdfReadError as e:
            raise IngestionError("Could not read the PDF.") from e
    else:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            raise IngestionError("Text files must be UTF-8 encoded.")
    text = clean_text(text)
    if len(text) < 50:
        raise IngestionError("No extractable text found (scanned PDFs need OCR first).")
    return text


def store_source(
    db: Session,
    *,
    title: str,
    source_name: str,
    kind: str,
    chunks: list[ChunkInput],
    url: Optional[str] = None,
    license: Optional[str] = None,
    external_id: Optional[str] = None,
    uploaded_by: Optional[int] = None,
    embeddings: Optional[list[list[float]]] = None,
) -> DocumentSource:
    if not chunks:
        raise IngestionError("Nothing to index.")
    vectors = embeddings or embed_passages([f"{c.heading}\n{c.content}" if c.heading else c.content for c in chunks])
    src = DocumentSource(
        title=title[:500], source_name=source_name[:200], kind=kind, url=url, license=license,
        external_id=external_id, uploaded_by=uploaded_by, chunk_count=len(chunks),
    )
    db.add(src)
    db.flush()
    db.add_all(
        DocumentChunk(source_id=src.id, chunk_index=i, heading=(c.heading or None) and c.heading[:500],
                      content=c.content, embedding=v, meta=c.meta)
        for i, (c, v) in enumerate(zip(chunks, vectors))
    )
    return src
