"""Hybrid retrieval over the knowledge base: pgvector cosine (HNSW) + PostgreSQL full-text,
fused with Reciprocal Rank Fusion, then gated by a minimum cosine similarity so weak matches are
never presented as evidence.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.services.embeddings import embed_query
from app.utils.logger import get_logger

logger = get_logger("retrieval")

_RRF_K = 60
_MAX_CHUNKS_PER_SOURCE = 2


@dataclass
class RetrievedChunk:
    chunk_id: int
    source_id: int
    heading: str | None
    content: str
    title: str
    source_name: str
    url: str | None
    similarity: float
    keyword_rank: int | None
    vector_rank: int | None
    fused: float


@dataclass
class RetrievalResult:
    query: str
    chunks: list[RetrievedChunk] = field(default_factory=list)
    best_similarity: float = 0.0
    candidates: int = 0
    elapsed_ms: int = 0

    @property
    def has_evidence(self) -> bool:
        return bool(self.chunks)

    def log_summary(self) -> dict:
        return {
            "query_chars": len(self.query),
            "best_similarity": round(self.best_similarity, 3),
            "chunks": [{"id": c.chunk_id, "sim": round(c.similarity, 3)} for c in self.chunks],
            "elapsed_ms": self.elapsed_ms,
        }


_VECTOR_SQL = text(
    """
    SELECT id, 1 - (embedding <=> CAST(:q AS vector)) AS sim
    FROM document_chunks
    ORDER BY embedding <=> CAST(:q AS vector)
    LIMIT :n
    """
)

# OR-combine query terms (plainto_tsquery ANDs them, which rarely matches natural-language questions).
_KEYWORD_SQL = text(
    """
    WITH q AS (
      SELECT NULLIF(replace(plainto_tsquery('english', :t)::text, '&', '|'), '') AS qs
    )
    SELECT c.id, ts_rank_cd(c.tsv, to_tsquery('english', q.qs)) AS rank
    FROM document_chunks c, q
    WHERE q.qs IS NOT NULL AND c.tsv @@ to_tsquery('english', q.qs)
    ORDER BY rank DESC
    LIMIT :n
    """
)

_DETAIL_SQL = text(
    """
    SELECT c.id, c.source_id, c.heading, c.content, s.title, s.source_name, s.url,
           1 - (c.embedding <=> CAST(:q AS vector)) AS sim
    FROM document_chunks c JOIN document_sources s ON s.id = c.source_id
    WHERE c.id = ANY(:ids)
    """
)


def _vec_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"


def retrieve(db: Session, query: str, top_k: int | None = None, min_similarity: float | None = None) -> RetrievalResult:
    t0 = time.monotonic()
    k = top_k or settings.RAG_TOP_K
    gate = settings.RAG_MIN_SIMILARITY if min_similarity is None else min_similarity
    n = settings.RAG_CANDIDATES
    result = RetrievalResult(query=query)

    qvec = _vec_literal(embed_query(query))
    vector_hits = db.execute(_VECTOR_SQL, {"q": qvec, "n": n}).all()
    keyword_hits = db.execute(_KEYWORD_SQL, {"t": query[:500], "n": n}).all()

    vrank = {row.id: i + 1 for i, row in enumerate(vector_hits)}
    krank = {row.id: i + 1 for i, row in enumerate(keyword_hits)}
    ids = list(vrank.keys() | krank.keys())
    result.candidates = len(ids)
    if not ids:
        result.elapsed_ms = int((time.monotonic() - t0) * 1000)
        return result

    details = {row.id: row for row in db.execute(_DETAIL_SQL, {"q": qvec, "ids": ids}).all()}
    fused: list[RetrievedChunk] = []
    for cid in ids:
        row = details.get(cid)
        if row is None:
            continue
        score = (1 / (_RRF_K + vrank[cid]) if cid in vrank else 0) + (1 / (_RRF_K + krank[cid]) if cid in krank else 0)
        fused.append(
            RetrievedChunk(
                chunk_id=cid,
                source_id=row.source_id,
                heading=row.heading,
                content=row.content,
                title=row.title,
                source_name=row.source_name,
                url=row.url,
                similarity=float(row.sim),
                keyword_rank=krank.get(cid),
                vector_rank=vrank.get(cid),
                fused=score,
            )
        )
    fused.sort(key=lambda c: c.fused, reverse=True)
    result.best_similarity = max((c.similarity for c in fused), default=0.0)

    per_source: dict[int, int] = {}
    for c in fused:
        strong_keyword = c.keyword_rank is not None and c.keyword_rank <= 3 and c.similarity >= gate - 0.05
        if c.similarity < gate and not strong_keyword:
            continue
        if per_source.get(c.source_id, 0) >= _MAX_CHUNKS_PER_SOURCE:
            continue
        per_source[c.source_id] = per_source.get(c.source_id, 0) + 1
        result.chunks.append(c)
        if len(result.chunks) >= k:
            break

    result.elapsed_ms = int((time.monotonic() - t0) * 1000)
    logger.info("retrieval_done", **result.log_summary(), candidates=result.candidates)
    return result
