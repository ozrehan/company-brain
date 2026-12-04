"""Embedding layer (Phase 2).

Backend selection (recorded honestly, never faked):
- ``sentence-transformers`` / ``all-MiniLM-L6-v2`` (384-d) when the library
  AND the model weights are loadable. The model is downloaded once from
  Hugging Face on first use; if that fails (no network / no disk / OOM)
  the backend reports itself unavailable.
- Fallback: a deterministic hashed TF-IDF embedding, 384-d, unit-normalised.
  Tokens are hashed (MD5) into 384 buckets with a +/- sign from the hash,
  weighted by 1 + log(tf). It is a real, reproducible vector representation
  (same text -> same vector, similar texts -> higher cosine), not a random
  vector and not a claim of semantic quality equal to MiniLM. It exists so
  retrieval, RRF fusion and incremental indexing work on any machine,
  including this 7.7 GB VM where torch + MiniLM cannot be loaded.

Which backend is active is exposed via ``embedding_info()`` and in
``GET /models/catalog`` (``embedding`` entry) and in IMPLEMENTATION_STATUS.md.
"""
import hashlib
import json
import math
import re

import numpy as np
from sqlalchemy.orm import Session

from app.models import Chunk, ChunkEmbedding

DIM = 384
HASHED_DIM = 1024  # hashed fallback uses a wider space: fewer bucket
# collisions than 384-d, so unrelated queries score near zero. MiniLM stays 384-d.
ST_MODEL = "all-MiniLM-L6-v2"
FALLBACK_MODEL = "hashed-tfidf-1024"

_TOKEN = re.compile(r"[a-z0-9]+")
_STOPWORDS = {"why", "did", "does", "do", "is", "the", "a", "an", "of", "to",
              "in", "for", "on", "and", "or", "our", "we", "it", "this", "that",
              "what", "how", "when", "where", "who", "with", "from", "by", "at",
              "are", "was", "were", "be", "been", "has", "have", "had", "as"}


def _stem(tok: str) -> str:
    """Light stemming so 'drop' matches 'dropped', 'rates' matches 'rate'."""
    if len(tok) > 5 and tok.endswith("ing"):
        tok = tok[:-3]
    elif len(tok) > 4 and tok.endswith("ed"):
        tok = tok[:-2]
    elif len(tok) > 4 and tok.endswith("es"):
        tok = tok[:-2]
    elif len(tok) > 3 and tok.endswith("s"):
        tok = tok[:-1]
    return tok


def _tokens(text: str) -> list[str]:
    return [_stem(t) for t in _TOKEN.findall(text.lower()) if t not in _STOPWORDS]
_st_model = None
_st_tried = False


def _try_load_st():
    """Try once to load MiniLM; cache the result (model or None)."""
    global _st_model, _st_tried
    if _st_tried:
        return _st_model
    _st_tried = True
    try:
        from sentence_transformers import SentenceTransformer

        _st_model = SentenceTransformer(ST_MODEL)
    except Exception:
        _st_model = None
    return _st_model


def embedding_info() -> dict:
    """Which embedding backend is actually active on this machine."""
    model = _try_load_st()
    if model is not None:
        return {"backend": "sentence-transformers", "model": ST_MODEL,
                "dim": DIM, "available": True,
                "note": "Real neural embeddings (all-MiniLM-L6-v2), CPU."}
    return {"backend": "hashed-tfidf", "model": FALLBACK_MODEL,
            "dim": HASHED_DIM, "available": True,
            "note": "Deterministic hashed TF-IDF embedding (1024-d, unit-normalised). "
                    "sentence-transformers / MiniLM not loadable on this machine; "
                    "semantic quality is below MiniLM. Set up MiniLM (or a hosted "
                    "embedding API) for production semantic search."}


def _idf_for_texts(texts: list[str]) -> dict[str, float]:
    """Corpus IDF: common words (e.g. 'customer' in every Acme doc) count
    for less than rare discriminative words (e.g. 'churn')."""
    import collections
    n = len(texts)
    df: collections.Counter = collections.Counter()
    for t in texts:
        for tok in set(_tokens(t)):
            df[tok] += 1
    return {tok: math.log((n + 1) / (c + 1)) + 1.0 for tok, c in df.items()}


def _hashed_embed_one(text: str, idf: dict[str, float] | None = None) -> list[float]:
    dim = HASHED_DIM
    vec = np.zeros(dim, dtype=np.float64)
    # Unigrams, TF-weighted and IDF-weighted when a corpus is available.
    tf: dict[str, int] = {}
    toks = _tokens(text)
    for tok in toks:
        tf[tok] = tf.get(tok, 0) + 1
    for tok, n in tf.items():
        h = hashlib.md5(tok.encode()).digest()
        bucket = int.from_bytes(h[:4], "little") % dim
        sign = 1.0 if h[4] % 2 == 0 else -1.0
        w = (1.0 + math.log(n)) * (idf.get(tok, 1.0) if idf else 1.0)
        vec[bucket] += sign * w
    # Bigrams capture phrases ("customer retention", "retention dropped")
    # that unigrams alone cannot distinguish.
    for a, b in zip(toks, toks[1:]):
        h = hashlib.md5(f"{a} {b}".encode()).digest()
        bucket = int.from_bytes(h[:4], "little") % dim
        sign = 1.0 if h[4] % 2 == 0 else -1.0
        w = 1.5 * (min(idf.get(a, 1.0), idf.get(b, 1.0)) if idf else 1.0)
        vec[bucket] += sign * w
    norm = float(np.linalg.norm(vec))
    if norm == 0:
        return [0.0] * dim
    return (vec / norm).tolist()


def embed_texts(texts: list[str], idf: dict[str, float] | None = None) -> tuple[list[list[float]], str]:
    """Return (vectors, model_name). Uses MiniLM when loadable, else hashed."""
    model = _try_load_st()
    if model is not None:
        arr = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        return [list(map(float, row)) for row in np.asarray(arr)], ST_MODEL
    return [_hashed_embed_one(t, idf) for t in texts], FALLBACK_MODEL


def _text_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def index_chunk(db: Session, tenant_id: str, chunk: Chunk) -> bool:
    """Embed one chunk if missing or stale. Returns True if (re)indexed."""
    digest = _text_hash(chunk.text)
    existing = db.query(ChunkEmbedding).filter(
        ChunkEmbedding.chunk_id == chunk.id).first()
    if existing and existing.text_hash == digest:
        return False
    vec, model_name = embed_texts([chunk.text])
    if existing:
        existing.vector_json = json.dumps(vec[0])
        existing.model_name = model_name
        existing.dim = len(vec[0])
        existing.text_hash = digest
    else:
        db.add(ChunkEmbedding(tenant_id=tenant_id, chunk_id=chunk.id,
                              model_name=model_name, dim=len(vec[0]),
                              vector_json=json.dumps(vec[0]), text_hash=digest))
    db.commit()
    return True


def index_missing_chunks(db: Session, tenant_id: str) -> int:
    """Incremental re-indexing: only chunks with no (or stale) embedding.

    Never re-processes the whole corpus: the text hash decides.
    Returns the number of chunks (re)indexed in this call.
    """
    chunks = db.query(Chunk).filter(Chunk.tenant_id == tenant_id).all()
    if not chunks:
        return 0
    # Batch the hash check in one query instead of one query per chunk.
    # A chunk is also re-indexed when the embedding backend changed
    # (e.g. hashed -> MiniLM, or a different dimension), so stored vectors
    # never silently mismatch the query vector's space.
    info = embedding_info()
    have = {e.chunk_id: (e.text_hash, e.model_name, e.dim) for e in
            db.query(ChunkEmbedding).filter(ChunkEmbedding.tenant_id == tenant_id).all()}
    todo = [c for c in chunks
            if have.get(c.id, (None, None, None)) !=
               (_text_hash(c.text), info["model"], info["dim"])]
    if not todo:
        return 0
    idf = _idf_for_texts([c.text for c in chunks])
    vecs, model_name = embed_texts([c.text for c in todo], idf=idf)
    for chunk, vec in zip(todo, vecs):
        digest = _text_hash(chunk.text)
        ex = db.query(ChunkEmbedding).filter(ChunkEmbedding.chunk_id == chunk.id).first()
        if ex:
            ex.vector_json = json.dumps(vec)
            ex.model_name = model_name
            ex.dim = len(vec)
            ex.text_hash = digest
        else:
            db.add(ChunkEmbedding(tenant_id=tenant_id, chunk_id=chunk.id,
                                  model_name=model_name, dim=len(vec),
                                  vector_json=json.dumps(vec), text_hash=digest))
    db.commit()
    return len(todo)


def vector_search(db: Session, tenant_id: str, query: str,
                  top_k: int = 10) -> dict[str, float]:
    """Cosine search over stored chunk embeddings. {chunk_id: score in [0,1]}.

    A relevance floor (0.05) drops chunks whose similarity is just hash
    noise: an unrelated query returns no chunk at all rather than the
    least-irrelevant one. RRF retrieval still has FTS/TF-IDF as backstops.
    """
    RELEVANCE_FLOOR = 0.05
    index_missing_chunks(db, tenant_id)
    rows = db.query(ChunkEmbedding).filter(ChunkEmbedding.tenant_id == tenant_id).all()
    if not rows:
        return {}
    qvec, _ = embed_texts([query], idf=_idf_for_texts(
        [c.text for c in db.query(Chunk).filter(Chunk.tenant_id == tenant_id).all()]))
    q = np.asarray(qvec[0], dtype=np.float64)
    if float(np.linalg.norm(q)) == 0:
        return {}
    scored: dict[str, float] = {}
    for row in rows:
        try:
            v = np.asarray(json.loads(row.vector_json), dtype=np.float64)
        except Exception:
            continue
        if v.shape != q.shape or float(np.linalg.norm(v)) == 0:
            continue
        sim = float(np.dot(q, v))  # both unit-normalised
        if sim > RELEVANCE_FLOOR:
            scored[row.chunk_id] = sim
    return dict(sorted(scored.items(), key=lambda kv: -kv[1])[:top_k])
