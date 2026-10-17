#!/usr/bin/env python3
"""Compara alvos positivos verificados no texto com cada modo de NER."""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "curadoria"
MODE_LABEL = {
    "NORMA_JURÍDICA": "NORMA",
    "PROPOSIÇÃO_LEGISLATIVA": "PROPOSICAO",
    "ÓRGÃO_PÚBLICO": "ORGAO_PUBLICO",
    "PROGRAMA_GOVERNAMENTAL": "PROGRAMA",
}


def main() -> None:
    targets = list(csv.DictReader((ROOT / "alvos_cobertura_ner_iteracao2.csv").open(encoding="utf-8")))
    components = {item["point_id"]: item for item in map(
        json.loads, (ROOT / "ner_iteracao2_componentes.jsonl").open(encoding="utf-8"))}
    chunks = {(item["document_id"], str(item["chunk_index"])): item for item in map(
        json.loads, (ROOT / "chunks_ner_piloto.jsonl").open(encoding="utf-8"))}
    first = {item["point_id"]: item["spans"] for item in map(
        json.loads, (ROOT / "ner_iteracao2_bert_first.jsonl").open(encoding="utf-8"))}
    curated = defaultdict(list)
    for item in csv.DictReader((ROOT / "ner_iteracao2_curadas.csv").open(encoding="utf-8")):
        curated[item["point_id"]].append(item)
    modes = ["bertimbau", "bertimbau_first", "gliner_base", "gliner_refinado",
             "hibrido_base", "hibrido_refinado_template", "hibrido_curado"]
    rows = []
    for target in targets:
        chunk = chunks[(target["document_id"], target["chunk_index"])]
        record = components[chunk["point_id"]]
        start, end = int(target["start"]), int(target["end"])
        if chunk["content"][start:end] != target["alvo"]:
            raise RuntimeError(f"Alvo mudou: {target}")
        for mode in modes:
            spans = (curated[chunk["point_id"]] if mode == "hibrido_curado"
                     else first[chunk["point_id"]] if mode == "bertimbau_first"
                     else record[mode])
            covering = [span for span in spans if int(span["start"]) <= start and int(span["end"]) >= end]
            exact_type = [span for span in covering if MODE_LABEL.get(span["label"], span["label"]) == target["tipo_esperado"]]
            exact_boundary = [span for span in covering if int(span["start"]) == start and int(span["end"]) == end]
            exact_both = [span for span in exact_boundary if MODE_LABEL.get(span["label"], span["label"]) == target["tipo_esperado"]]
            best = sorted(exact_type or covering, key=lambda span: (int(span["end"]) - int(span["start"]),
                                                               float(span["score"])), reverse=True)
            match = best[0] if best else {}
            rows.append({**target, "mode": mode, "superficie_detectada": bool(covering),
                         "tipo_correto": bool(exact_type), "limites_exatos": bool(exact_boundary),
                         "tipo_e_limites_exatos": bool(exact_both), "texto_detectado": match.get("text", ""),
                         "tipo_detectado": MODE_LABEL.get(match.get("label", ""), match.get("label", "")),
                         "origem": match.get("source", "")})
    columns = list(rows[0])
    with (ROOT / "ner_iteracao2_cobertura_alvos.csv").open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=columns)
        writer.writeheader(); writer.writerows(rows)
    for mode in modes:
        group = [row for row in rows if row["mode"] == mode]
        print(mode, "surface", sum(row["superficie_detectada"] for row in group),
              "strict_type", sum(row["tipo_correto"] for row in group),
              "exact_boundary", sum(row["limites_exatos"] for row in group),
              "exact_type_boundary", sum(row["tipo_e_limites_exatos"] for row in group),
              "total", len(group))
        for kind in ("autor", "entidade_dominio"):
            subset = [row for row in group if row["grupo"] == kind]
            print(" ", kind, "surface", sum(row["superficie_detectada"] for row in subset),
                  "strict_type", sum(row["tipo_correto"] for row in subset), "total", len(subset))


if __name__ == "__main__":
    main()
