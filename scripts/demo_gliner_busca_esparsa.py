#!/usr/bin/env python3
"""Demonstra NER local e consulta esparsa somente leitura em dois chunks reais.

Uso: .venv/bin/python scripts/demo_gliner_busca_esparsa.py
     .venv/bin/python scripts/demo_gliner_busca_esparsa.py --collection pln_cluster_0_saude

Não chama o backend de busca, que pode tentar atualizar vetores esparsos.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.preparar_golden_ner import read_key  # noqa: E402
from src.sparse_encoder import token_index, tokenize  # noqa: E402

QDRANT_URL = "http://127.0.0.1:6333"
NER_URL = "http://127.0.0.1:8080"
SOURCE = "pln_legislacao_corpus"
EXAMPLES = (("2412553", 2), ("2482580", 2))
LABELS = ["pessoa", "organização", "local", "norma", "instituição", "programa governamental"]


def qdrant(session: requests.Session, method: str, path: str, body: dict | None = None) -> dict:
    response = session.request(method, QDRANT_URL + path, json=body, timeout=30)
    response.raise_for_status()
    data = response.json()
    if data.get("status") != "ok":
        raise RuntimeError(f"Qdrant retornou status inesperado em {path}")
    return data["result"]


def sparse_vector(text: str) -> dict:
    """Mesmo TF e hash do src.sparse_encoder, sem depender de qdrant-client."""
    weights: dict[int, float] = {}
    for token, frequency in Counter(tokenize(text)).items():
        index = token_index(token)
        weights[index] = weights.get(index, 0.0) + float(frequency)
    if not weights:
        raise RuntimeError("Entidade sem termos indexáveis")
    indices = sorted(weights)
    return {"indices": indices, "values": [weights[index] for index in indices]}


def source_chunk(session: requests.Session, document_id: str, chunk_index: int) -> dict:
    result = qdrant(session, "POST", f"/collections/{SOURCE}/points/scroll", {
        "filter": {"must": [
            {"key": "document_id", "match": {"value": document_id}},
            {"key": "chunk_index", "match": {"value": chunk_index}},
        ]},
        "limit": 2, "with_payload": True, "with_vector": ["sparse"],
    })
    points = result["points"]
    if len(points) != 1 or points[0]["id"] == 0:
        raise RuntimeError(f"Chunk ausente ou duplicado: {document_id}/{chunk_index}")
    point = points[0]
    payload = point.get("payload") or {}
    if payload.get("document_id") != document_id or payload.get("chunk_index") != chunk_index:
        raise RuntimeError(f"Payload divergente: {document_id}/{chunk_index}")
    content = payload.get("content")
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError(f"Texto vazio: {document_id}/{chunk_index}")
    stored = (point.get("vector") or {}).get("sparse")
    if stored != sparse_vector(content):
        raise RuntimeError(f"Vetor esparso incompatível com o codificador: {document_id}/{chunk_index}")
    return point


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collection", default=SOURCE)
    args = parser.parse_args()
    session = requests.Session()
    session.headers["api-key"] = read_key()
    for name in (SOURCE, args.collection):
        info = qdrant(session, "GET", f"/collections/{name}")
        sparse = info["config"]["params"].get("sparse_vectors") or {}
        if "sparse" not in sparse or sparse["sparse"].get("modifier") != "idf":
            raise RuntimeError(f"Collection {name} não tem vetor sparse com IDF compatível")
    chunks = [source_chunk(session, *example) for example in EXAMPLES]

    health_response = requests.get(NER_URL + "/health", timeout=10)
    health_response.raise_for_status()
    health = health_response.json()
    if not health.get("models_loaded") or health.get("trained_only"):
        raise RuntimeError("GLiNER/BERTimbau ainda não estão prontos")
    response = requests.post(NER_URL + "/extract", json={
        "texts": [point["payload"]["content"] for point in chunks], "labels": LABELS,
    }, timeout=180)
    response.raise_for_status()
    spans_by_chunk = response.json().get("spans")
    if not isinstance(spans_by_chunk, list) or len(spans_by_chunk) != len(chunks):
        raise RuntimeError("Resposta NER incompleta")

    demonstrations = []
    for point, spans in zip(chunks, spans_by_chunk):
        payload = point["payload"]
        text = payload["content"]
        for span in spans:
            if text[span["start"]:span["end"]].strip() != span["text"]:
                raise RuntimeError(f"Offset NER inconsistente no ponto {point['id']}")
        programs = [span for span in spans if span["source"] == "gliner" and span["label"] == "PROGRAMA_GOVERNAMENTAL"]
        if not programs:
            raise RuntimeError(f"Nenhum programa identificado pelo GLiNER em {payload['document_id']}/{payload['chunk_index']}")
        entity = programs[0]["text"]
        query = qdrant(session, "POST", f"/collections/{args.collection}/points/query", {
            "query": sparse_vector(entity), "using": "sparse", "limit": 5,
            "with_payload": True, "with_vector": False,
        })
        demonstrations.append({
            "document_id": payload["document_id"], "chunk_index": payload["chunk_index"],
            "page_number": payload["page_number"], "source_point_id": point["id"],
            "text_input": text, "entities": spans, "query_entity": entity,
            "query_tokens": tokenize(entity),
            "results": [{
                "score": hit["score"], "document_id": hit["payload"].get("document_id"),
                "chunk_index": hit["payload"].get("chunk_index"),
                "page_number": hit["payload"].get("page_number"),
                "file_path": hit["payload"].get("file_path"),
                "content_excerpt": hit["payload"].get("content", "")[:180],
            } for hit in query["points"] if hit["id"] != 0],
        })
    print(json.dumps({
        "source_collection": SOURCE, "search_collection": args.collection,
        "gliner_model": health.get("gliner_model"), "bertimbau_model": health.get("bertimbau_model"),
        "labels_requested": LABELS, "examples": demonstrations,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
