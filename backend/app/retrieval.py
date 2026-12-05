"""Hybrid retrieval (Phase 2): vector cosine + SQLite FTS5 full-text +
TF-IDF cosine, fused with reciprocal-rank fusion (RRF, k=60).

Never dumps whole documents into model context — only the top-k chunks
are returned, each with its source document, per-signal scores and the
fused score. Graph expansion (neighbours of entities found in the
retrieved chunks) is available via ``search_with_graph``.
"""
import re
import sqlite3

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy.orm import Session

from app import embeddings
from app.config import settings
from app.models import Chunk, Document

RRF_K = 60


def _fts_search(db: Session, tenant_id: str, query: str, limit: int) -> dict[str, float]:
    """FTS5 MATCH search; returns {chunk_id: rank-based score}."""
    if not settings.DATABASE_URL.startswith("sqlite"):
        return {}
    terms = [re.sub(r'["\']', "", t) for t in query.split() if t.strip()]
    if not terms:
        return {}
    match_q = " OR ".join(f'"{t}"' for t in terms[:10])
    conn = db.connection().connection  # sqlite3 connection
    cur = conn.execute(
        "SELECT chunk_id, rank FROM chunk_fts WHERE chunk_fts MATCH ? "
        "AND chunk_id IN (SELECT id FROM chunks WHERE tenant_id = ?) "
        "ORDER BY rank LIMIT ?",
        (match_q, tenant_id, limit * 3),
    )
    out = {}
    rows = cur.fetchall()
    if not rows:
        return out
    negs = [-r for _, r in rows]
    lo, hi = min(negs), max(negs)
    for chunk_id, rank in rows:
        neg = -rank
        out[chunk_id] = 1.0 if hi == lo else (neg - lo) / (hi - lo)
    return out


def _rrf(ranked_lists: list[list[str]]) -> dict[str, float]:
    """Reciprocal-rank fusion over ordered chunk-id lists."""
    fused: dict[str, float] = {}
    for lst in ranked_lists:
        for rank, cid in enumerate(lst):
            fused[cid] = fused.get(cid, 0.0) + 1.0 / (RRF_K + rank + 1)
    return fused


def search(db: Session, tenant_id: str, query: str, top_k: int = 5) -> list[dict]:
    # Phase 3: soft-deleted documents are excluded from retrieval.
    deleted_ids = {d.id for d in db.query(Document).filter(
        Document.tenant_id == tenant_id, Document.status == "deleted").all()}
    chunks = [
        c for c in (
            db.query(Chunk)
            .filter(Chunk.tenant_id == tenant_id)
            .order_by(Chunk.document_id, Chunk.chunk_index)
            .all())
        if c.document_id not in deleted_ids
    ]
    if not chunks:
        return []
    fts_scores = _fts_search(db, tenant_id, query, top_k)
    vec_scores = embeddings.vector_search(db, tenant_id, query, top_k=max(top_k * 2, 10))
    texts = [c.text for c in chunks]
    try:
        vec = TfidfVectorizer(stop_words="english", max_features=5000)
        mat = vec.fit_transform(texts + [query])
        sims = cosine_similarity(mat[-1], mat[:-1])[0]
    except ValueError:  # empty vocabulary (e.g. stop-words only)
        sims = [0.0] * len(chunks)
    tfidf_scores = {c.id: float(sims[i]) for i, c in enumerate(chunks) if sims[i] > 0}

    ranked = [
        [cid for cid, _ in sorted(vec_scores.items(), key=lambda kv: -kv[1])],
        [cid for cid, _ in sorted(fts_scores.items(), key=lambda kv: -kv[1])],
        [cid for cid, _ in sorted(tfidf_scores.items(), key=lambda kv: -kv[1])],
    ]
    fused = _rrf(ranked)
    # Normalise the fused score so the match % shown in the UI agrees with
    # the ranking. Raw RRF tops out at ~0.049 (a chunk ranked #1 in all
    # three lists scores 3 * 1/61), which the UI showed as "Match 5%" for
    # the best passage while a hard-coded 0.95 profile chunk showed 95%.
    # A chunk ranked first in every non-empty list now scores 1.0 (100%);
    # every other chunk is measured against that same ceiling, so the
    # order of the scores always matches the order of the results.
    non_empty = [lst for lst in ranked if lst]
    max_possible = sum(1.0 / (RRF_K + 1) for _ in non_empty) or 1.0
    doc_names = {}
    for c in chunks:
        if c.document_id not in doc_names:
            d = db.query(Document).filter(Document.id == c.document_id).first()
            doc_names[c.document_id] = d.filename if d else "unknown"
    by_id = {c.id: c for c in chunks}
    scored = []
    for cid, rrf in fused.items():
        c = by_id[cid]
        scored.append({
            "chunk_id": c.id,
            "document_id": c.document_id,
            "document_name": doc_names[c.document_id],
            "text": c.text,
            "score": round(rrf / max_possible, 4),
            "vector": round(vec_scores.get(cid, 0.0), 4),
            "tfidf": round(tfidf_scores.get(cid, 0.0), 4),
            "fts": round(fts_scores.get(cid, 0.0), 4),
            "graph_expanded": False,
        })
    scored.sort(key=lambda r: r["score"], reverse=True)
    return scored[:top_k]


def search_with_graph(db: Session, tenant_id: str, query: str,
                      top_k: int = 5) -> list[dict]:
    """Retrieval + knowledge-graph expansion: chunks about entities that
    neighbour the entities in the retrieved chunks are appended (marked
    ``graph_expanded=True``) so the answer can cite graph context."""
    base = search(db, tenant_id, query, top_k=top_k)
    if not base:
        return base
    from app import memory as mem

    extra = mem.graph_expansion_chunks(db, tenant_id, base, limit=2)
    seen = {r["chunk_id"] for r in base}
    for r in extra:
        if r["chunk_id"] not in seen:
            base.append(r)
    return base
