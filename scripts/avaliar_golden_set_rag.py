#!/usr/bin/env python3
"""Roda o golden set de perguntas no chat RAG do app e classifica acertos e erros.

Pré-requisitos: Qdrant com as 5 collections e o app rodando (python app.py).
Uso: .venv/bin/python scripts/avaliar_golden_set_rag.py [--url http://127.0.0.1:5000]

Para cada pergunta, chama POST /api/chat só na collection da pergunta e
registra a resposta e os 5 trechos recuperados. Critérios (ver o JSON):
- recuperação: cada PL esperado aparece entre os 3 primeiros trechos, que são
  os que o chat envia ao LLM como contexto;
- diagnóstico: o trecho com a evidência está entre os 3 enviados ao LLM;
- resposta: a resposta contém todos os fatos-chave (sem acento e sem
  diferenciar maiúsculas; alternativas separadas por '|').
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "curadoria/golden_set_rag/golden_set_perguntas.json"
OUT_DIR = ROOT / "curadoria/golden_set_rag"
CONTEXT_K = 3  # chat_rag_service.generate_response usa relevant_docs[:3]


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text.lower())


def document_id(source: dict) -> str:
    """Extrai o ID da proposição do nome do PDF (ex.: PL_3642_2023_2374559.pdf)."""
    match = re.search(r"_(\d+)\.pdf$", source.get("file_name") or "")
    return match.group(1) if match else ""


def fact_present(answer: str, fact: str) -> bool:
    answer = normalize(answer)
    return any(normalize(alt) in answer for alt in fact.split("|"))


def evaluate(question: dict, payload: dict) -> dict:
    sources = payload.get("sources") or []
    ranked = [
        {
            "rank": i + 1,
            "document_id": document_id(s),
            "file_name": s.get("file_name"),
            "chunk_index": s.get("chunk_index"),
            "score": round(float(s.get("score") or 0), 4),
            "trecho": re.sub(r"\s+", " ", s.get("content") or "")[:300],
        }
        for i, s in enumerate(sources)
    ]
    top_context = [r["document_id"] for r in ranked[:CONTEXT_K]]
    expected = question["documentos_esperados"]
    positions = {
        d: next((r["rank"] for r in ranked if r["document_id"] == d), None) for d in expected
    }
    retrieval_ok = all(d in top_context for d in expected)
    # Diagnóstico (não entra no veredito): o trecho com a evidência chegou ao LLM?
    context_text = normalize(" ".join((s.get("content") or "") for s in sources[:CONTEXT_K]))
    evidence_in_context = {e: normalize(e) in context_text for e in question["evidencias"]}
    answer = payload.get("response") or ""
    facts = {f: fact_present(answer, f) for f in question["fatos_chave"]}
    answer_ok = all(facts.values())
    return {
        "id": question["id"],
        "collection": question["collection"],
        "tipo": question["tipo"],
        "pergunta": question["pergunta"],
        "proposicoes_esperadas": question["proposicoes_esperadas"],
        "posicao_pl_esperado": positions,
        "recuperacao_ok": retrieval_ok,
        "evidencia_no_contexto": evidence_in_context,
        "fatos_chave": facts,
        "resposta_ok": answer_ok,
        "resultado": "acerto" if retrieval_ok and answer_ok else "erro",
        "resposta_gerada": answer,
        "processed_by": payload.get("processed_by"),
        "trechos_recuperados": ranked,
        "resposta_referencia": question["resposta_referencia"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://127.0.0.1:5000")
    args = parser.parse_args()

    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    results = []
    for question in golden["perguntas"]:
        response = requests.post(
            f"{args.url}/api/chat",
            json={"message": question["pergunta"], "collection_names": [question["collection"]]},
            timeout=180,
        )
        response.raise_for_status()
        result = evaluate(question, response.json())
        results.append(result)
        print(f"{result['id']:9} {result['resultado']:6} recuperação={result['recuperacao_ok']!s:5} "
              f"evidência_no_contexto={all(result['evidencia_no_contexto'].values())!s:5} "
              f"resposta={result['resposta_ok']!s:5} posições={result['posicao_pl_esperado']}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    meta = {
        "executado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "endpoint": "/api/chat",
        "contexto_k": CONTEXT_K,
        "acertos": sum(r["resultado"] == "acerto" for r in results),
        "total": len(results),
    }
    (OUT_DIR / "resultados.json").write_text(
        json.dumps({"meta": meta, "resultados": results}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    with (OUT_DIR / "resultados.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "collection", "tipo", "resultado", "recuperacao_ok", "resposta_ok",
                         "evidencia_no_contexto", "posicao_pl_esperado", "fatos_ausentes", "pergunta"])
        for r in results:
            missing = [f for f, ok in r["fatos_chave"].items() if not ok]
            writer.writerow([r["id"], r["collection"], r["tipo"], r["resultado"], r["recuperacao_ok"],
                             r["resposta_ok"], all(r["evidencia_no_contexto"].values()),
                             json.dumps(r["posicao_pl_esperado"]),
                             "; ".join(missing), r["pergunta"]])
    print(f"\n{meta['acertos']}/{meta['total']} perguntas deram certo. Resultados em {OUT_DIR.relative_to(ROOT)}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
