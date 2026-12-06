#!/usr/bin/env python3
"""Avalia a busca do backend no golden set ampliado (45 perguntas, 9 por collection).

Só recuperação, sem gerar respostas com o LLM. Para cada pergunta, roda os três
modos de busca do app (QdrantVectorStore.search_by_mode): densa (cosseno),
léxica (vetor esparso com IDF) e híbrida (fusão RRF), com top_k=10. Calcula
Recall@K e MRR como na seção 29 da aula, com as mesmas funções de
scripts/metricas_golden_set_rag.py:
- por documento: document_id dos resultados, sem repetição e na ordem;
- por trecho: relevante = chunk do PL esperado que contém a evidência literal.

Somente leitura: o backfill de vetores esparsos que a busca léxica do template
dispara antes de buscar é desligado aqui, para o script não gravar no Qdrant.

Pré-requisitos: Qdrant com as 5 collections e acesso à API de embeddings
(a busca densa e a híbrida embutem a pergunta com text-embedding-3-small).
Uso: .venv/bin/python scripts/avaliar_busca_golden_set_ampliado.py
"""

from __future__ import annotations

import csv
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from avaliar_golden_set_rag import normalize  # noqa: E402
from metricas_golden_set_rag import (  # noqa: E402
    chunk_texts, deduplicate_keep_order, recall_at_k, reciprocal_rank,
)
from src.vector_store import QdrantVectorStore  # noqa: E402

DIR = ROOT / "curadoria/golden_set_rag/ampliado"
MODES = {"densa": "dense", "lexica": "lexical", "hibrida": "hybrid"}
KS = (1, 3, 5, 10)
TOP_K = 10


def document_id(file_name: str) -> str:
    match = re.search(r"_(\d+)\.pdf$", file_name or "")
    return match.group(1) if match else ""


def metrics(results: list[dict], expected: set[str], relevant_chunks: set, evidences: list[str]) -> dict:
    docs = deduplicate_keep_order([document_id(r["file_name"]) for r in results])
    chunks = [(document_id(r["file_name"]), int(r["chunk_index"])) for r in results]
    texts = [normalize(r.get("content") or "") for r in results]
    out = {}
    for k in KS:
        out[f"doc_recall@{k}"] = recall_at_k(docs, expected, k)
        out[f"trecho_recall@{k}"] = sum(any(e in t for t in texts[:k]) for e in evidences) / len(evidences)
    out["doc_rr"] = reciprocal_rank(docs, expected)
    out["trecho_rr"] = reciprocal_rank(chunks, relevant_chunks)
    return out


def main() -> int:
    golden = json.loads((DIR / "golden_set_ampliado.json").read_text(encoding="utf-8"))
    store = QdrantVectorStore()
    store._backfill_sparse_vectors = lambda collection_name: 0  # somente leitura

    rows = []
    for q in golden["perguntas"]:
        expected = set(q["documentos_esperados"])
        evidences = [normalize(e) for e in q["evidencias"]]
        relevant_chunks = {key for key, text in chunk_texts(store.client, q["collection"], expected).items()
                           if any(e in normalize(text) for e in evidences)}
        if not relevant_chunks:
            raise ValueError(f"{q['id']}: evidência não encontrada nos chunks do PL esperado")
        for label, mode in MODES.items():
            results = store.search_by_mode(q["collection"], q["pergunta"], mode=mode, top_k=TOP_K)
            row = {"id": q["id"], "origem": q["origem"], "collection": q["collection"],
                   "categoria": q["categoria"], "modo": label,
                   **metrics(results, expected, relevant_chunks, evidences),
                   "trechos_relevantes": sorted(f"{d}#{c}" for d, c in relevant_chunks),
                   "ranking": [f"{document_id(r['file_name'])}#{r['chunk_index']}" for r in results]}
            rows.append(row)
        dense = next(r for r in rows if r["id"] == q["id"] and r["modo"] == "densa")
        print(f"{q['id']:9} {q['categoria']:17} " + "  ".join(
            f"{r['modo']}: doc RR={r['doc_rr']:.2f} trecho RR={r['trecho_rr']:.2f}"
            for r in rows if r["id"] == q["id"]), flush=True)
        del dense

    metric_keys = [f"doc_recall@{k}" for k in KS] + ["doc_rr"] + [f"trecho_recall@{k}" for k in KS] + ["trecho_rr"]

    def summary(items: list[dict]) -> dict:
        return {m.replace("_rr", "_mrr"): round(mean(r[m] for r in items), 4) for m in metric_keys} | {"perguntas": len(items)}

    def grouped(field: str) -> dict:
        values = deduplicate_keep_order([r[field] for r in rows])
        return {v: {label: summary([r for r in rows if r[field] == v and r["modo"] == label]) for label in MODES}
                for v in values}

    out = {
        "meta": {"executado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "perguntas": len(golden["perguntas"]), "top_k": TOP_K,
                 "modos": {"densa": "search_similar (cosseno, vetor dense)",
                           "lexica": "search_lexical (vetor sparse, IDF no Qdrant)",
                           "hibrida": "search_hybrid (RRF k=60 sobre densa e léxica)"}},
        "geral": {label: summary([r for r in rows if r["modo"] == label]) for label in MODES},
        "por_collection": grouped("collection"),
        "por_categoria": grouped("categoria"),
        "por_origem": grouped("origem"),
        "por_pergunta": [{k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()} for r in rows],
    }
    (DIR / "resultados_busca.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with (DIR / "resultados_busca.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "origem", "collection", "categoria", "modo", *metric_keys, "trechos_relevantes", "ranking"])
        for r in rows:
            writer.writerow([r["id"], r["origem"], r["collection"], r["categoria"], r["modo"],
                             *(round(r[m], 4) for m in metric_keys),
                             " ".join(r["trechos_relevantes"]), " ".join(r["ranking"])])
    print()
    for label, s in out["geral"].items():
        print(f"{label:8} doc R@1={s['doc_recall@1']:.3f} R@3={s['doc_recall@3']:.3f} R@10={s['doc_recall@10']:.3f} "
              f"MRR={s['doc_mrr']:.3f} | trecho R@1={s['trecho_recall@1']:.3f} R@3={s['trecho_recall@3']:.3f} "
              f"R@10={s['trecho_recall@10']:.3f} MRR={s['trecho_mrr']:.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
