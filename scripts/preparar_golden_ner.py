#!/usr/bin/env python3
"""Congela uma amostra NER a partir de payloads do Qdrant, sem usar modelos."""

from __future__ import annotations

import csv
import hashlib
import json
import random
import uuid
from collections import Counter, defaultdict
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "curadoria"
MANIFEST = OUT / "manifesto_corpus.csv"
PILOT = OUT / "chunks_ner_piloto.jsonl"
COLLECTION = "pln_legislacao_corpus"
SEED = 20261017
THEMES = ("educacao", "saude", "meio_ambiente", "seguranca")
FINAL_YEARS = ("2022", "2024", "2025")
MIN_CHARS = 500


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_key() -> str:
    """Lê só a chave necessária; nunca imprime valores do .env."""
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        key, separator, value = line.partition("=")
        if separator and key.strip().removeprefix("export ").strip() == "QDRANT_API_KEY":
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            if value:
                return value
    raise RuntimeError("QDRANT_API_KEY ausente no .env")


def post(session: requests.Session, path: str, body: dict) -> dict:
    response = session.post(f"http://127.0.0.1:6333{path}", json=body, timeout=30)
    if response.status_code != 200:
        raise RuntimeError(f"Consulta Qdrant falhou em {path}: HTTP {response.status_code}")
    result = response.json()
    if result.get("status") != "ok":
        raise RuntimeError(f"Resposta Qdrant inesperada em {path}")
    return result["result"]


def document_chunks(session: requests.Session, row: dict) -> list[dict]:
    points: list[dict] = []
    offset = None
    while True:
        query = {
            "filter": {"must": [{"key": "document_id", "match": {"value": row["id"]}}]},
            "limit": 100, "with_payload": True, "with_vector": False,
        }
        if offset is not None:
            query["offset"] = offset
        result = post(session, f"/collections/{COLLECTION}/points/scroll", query)
        points.extend(result["points"])
        offset = result.get("next_page_offset")
        if offset is None:
            break
    if not points:
        raise RuntimeError(f"Documento não indexado: {row['id']}")
    chunks = []
    for point in points:
        payload = point.get("payload") or {}
        text = payload.get("content")
        if (
            point["id"] == 0 or payload.get("document_id") != row["id"]
            or payload.get("sha256") != row["sha256"]
            or payload.get("file_path") != row["arquivo"]
            or not isinstance(text, str) or not text.strip()
            or payload.get("content_sha256") != digest(text.encode("utf-8"))
            or payload.get("page_number", 0) < 1
        ):
            raise RuntimeError(f"Payload inválido ou divergente do manifesto: {row['id']}")
        uuid.UUID(str(point["id"]))
        chunks.append({"point_id": str(point["id"]), **payload})
    chunks.sort(key=lambda item: item["chunk_index"])
    if [item["chunk_index"] for item in chunks] != list(range(len(chunks))):
        raise RuntimeError(f"Índices de chunk incompletos: {row['id']}")
    if any(item["total_chunks"] != len(chunks) for item in chunks):
        raise RuntimeError(f"Total de chunks divergente: {row['id']}")
    return chunks


def choose_pair(chunks: list[dict], rng: random.Random) -> tuple[dict, dict]:
    eligible = [item for item in chunks if len(item["content"]) >= MIN_CHARS]
    if len(eligible) < 2:
        raise RuntimeError(f"Menos de dois chunks com {MIN_CHARS} caracteres")
    midpoint = len(eligible) // 2
    first = rng.choice(eligible[:midpoint])
    late = eligible[midpoint:]
    different_page = [item for item in late if item["page_number"] != first["page_number"]]
    second = rng.choice(different_page or late)
    return first, second


def record(split: str, number: int, row: dict, chunk: dict) -> dict:
    return {
        "annotation_id": f"{'DEV' if split == 'desenvolvimento' else 'FINAL'}-{number:02d}",
        "split": split,
        "document_id": row["id"],
        "tema_coleta": row["tema_coleta"],
        "ano": int(row["ano"]),
        "primeiro_autor": row["primeiro_autor"],
        "proposicao": row["proposicao"],
        "file_path": row["arquivo"],
        "pdf_sha256": row["sha256"],
        "point_id": chunk["point_id"],
        "page_number": chunk["page_number"],
        "chunk_index": chunk["chunk_index"],
        "processing_version": chunk["processing_version"],
        "text_sha256": chunk["content_sha256"],
        "text": chunk["content"],
        "entities": [],
        "annotation_status": "pendente",
        "notes": "",
    }


def write_json(path: Path, value: object) -> None:
    data = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(data, encoding="utf-8")
    temporary.replace(path)


def main() -> None:
    rng = random.Random(SEED)
    rows = list(csv.DictReader(MANIFEST.open(encoding="utf-8", newline="")))
    if len(rows) != 120 or len({row["id"] for row in rows}) != 120:
        raise RuntimeError("Manifesto canônico inesperado")
    by_id = {row["id"]: row for row in rows}
    pilot = [json.loads(line) for line in PILOT.read_text(encoding="utf-8").splitlines()]
    pilot_by_doc: dict[str, list[dict]] = defaultdict(list)
    for item in pilot:
        pilot_by_doc[item["document_id"]].append(item)
    if len(pilot) != 114 or len(pilot_by_doc) != 12:
        raise RuntimeError("Exportação do piloto mudou")
    dev_docs = [by_id[pid] for theme in THEMES for pid in sorted(
        (pid for pid in pilot_by_doc if by_id[pid]["tema_coleta"] == theme),
        key=lambda pid: (by_id[pid]["ano"], pid),
    )]
    if Counter(row["tema_coleta"] for row in dev_docs) != dict.fromkeys(THEMES, 3):
        raise RuntimeError("Piloto não contém três documentos por tema")
    used_authors = {row["primeiro_autor_id"] or row["primeiro_autor"] for row in dev_docs}
    final_docs = []
    for theme in THEMES:
        for year in FINAL_YEARS:
            candidates = [row for row in rows if row["tema_coleta"] == theme
                          and row["ano"] == year and row["id"] not in pilot_by_doc]
            rng.shuffle(candidates)
            chosen = next((row for row in candidates
                           if (row["primeiro_autor_id"] or row["primeiro_autor"]) not in used_authors), None)
            if chosen is None:
                raise RuntimeError(f"Sem autor distinto em {theme}/{year}")
            final_docs.append(chosen)
            used_authors.add(chosen["primeiro_autor_id"] or chosen["primeiro_autor"])
    if len(final_docs) != 12 or {row["id"] for row in dev_docs} & {row["id"] for row in final_docs}:
        raise RuntimeError("Vazamento entre documentos de desenvolvimento e avaliação")
    session = requests.Session()
    session.headers["api-key"] = read_key()
    count = post(session, f"/collections/{COLLECTION}/points/count", {"exact": True})["count"]
    if count != 1290:
        raise RuntimeError(f"Collection com contagem inesperada: {count}")
    selections: dict[str, tuple[dict, dict]] = {}
    versions = set()
    for row in dev_docs + final_docs:
        pdf = (ROOT / row["arquivo"]).resolve()
        if not pdf.is_relative_to(ROOT) or digest(pdf.read_bytes()) != row["sha256"]:
            raise RuntimeError(f"PDF ausente ou hash divergente: {row['id']}")
        chunks = document_chunks(session, row)
        versions.update(item["processing_version"] for item in chunks)
        if row["id"] in pilot_by_doc:
            old = {item["chunk_index"]: item for item in pilot_by_doc[row["id"]]}
            if len(old) != len(chunks) or any(
                old[item["chunk_index"]]["content"] != item["content"]
                or old[item["chunk_index"]]["point_id"] != item["point_id"]
                or old[item["chunk_index"]]["page_number"] != item["page_number"]
                for item in chunks
            ):
                raise RuntimeError(f"Exportação antiga divergente do Qdrant: {row['id']}")
        selections[row["id"]] = choose_pair(chunks, rng)
    if len(versions) != 1:
        raise RuntimeError(f"Versões de chunking misturadas: {len(versions)}")
    development = [record("desenvolvimento", number, row, selections[row["id"]][slot])
                   for slot in (0, 1) for number, row in enumerate(dev_docs, 1 + slot * 12)]
    final = [record("avaliacao_final", number, row, selections[row["id"]][slot])
             for slot in (0, 1) for number, row in enumerate(final_docs, 1 + slot * 12)]
    if len({item["point_id"] for item in development + final}) != 48:
        raise RuntimeError("Chunk repetido na amostra")
    metadata = {
        "seed": SEED, "collection": COLLECTION, "collection_points_at_selection": count,
        "source": "Qdrant payloads; sem vetores ou predições de modelos",
        "manifest_sha256": digest(MANIFEST.read_bytes()),
        "pilot_export_sha256": digest(PILOT.read_bytes()),
        "processing_version": versions.pop(),
        "min_chars": MIN_CHARS,
        "selection_rule": f"2 chunks >={MIN_CHARS} caracteres por PDF: 1 da metade inicial, 1 da metade final; preferir páginas diferentes",
        "final_years_per_theme": list(FINAL_YEARS),
        "development_document_ids": [row["id"] for row in dev_docs],
        "final_document_ids": [row["id"] for row in final_docs],
        "first_12_annotation_ids": [item["annotation_id"] for item in development[:12]],
    }
    outputs = (
        (OUT / "ner_gold_desenvolvimento.json", development),
        (OUT / "ner_gold_avaliacao_final.json", final),
        (OUT / "ner_gold_selecao.json", metadata),
    )
    existing = [path.exists() for path, _ in outputs]
    if any(existing):
        if not all(existing):
            raise RuntimeError("Arquivos de seleção incompletos; nenhum foi sobrescrito")
        if any(json.loads(path.read_text(encoding="utf-8")) != value for path, value in outputs):
            raise RuntimeError("A seleção existente mudou ou contém anotações; arquivos preservados")
    else:
        for path, value in outputs:
            write_json(path, value)
    print(json.dumps({"development_chunks": len(development), "final_chunks": len(final),
                      "documents": len(selections), "collection_points": count,
                      "processing_version": metadata["processing_version"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
