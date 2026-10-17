#!/usr/bin/env python3
"""Valida arquivos anotados manualmente, sem executar NER ou calcular métricas."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TYPES = {
    "PESSOA", "ORGANIZACAO", "ORGAO_PUBLICO", "LOCALIDADE", "PROGRAMA_PUBLICO",
    "FUNDO_PUBLICO", "NORMA_JURIDICA", "PROPOSICAO_LEGISLATIVA", "SISTEMA_PUBLICO",
    "EXAME_PUBLICO", "INICIATIVA_PUBLICA", "PROJETO_INFRAESTRUTURA",
}
ZONES = {"corpo", "cabecalho", "rodape", "assinatura"}
STATUSES = {"pendente", "em_anotacao", "revisao_necessaria", "concluido"}
EDITABLE = {"entities", "annotation_status", "notes"}


def fail(message: str) -> None:
    raise ValueError(message)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arquivo", type=Path, help="JSON baixado da interface de anotação")
    args = parser.parse_args()
    annotations = json.loads(args.arquivo.read_text(encoding="utf-8"))
    if not isinstance(annotations, list) or len(annotations) != 24:
        fail("O arquivo deve conter os 24 chunks de uma divisão")
    prefix = {item.get("split") for item in annotations}
    if prefix not in ({"desenvolvimento"}, {"avaliacao_final"}):
        fail("Divisões misturadas ou desconhecidas")
    split = next(iter(prefix))
    frozen = json.loads((ROOT / "curadoria" / f"ner_gold_{split}.json").read_text(encoding="utf-8"))
    if [item.get("annotation_id") for item in annotations] != [item["annotation_id"] for item in frozen]:
        fail("IDs ou ordem dos chunks diferem da amostra congelada")
    states = Counter()
    count = 0
    for item, original in zip(annotations, frozen):
        name = original["annotation_id"]
        if {key: value for key, value in item.items() if key not in EDITABLE} != {
            key: value for key, value in original.items() if key not in EDITABLE
        }:
            fail(f"Texto ou metadados alterados em {name}")
        if hashlib.sha256(item["text"].encode("utf-8")).hexdigest() != item["text_sha256"]:
            fail(f"Hash do texto divergente em {name}")
        if item.get("annotation_status") not in STATUSES or not isinstance(item.get("notes"), str):
            fail(f"Estado ou observações inválidos em {name}")
        states[item["annotation_status"]] += 1
        entities = item.get("entities")
        if not isinstance(entities, list):
            fail(f"Lista de menções ausente em {name}")
        if any(not isinstance(entity, dict) or type(entity.get("start")) is not int for entity in entities):
            fail(f"Menção sem início numérico em {name}")
        previous_end = -1
        for entity in sorted(entities, key=lambda value: value["start"]):
            start, end = entity.get("start"), entity.get("end")
            if (type(start) is not int or type(end) is not int or not 0 <= start < end <= len(item["text"])
                    or start < previous_end):
                fail(f"Offsets inválidos ou sobrepostos em {name}")
            if entity.get("text") != item["text"][start:end] or entity.get("type") not in TYPES or entity.get("zone") not in ZONES:
                fail(f"Texto, tipo ou zona inválidos em {name}")
            previous_end = end
            count += 1
    print(json.dumps({"split": split, "chunks": len(annotations), "states": states,
                      "annotated_mentions": count}, ensure_ascii=False))


if __name__ == "__main__":
    main()
