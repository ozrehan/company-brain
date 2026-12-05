"""Phase 10 — fastembed (Qdrant, Apache-2.0) neural embeddings.

Tests are written to be honest on any machine: when the fastembed model
is cached, the backend must actually be fastembed with 384-d unit vectors
and clear retrieval separation; when it is not cached, the backend must
fall back to hashed TF-IDF and still work. Nothing here downloads a
model — the load only runs if the cache already exists.
"""
import numpy as np


def test_fastembed_backend_when_cached():
    import app.embeddings as emb
    info = emb.embedding_info()
    assert info["backend"] in ("sentence-transformers", "fastembed", "hashed-tfidf")
    if emb._fe_cache_present() and info["backend"] != "sentence-transformers":
        assert info["backend"] == "fastembed"
        assert info["model"] == emb.FE_MODEL_NAME
        assert info["dim"] == 384


def test_fastembed_vectors_deterministic_and_separated():
    import app.embeddings as emb
    if emb.embedding_info()["backend"] != "fastembed":
        return  # not cached on this machine: the fallback is tested elsewhere
    vecs, model = emb.embed_texts([
        "Customer retention dropped because support was slow",
        "Monthly churn rose from 2.1 percent to 3.4 percent in Q3",
        "Expense claims travel policy handbook",
    ])
    assert model == emb.FE_MODEL_NAME
    for v in vecs:
        assert len(v) == 384
        assert abs(np.linalg.norm(v) - 1.0) < 1e-6
    # Same text twice -> identical vector (deterministic).
    again, _ = emb.embed_texts(["Customer retention dropped because support was slow"])
    assert again[0] == vecs[0]
    # The two retention sentences must be closer to each other than either
    # is to the unrelated handbook sentence, at a level far above the
    # hashed backend's noise (hashed: 0.11-0.16, runner-up almost tied).
    # Neural cosine has a high baseline (~0.5 for unrelated text), so the
    # honest gain is the absolute level, not a huge margin: measured
    # 2026-12-06, sim_ret 0.53 vs sim_unrel 0.48 on these short sentences.
    sim_ret = float(np.dot(vecs[0], vecs[1]))
    sim_unrel = float(np.dot(vecs[0], vecs[2]))
    assert sim_ret > 0.5
    assert sim_ret > sim_unrel


def test_hashed_fallback_forced_by_env(monkeypatch):
    import app.embeddings as emb
    monkeypatch.setenv("EMBEDDING_BACKEND", "hashed")
    emb._fe_tried = False
    emb._fe_model = None
    try:
        assert emb._try_load_fastembed() is None
        vecs, model = emb.embed_texts(["customer retention dropped in Q3"])
        assert model == emb.FALLBACK_MODEL
        assert len(vecs[0]) == emb.HASHED_DIM
    finally:
        emb._fe_tried = False
        emb._fe_model = None
        monkeypatch.delenv("EMBEDDING_BACKEND", raising=False)
