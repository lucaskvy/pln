#!/usr/bin/env python3
"""Calcula Recall@K e MRR do golden set do RAG a partir da rodada gravada.

Segue a seção 29 da aula (lessons/qdrant_manipulacao_analise_dados.md) e não faz
novas buscas nem chamadas ao LLM. Usa os 5 trechos que o chat devolveu em
curadoria/golden_set_rag/resultados.json. Lê do Qdrant só o texto desses trechos
e dos chunks dos PLs esperados.

Duas granularidades:
- documento (29.24 e 29.25): a lista de document_id dos trechos, sem repetição e
  na ordem; relevantes = documentos_esperados da pergunta;
- trecho: relevante = chunk de um PL esperado que contém, literalmente, uma das
  evidências da pergunta (sem acento, sem diferenciar maiúsculas e espaços).
  Recall@K é a fração das evidências presentes em algum dos K primeiros trechos;
  o RR usa a posição do primeiro trecho relevante.

Pré-requisito: Qdrant com as 5 collections (lê QDRANT_HOST, QDRANT_PORT e
QDRANT_API_KEY do .env).
Uso: .venv/bin/python scripts/metricas_golden_set_rag.py
"""

from __future__ import annotations

import csv
import json
import os
import sys
from pathlib import Path
from statistics import mean

from dotenv import load_dotenv
from qdrant_client import QdrantClient
from qdrant_client.http import models

sys.path.insert(0, str(Path(__file__).resolve().parent))
from avaliar_golden_set_rag import normalize  # noqa: E402  mesma normalização do veredito

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "curadoria/golden_set_rag"
KS = (1, 3, 5)


def deduplicate_keep_order(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


def recall_at_k(retrieved: list[str], relevant: set[str], k: int) -> float:
    return len(set(retrieved[:k]) & relevant) / len(relevant) if relevant else 0.0


def reciprocal_rank(retrieved: list[str], relevant: set[str]) -> float:
    return next((1 / rank for rank, value in enumerate(retrieved, 1) if value in relevant), 0.0)


def chunk_texts(client: QdrantClient, collection: str, document_ids: set[str]) -> dict[tuple[str, int], str]:
    """Texto de todos os chunks dos documentos pedidos, por (document_id, chunk_index)."""
    flt = models.Filter(must=[models.FieldCondition(key="document_id", match=models.MatchAny(any=sorted(document_ids)))])
    texts, offset = {}, None
    while True:
        points, offset = client.scroll(collection, scroll_filter=flt, limit=256, offset=offset,
                                       with_payload=["document_id", "chunk_index", "content"], with_vectors=False)
        for p in points:
            texts[(str(p.payload["document_id"]), int(p.payload["chunk_index"]))] = p.payload.get("content") or ""
        if offset is None:
            return texts


def main() -> int:
    load_dotenv(ROOT / ".env")
    client = QdrantClient(host=os.getenv("QDRANT_HOST", "localhost"), port=int(os.getenv("QDRANT_PORT", "6333")),
                          api_key=os.getenv("QDRANT_API_KEY") or None, https=False)
    golden = {q["id"]: q for q in json.loads((DIR / "golden_set_perguntas.json").read_text(encoding="utf-8"))["perguntas"]}
    run = json.loads((DIR / "resultados.json").read_text(encoding="utf-8"))

    rows = []
    for result in run["resultados"]:
        q = golden[result["id"]]
        expected = set(q["documentos_esperados"])
        ranked = result["trechos_recuperados"]
        docs = deduplicate_keep_order([t["document_id"] for t in ranked])
        texts = chunk_texts(client, q["collection"], expected | set(docs))
        evidences = [normalize(e) for e in q["evidencias"]]
        relevant_chunks = {key for key, text in texts.items()
                           if key[0] in expected and any(e in normalize(text) for e in evidences)}
        if len(relevant_chunks) == 0:
            raise ValueError(f"{q['id']}: nenhuma evidência encontrada nos chunks do PL esperado")
        retrieved_chunks = [(t["document_id"], int(t["chunk_index"])) for t in ranked]
        retrieved_norm = [normalize(texts.get(key, "")) for key in retrieved_chunks]
        row = {"id": q["id"], "collection": q["collection"], "resultado": result["resultado"],
               "documentos_recuperados": docs,
               "trechos_relevantes": sorted(f"{d}#{c}" for d, c in relevant_chunks),
               "trechos_recuperados": [f"{d}#{c}" for d, c in retrieved_chunks]}
        for k in KS:
            row[f"doc_recall@{k}"] = recall_at_k(docs, expected, k)
            row[f"trecho_recall@{k}"] = sum(any(e in t for t in retrieved_norm[:k]) for e in evidences) / len(evidences)
        row["doc_rr"] = reciprocal_rank(docs, expected)
        row["trecho_rr"] = reciprocal_rank(retrieved_chunks, relevant_chunks)
        rows.append(row)

    metric_keys = [f"doc_recall@{k}" for k in KS] + ["doc_rr"] + [f"trecho_recall@{k}" for k in KS] + ["trecho_rr"]

    def summary(items: list[dict]) -> dict:
        return {("doc_mrr" if m == "doc_rr" else "trecho_mrr" if m == "trecho_rr" else m):
                round(mean(r[m] for r in items), 4) for m in metric_keys} | {"perguntas": len(items)}

    collections = deduplicate_keep_order([r["collection"] for r in rows])
    out = {
        "fonte": "resultados.json, rodada de " + run["meta"]["executado_em"],
        "observacao": ("Os K contam os 5 trechos devolvidos pelo chat; os 3 primeiros são os enviados ao LLM. "
                       "Por documento, K conta documentos distintos dentro desses 5 trechos."),
        "geral": summary(rows),
        "por_collection": {c: summary([r for r in rows if r["collection"] == c]) for c in collections},
        "por_pergunta": [{k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()} for r in rows],
    }
    (DIR / "metricas_recuperacao.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with (DIR / "metricas_recuperacao.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "collection", "resultado", *metric_keys, "trechos_relevantes", "trechos_recuperados"])
        for r in rows:
            writer.writerow([r["id"], r["collection"], r["resultado"], *(round(r[m], 4) for m in metric_keys),
                             " ".join(r["trechos_relevantes"]), " ".join(r["trechos_recuperados"])])
    g = out["geral"]
    print(f"Documento: Recall@1={g['doc_recall@1']:.3f} Recall@3={g['doc_recall@3']:.3f} "
          f"Recall@5={g['doc_recall@5']:.3f} MRR={g['doc_mrr']:.3f}")
    print(f"Trecho:    Recall@1={g['trecho_recall@1']:.3f} Recall@3={g['trecho_recall@3']:.3f} "
          f"Recall@5={g['trecho_recall@5']:.3f} MRR={g['trecho_mrr']:.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
