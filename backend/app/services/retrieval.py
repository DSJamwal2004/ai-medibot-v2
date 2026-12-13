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
# A term found in at most this many chunks is "rare": in practice a condition's name (parsonage: 7,
# tourette: 22, marfan: 54) rather than an everyday word (stomach: 567, syndrome: 7,267).
_RARE_TERM_MAX_CHUNKS = 60
# When the question names one document's topic, that document may supply more of the evidence.
_MAX_CHUNKS_PER_FOCUS_SOURCE = 4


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

# OR-combine query terms (plainto_tsquery ANDs them, which rarely matches natural-language questions),
# then rank by how much of the question a chunk covers, each term weighted by its rarity (IDF), before
# ts_rank_cd. Ranking by ts_rank_cd alone let chunks that repeat common terms win: for "What is
# Parsonage-Turner syndrome?" every "Turner syndrome" chunk outranked the ones that contain "parsonage".
# Term weights are looked up first, in their own small query, so the counts run once per term
# rather than once per matching chunk.
_TERM_WEIGHT_SQL = text(
    """
    SELECT lex, uses, df, ln(total::float / greatest(1, df)) AS idf
    FROM (
      SELECT v.lexeme AS lex, coalesce(array_length(v.positions, 1), 1) AS uses,
             greatest(1, (SELECT count(*) FROM document_chunks)) AS total,
             (SELECT count(*) FROM document_chunks WHERE tsv @@ quote_literal(v.lexeme)::tsquery) AS df
      FROM unnest(to_tsvector('english', :t)) AS v
    ) t
    """
)

_KEYWORD_SQL = text(
    """
    WITH q AS (
      SELECT NULLIF(replace(plainto_tsquery('english', :t)::text, '&', '|'), '') AS qs
    )
    SELECT c.id,
           ts_rank_cd(c.tsv, to_tsquery('english', q.qs)) AS rank,
           (SELECT coalesce(sum(w.idf), 0)
              FROM unnest(CAST(:lexes AS text[]), CAST(:idfs AS float8[])) AS w(lex, idf)
             WHERE c.tsv @@ quote_literal(w.lex)::tsquery) AS coverage
    FROM document_chunks c, q
    WHERE q.qs IS NOT NULL AND c.tsv @@ to_tsquery('english', q.qs)
    ORDER BY coverage DESC, rank DESC
    LIMIT :n
    """
)

_DETAIL_SQL = text(
    """
    SELECT c.id, c.source_id, c.heading, c.content, s.title, s.source_name, s.url,
           1 - (c.embedding <=> CAST(:q AS vector)) AS sim,
           ARRAY(SELECT l FROM unnest(CAST(:rare AS text[])) AS l
                 WHERE c.tsv @@ quote_literal(l)::tsquery) AS rare_in_text,
           ARRAY(SELECT l FROM unnest(CAST(:rare AS text[])) AS l
                 WHERE to_tsvector('english', s.title) @@ quote_literal(l)::tsquery) AS rare_in_title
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
    weights = db.execute(_TERM_WEIGHT_SQL, {"t": query[:500]}).all()
    keyword_hits = db.execute(_KEYWORD_SQL, {"t": query[:500], "n": n, "lexes": [w.lex for w in weights],
                                             "idfs": [float(w.idf) for w in weights]}).all()

    vrank = {row.id: i + 1 for i, row in enumerate(vector_hits)}
    krank = {row.id: i + 1 for i, row in enumerate(keyword_hits)}
    ids = list(vrank.keys() | krank.keys())
    result.candidates = len(ids)
    if not ids:
        result.elapsed_ms = int((time.monotonic() - t0) * 1000)
        return result

    # Hyphenated words are indexed both whole and as their parts; only the parts are needed here, and
    # a title written without the hyphen ("Parsonage Turner syndrome") lacks the whole form.
    rare = {w.lex for w in weights if 0 < w.df <= _RARE_TERM_MAX_CHUNKS and "-" not in w.lex}
    details = {row.id: row for row in db.execute(_DETAIL_SQL, {"q": qvec, "ids": ids, "rare": sorted(rare)}).all()}
    # Topic focus: when a candidate document's title contains every rare term of the question, the
    # question names that topic ("What is Parsonage-Turner syndrome?"), so evidence lacking any of those
    # terms is about something else ("Turner syndrome") and is dropped.
    # A rare word used twice ("Is Parsonage-Turner syndrome related to Turner syndrome?") means the question
    # names more than one topic, so nothing is dropped.
    single_topic = all(w.uses == 1 for w in weights if w.lex in rare)
    focus = bool(rare) and single_topic and any(
        rare <= set(row.rare_in_title) and row.sim >= gate - 0.05 for row in details.values())
    fused: list[RetrievedChunk] = []
    for cid in ids:
        row = details.get(cid)
        if row is None:
            continue
        if focus and not rare <= set(row.rare_in_text) | set(row.rare_in_title):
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
        if per_source.get(c.source_id, 0) >= (_MAX_CHUNKS_PER_FOCUS_SOURCE if focus else _MAX_CHUNKS_PER_SOURCE):
            continue
        per_source[c.source_id] = per_source.get(c.source_id, 0) + 1
        result.chunks.append(c)
        if len(result.chunks) >= k:
            break

    result.elapsed_ms = int((time.monotonic() - t0) * 1000)
    logger.info("retrieval_done", **result.log_summary(), candidates=result.candidates)
    return result
