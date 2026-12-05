"""Embedding layer (Phase 2, Phase 10 fastembed upgrade).

Backend selection (recorded honestly, never faked), in order:
- ``sentence-transformers`` / ``all-MiniLM-L6-v2`` (384-d) when the library
  AND the model weights are loadable. (Never loadable on this VM — torch
  is too big — so this branch is effectively dormant here.)
- ``fastembed`` (Qdrant, Apache-2.0) / ``BAAI/bge-small-en-v1.5`` (384-d,
  ONNX, CPU-only, no torch) — Phase 10. Measured 2026-12-06 on the 5 demo
  docs (17 chunks): top-1 chunk correct on all 3 test questions, same as
  hashed TF-IDF, but with far clearer separation (fastembed top scores
  0.72-0.87 vs hashed 0.11-0.16 with the runner-up almost tied). The model
  (~65 MB) is downloaded once from Hugging Face on first use; the load is
  attempted only when the model is already cached, or when
  ``EMBEDDING_BACKEND=fastembed`` is set — otherwise a fresh machine would
  hang a request for ~5 minutes on the download and silently fall back
  instead. ``EMBEDDING_BACKEND=hashed`` forces the fallback.
- Fallback: a deterministic hashed TF-IDF embedding, 1024-d,
  unit-normalised. Tokens are hashed (MD5) into buckets with a +/- sign
  from the hash, weighted by 1 + log(tf). It is a real, reproducible
  vector representation (same text -> same vector, similar texts -> higher
  cosine), not a random vector and not a claim of semantic quality equal
  to a neural model. It exists so retrieval, RRF fusion and incremental
  indexing work on any machine.

Which backend is active is exposed via ``embedding_info()`` and in
``GET /models/catalog`` (``embedding`` entry) and in IMPLEMENTATION_STATUS.md.
"""
import hashlib
import json
import math
import os
import re

import numpy as np
from sqlalchemy.orm import Session

from app.models import Chunk, ChunkEmbedding

DIM = 384
HASHED_DIM = 1024  # hashed fallback uses a wider space: fewer bucket
# collisions than 384-d, so unrelated queries score near zero. MiniLM stays 384-d.
ST_MODEL = "all-MiniLM-L6-v2"
FE_MODEL = "BAAI/bge-small-en-v1.5"
FE_MODEL_NAME = "fastembed-bge-small-en-v1.5"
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
_fe_model = None
_fe_tried = False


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


def _fe_cache_present() -> bool:
    """True when the fastembed model is already downloaded. fastembed's
    default cache lives under /tmp on this box (ephemeral 512 MB tmpfs),
    so prefer the persistent ~/.cache/fastembed and check both."""
    import glob
    candidates = [
        os.path.join(os.path.expanduser("~"), ".cache", "fastembed"),
        os.environ.get("FASTEMBED_CACHE_PATH", ""),
        "/tmp/fastembed_cache",
    ]
    for base in candidates:
        if base and glob.glob(os.path.join(base, "models--Qdrant--bge-small-en-v1.5-onnx-Q")):
            return True
    return False


def _try_load_fastembed():
    """Try once to load the fastembed ONNX model; cache the result.

    The first load on a fresh machine downloads ~65 MB from Hugging Face
    and can take minutes on a slow link — so it is only attempted when the
    model is already cached, or when EMBEDDING_BACKEND=fastembed is set
    explicitly. The load runs in a worker thread with a 90 s cap: on
    timeout/failure we fall back to hashed TF-IDF and never retry in this
    process. ``EMBEDDING_BACKEND=hashed`` disables fastembed entirely.
    huggingface_hub's httpx client chokes on this box's NO_PROXY list
    (IPv6 bracket entries), so the load runs with a plain NO_PROXY.
    """
    global _fe_model, _fe_tried
    if _fe_tried:
        return _fe_model
    _fe_tried = True
    if os.environ.get("EMBEDDING_BACKEND", "").lower() == "hashed":
        return None
    if not _fe_cache_present() and os.environ.get("EMBEDDING_BACKEND", "").lower() != "fastembed":
        return None
    try:
        os.environ.setdefault("FASTEMBED_CACHE_PATH",
                              os.path.join(os.path.expanduser("~"), ".cache", "fastembed"))
        import concurrent.futures

        def _load():
            old_no, old_no2 = os.environ.get("NO_PROXY"), os.environ.get("no_proxy")
            os.environ["NO_PROXY"] = "localhost,127.0.0.1"
            os.environ["no_proxy"] = "localhost,127.0.0.1"
            try:
                from fastembed import TextEmbedding

                return TextEmbedding(model_name=FE_MODEL)
            finally:
                if old_no is None:
                    os.environ.pop("NO_PROXY", None)
                else:
                    os.environ["NO_PROXY"] = old_no
                if old_no2 is None:
                    os.environ.pop("no_proxy", None)
                else:
                    os.environ["no_proxy"] = old_no2

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            _fe_model = pool.submit(_load).result(timeout=90)
    except Exception:
        _fe_model = None
    return _fe_model


def embedding_info() -> dict:
    """Which embedding backend is actually active on this machine."""
    model = _try_load_st()
    if model is not None:
        return {"backend": "sentence-transformers", "model": ST_MODEL,
                "dim": DIM, "available": True,
                "note": "Real neural embeddings (all-MiniLM-L6-v2), CPU."}
    fe = _try_load_fastembed()
    if fe is not None:
        return {"backend": "fastembed", "model": FE_MODEL_NAME,
                "dim": DIM, "available": True,
                "note": "Real neural embeddings (fastembed bge-small-en-v1.5, "
                        "ONNX, CPU-only, no torch). Measured 2026-12-06: top-1 "
                        "correct on all 3 demo questions with clear score "
                        "separation (0.72-0.87) vs hashed TF-IDF (0.11-0.16)."}
    return {"backend": "hashed-tfidf", "model": FALLBACK_MODEL,
            "dim": HASHED_DIM, "available": True,
            "note": "Deterministic hashed TF-IDF embedding (1024-d, unit-normalised). "
                    "sentence-transformers / MiniLM not loadable on this machine; "
                    "fastembed not cached (set EMBEDDING_BACKEND=fastembed to "
                    "download its ~65 MB model once, or a hosted embedding API) "
                    "for production semantic search."}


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
    """Return (vectors, model_name). MiniLM when loadable, else fastembed
    (ONNX, CPU), else the hashed TF-IDF fallback. Vectors are always
    unit-normalised, so cosine search works the same for every backend."""
    model = _try_load_st()
    if model is not None:
        arr = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        return [list(map(float, row)) for row in np.asarray(arr)], ST_MODEL
    fe = _try_load_fastembed()
    if fe is not None:
        try:
            vecs = list(fe.embed(texts))
            return [list(map(float, v)) for v in vecs], FE_MODEL_NAME
        except Exception:
            pass  # fall through to the hashed backend, never fail the call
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

    A relevance floor drops chunks whose similarity is just noise: an
    unrelated query returns no chunk at all rather than the least-irrelevant
    one. The floor is backend-dependent, measured 2026-12-06 on the demo
    docs: hashed TF-IDF scores unrelated text near 0.0-0.1 (floor 0.05),
    while neural embeddings (fastembed/ST) have a high cosine baseline —
    unrelated chunks score ~0.45-0.55, relevant ones 0.7-0.9 — so a 0.05
    floor would return everything. The neural floor is 0.60: on the demo
    docs the retention question keeps the memo (0.85) and drops the
    handbook (0.51-0.53), and an expense query keeps the expense chunk
    (0.81) and drops the memo (0.51). RRF retrieval still has FTS/TF-IDF
    as backstops.
    """
    index_missing_chunks(db, tenant_id)
    rows = db.query(ChunkEmbedding).filter(ChunkEmbedding.tenant_id == tenant_id).all()
    if not rows:
        return {}
    qvec, qmodel = embed_texts([query], idf=_idf_for_texts(
        [c.text for c in db.query(Chunk).filter(Chunk.tenant_id == tenant_id).all()]))
    RELEVANCE_FLOOR = 0.60 if qmodel in (FE_MODEL_NAME, ST_MODEL) else 0.05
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
