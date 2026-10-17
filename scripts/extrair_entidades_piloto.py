#!/usr/bin/env python3
"""Extrai NER de 12 PDFs curados sem alterar a collection do Qdrant."""

from __future__ import annotations

import csv
import json
import math
import os
import re
import sys
from collections import Counter
from pathlib import Path

import requests
from qdrant_client import QdrantClient
from qdrant_client.models import FieldCondition, Filter, MatchValue

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts.ingerir_corpus import COLLECTION, load_manifest  # noqa: E402

IDS = (
    "2308179", "2347068", "2482580",  # Educação: 2021, 2023, 2025.
    "2309232", "2412553", "2482384",  # Saúde.
    "2279544", "2396626", "2533214",  # Meio Ambiente.
    "2277798", "2347288", "2548441",  # Segurança Pública.
)
LABELS = ("pessoa", "organização", "local", "norma", "instituição", "material", "processo")
OUTPUT = ROOT / "curadoria"
NER_URL = os.getenv("NER_URL", "http://127.0.0.1:8080").rstrip("/")
BATCH_SIZE = 4


def selected_rows() -> list[dict]:
    by_id = {row["id"]: row for row in load_manifest()}
    rows = [by_id[pid] for pid in IDS]
    assert len(rows) == 12
    assert len({row["primeiro_autor_id"] or row["primeiro_autor"] for row in rows}) == 12
    assert Counter(row["tema_coleta"] for row in rows) == {
        "educacao": 3, "saude": 3, "meio_ambiente": 3, "seguranca": 3,
    }
    assert Counter(row["ano"] for row in rows) == {"2021": 4, "2023": 4, "2025": 4}
    return rows


def chunks_for_document(client: QdrantClient, row: dict) -> list[dict]:
    query = Filter(must=[FieldCondition(key="document_id", match=MatchValue(value=row["id"]))])
    chunks = []
    offset = None
    while True:
        batch, offset = client.scroll(
            collection_name=COLLECTION, scroll_filter=query, limit=100,
            offset=offset, with_payload=True, with_vectors=False,
        )
        for point in batch:
            payload = point.payload or {}
            if point.id == 0 or payload.get("document_id") != row["id"]:
                raise RuntimeError(f"Ponto fora do documento {row['id']}")
            if payload.get("sha256") != row["sha256"] or payload.get("file_path") != row["arquivo"]:
                raise RuntimeError(f"Payload divergente do manifesto em {row['id']}")
            text = payload.get("content")
            if not isinstance(text, str) or not text.strip():
                raise RuntimeError(f"Chunk sem texto em {row['id']}")
            chunks.append({"point_id": str(point.id), **payload})
        if offset is None:
            break
    chunks.sort(key=lambda item: item["chunk_index"])
    if not chunks or [chunk["chunk_index"] for chunk in chunks] != list(range(len(chunks))):
        raise RuntimeError(f"Chunks ausentes ou repetidos em {row['id']}")
    if any(chunk["total_chunks"] != len(chunks) for chunk in chunks):
        raise RuntimeError(f"Total de chunks inconsistente em {row['id']}")
    return chunks


def write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=columns)
        writer.writeheader()
        writer.writerows({column: row.get(column, "") for column in columns} for row in rows)


def frequency_rows(mentions: list[dict]) -> list[dict]:
    """Conta menções brutas por tipo e forma textual, mantendo os documentos."""
    groups: dict[tuple[str, str], dict] = {}
    for mention in mentions:
        normalized = re.sub(r"\s+", " ", mention["entity_text"]).strip().casefold()
        key = (mention["label"], normalized)
        group = groups.setdefault(key, {
            "label": mention["label"], "entity_normalizada": normalized,
            "entity_exemplo": mention["entity_text"], "frequencia": 0,
            "document_ids": set(), "unique_spans": set(),
        })
        group["frequencia"] += 1
        group["document_ids"].add(mention["document_id"])
        group["unique_spans"].add((mention["point_id"], mention["start"], mention["end"]))
    result = []
    for group in groups.values():
        result.append({
            "label": group["label"],
            "entity_normalizada": group["entity_normalizada"],
            "entity_exemplo": group["entity_exemplo"],
            "frequencia_mencoes": group["frequencia"],
            "frequencia_spans_unicos": len(group["unique_spans"]),
            "n_documentos": len(group["document_ids"]),
            "document_ids": ";".join(sorted(group["document_ids"])),
        })
    return sorted(result, key=lambda row: (-row["frequencia_mencoes"], row["label"], row["entity_normalizada"]))


def main() -> None:
    rows = selected_rows()
    client = QdrantClient(
        url=f"http://{os.getenv('QDRANT_HOST', '127.0.0.1')}:{os.getenv('QDRANT_PORT', '6333')}",
        api_key=os.environ["QDRANT_API_KEY"], check_compatibility=False,
    )
    if COLLECTION not in {item.name for item in client.get_collections().collections}:
        raise RuntimeError(f"Collection ausente: {COLLECTION}")
    response = requests.get(f"{NER_URL}/health", timeout=10)
    response.raise_for_status()
    health = response.json()
    if not health.get("models_loaded") or health.get("trained_only"):
        raise RuntimeError("Serviço sem modelos Hub/BERTimbau prontos")

    chunks = [chunk for row in rows for chunk in chunks_for_document(client, row)]
    if len({chunk["point_id"] for chunk in chunks}) != len(chunks):
        raise RuntimeError("Ponto repetido entre os documentos selecionados")
    output_rows = []
    offset_mismatches = 0
    for start in range(0, len(chunks), BATCH_SIZE):
        batch = chunks[start:start + BATCH_SIZE]
        response = requests.post(
            f"{NER_URL}/extract",
            json={"texts": [chunk["content"] for chunk in batch], "labels": list(LABELS)},
            timeout=180,
        )
        response.raise_for_status()
        body = response.json()
        span_lists = body.get("spans")
        if not isinstance(span_lists, list) or len(span_lists) != len(batch):
            raise RuntimeError(f"Resposta NER incompleta no lote de chunks {start}")
        for chunk, spans in zip(batch, span_lists):
            for span in spans:
                begin, end = int(span["start"]), int(span["end"])
                text = str(span["text"]).strip()
                score = float(span["score"]) if span.get("score") is not None else None
                if not text or not 0 <= begin < end <= len(chunk["content"]):
                    raise RuntimeError(f"Span inválido no ponto {chunk['point_id']}")
                if score is not None and (not math.isfinite(score) or not 0 <= score <= 1):
                    raise RuntimeError(f"Confiança inválida no ponto {chunk['point_id']}")
                if chunk["content"][begin:end].strip() != text:
                    offset_mismatches += 1
                output_rows.append({
                    "document_id": chunk["document_id"],
                    "tema_coleta": chunk["tema_coleta"],
                    "ano": chunk["ano"],
                    "primeiro_autor": chunk["primeiro_autor"],
                    "file_path": chunk["file_path"],
                    "url_pdf": chunk["url_pdf"],
                    "point_id": chunk["point_id"],
                    "chunk_index": chunk["chunk_index"],
                    "page_number": chunk["page_number"],
                    "entity_text": text,
                    "label": str(span["label"]),
                    "source": str(span["source"]),
                    "score": score,
                    "start": begin,
                    "end": end,
                    "context": chunk["content"][max(0, begin - 75):min(len(chunk["content"]), end + 75)].replace("\n", " "),
                })
        print(f"chunks_processed={min(start + BATCH_SIZE, len(chunks))}/{len(chunks)}", flush=True)

    sample_columns = ["id", "tema_coleta", "ano", "primeiro_autor", "primeiro_autor_id", "arquivo", "sha256", "ementa"]
    write_csv(OUTPUT / "amostra_ner_piloto.csv", sample_columns, rows)
    entity_columns = list(output_rows[0]) if output_rows else [
        "document_id", "tema_coleta", "ano", "primeiro_autor", "file_path", "url_pdf",
        "point_id", "chunk_index", "page_number", "entity_text", "label", "source",
        "score", "start", "end", "context",
    ]
    write_csv(OUTPUT / "entidades_piloto.csv", entity_columns, output_rows)
    frequency_columns = ["label", "entity_normalizada", "entity_exemplo", "frequencia_mencoes", "frequencia_spans_unicos", "n_documentos", "document_ids"]
    write_csv(OUTPUT / "frequencias_entidades_piloto.csv", frequency_columns, frequency_rows(output_rows))
    summary = {
        "collection": COLLECTION,
        "document_ids": list(IDS),
        "documents": len(rows),
        "pages": sum(int(row["paginas"]) for row in rows),
        "chunks": len(chunks),
        "spans": len(output_rows),
        "labels_requested": list(LABELS),
        "model_health": {key: health.get(key) for key in (
            "bertimbau_model", "gliner_model", "device", "trained_only", "models_loaded"
        )},
        "by_label": dict(sorted(Counter(item["label"] for item in output_rows).items())),
        "by_source": dict(sorted(Counter(item["source"] for item in output_rows).items())),
        "by_theme": dict(sorted(Counter(item["tema_coleta"] for item in output_rows).items())),
        "documents_with_spans": len({item["document_id"] for item in output_rows}),
        "chunks_with_spans": len({item["point_id"] for item in output_rows}),
        "missing_scores": sum(item["score"] is None for item in output_rows),
        "offset_text_mismatches": offset_mismatches,
    }
    (OUTPUT / "resumo_ner_piloto.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
