"""Dedução do modelo de embedding em collections sem o ponto de metadados ID 0."""

from types import SimpleNamespace

from src.vector_store import QdrantVectorStore


def _store_with_vectors(params):
    store = object.__new__(QdrantVectorStore)  # evita conectar ao Qdrant
    store._collection_vector_params = lambda name: params
    return store


def test_named_dense_vector_1536_maps_to_openai():
    store = _store_with_vectors({"dense": SimpleNamespace(size=1536)})
    assert store._infer_embedding_model("pln_cluster_0_saude") == "openai"


def test_unnamed_vector_3072_maps_to_gemini():
    store = _store_with_vectors(SimpleNamespace(size=3072))
    assert store._infer_embedding_model("legada") == "gemini"


def test_unknown_dimension_returns_none():
    store = _store_with_vectors({"dense": SimpleNamespace(size=768)})
    assert store._infer_embedding_model("outra") is None
