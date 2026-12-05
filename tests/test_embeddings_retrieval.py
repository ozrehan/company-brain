import os

import numpy as np
import pytest

from conftest import SAMPLES, auth_headers, make_user, make_workspace, upload


def _seed(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    upload(client, u["access_token"], ws["id"], os.path.join(SAMPLES, "acme_handbook.txt"))
    upload(client, u["access_token"], ws["id"], os.path.join(SAMPLES, "acme_q3_retention_memo.txt"))
    return u, ws


def test_embedding_deterministic_and_unit_norm():
    from app.embeddings import embed_texts, embedding_info
    a, model_a = embed_texts(["customer retention dropped in Q3"])
    b, model_b = embed_texts(["customer retention dropped in Q3"])
    assert model_a == model_b
    assert len(a[0]) == embedding_info()["dim"]
    assert abs(np.linalg.norm(a[0]) - 1.0) < 1e-6
    assert a == b  # deterministic: same text -> same vector


def test_embedding_similar_texts_closer_than_unrelated():
    from app.embeddings import embed_texts
    vecs, _ = embed_texts(["customer retention dropped churn rose",
                           "customer retention fell churn increased",
                           "expense claims travel policy handbook"])
    def cos(x, y):
        return float(np.dot(x, y))
    assert cos(vecs[0], vecs[1]) > cos(vecs[0], vecs[2])


def test_embedding_info_is_honest():
    from app.embeddings import embedding_info
    info = embedding_info()
    assert info["dim"] in (384, 1024)  # 384 MiniLM/fastembed, 1024 hashed fallback
    assert info["backend"] in ("sentence-transformers", "fastembed", "hashed-tfidf")
    assert info["model"]
    assert "note" in info


def test_incremental_indexing_only_indexes_once(client):
    from app.database import SessionLocal
    from app.embeddings import index_missing_chunks
    from app.models import ChunkEmbedding
    u, ws = _seed(client)
    db = SessionLocal()
    try:
        # Upload already indexed every chunk, so a re-index pass is a no-op.
        assert index_missing_chunks(db, ws["id"]) == 0
        assert db.query(ChunkEmbedding).filter(
            ChunkEmbedding.tenant_id == ws["id"]).count() > 0
        # Deleting one embedding re-indexes exactly that chunk.
        row = db.query(ChunkEmbedding).filter(
            ChunkEmbedding.tenant_id == ws["id"]).first()
        db.delete(row)
        db.commit()
        assert index_missing_chunks(db, ws["id"]) == 1
        assert index_missing_chunks(db, ws["id"]) == 0
    finally:
        db.close()


def test_vector_retrieval_ranks_retention_first(client):
    from app.database import SessionLocal
    from app.embeddings import vector_search
    u, ws = _seed(client)
    db = SessionLocal()
    try:
        ranked = vector_search(db, ws["id"], "why did customer retention drop", top_k=5)
        assert ranked
        from app.models import Chunk, Document
        top_chunk = db.query(Chunk).filter(Chunk.id == list(ranked)[0]).first()
        doc = db.query(Document).filter(Document.id == top_chunk.document_id).first()
        assert doc.filename == "acme_q3_retention_memo.txt"
        # Unrelated query must not return the retention memo in its top 3.
        ranked2 = vector_search(db, ws["id"], "expense claims travel policy", top_k=3)
        names = set()
        for cid in ranked2:
            ch = db.query(Chunk).filter(Chunk.id == cid).first()
            names.add(db.query(Document).filter(
                Document.id == ch.document_id).first().filename)
        assert "acme_q3_retention_memo.txt" not in names
    finally:
        db.close()


def test_rrf_search_returns_per_signal_scores(client):
    from app.database import SessionLocal
    from app.retrieval import search
    u, ws = _seed(client)
    db = SessionLocal()
    try:
        results = search(db, ws["id"], "why did customer retention drop", top_k=5)
        assert results
        assert results[0]["document_name"] == "acme_q3_retention_memo.txt"
        for r in results:
            assert {"vector", "tfidf", "fts", "score"} <= set(r)
            assert r["score"] > 0
    finally:
        db.close()
