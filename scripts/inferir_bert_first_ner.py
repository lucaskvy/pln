#!/usr/bin/env python3
"""Repete BERTimbau com agregação por palavra nos mesmos 114 chunks."""

from __future__ import annotations

import json
import math
from pathlib import Path

from span_merge import normalize_label
from transformers import pipeline

ROOT = Path("/app/curadoria")
MODEL = "pierreguillou/ner-bert-base-cased-pt-lenerbr"


def main() -> None:
    chunks = [json.loads(line) for line in (ROOT / "chunks_ner_piloto.jsonl").read_text(encoding="utf-8").splitlines()]
    if len(chunks) != 114:
        raise RuntimeError("Amostra alterada")
    ner = pipeline("ner", model=MODEL, aggregation_strategy="first", device=-1)
    path = ROOT / "ner_iteracao2_bert_first.jsonl"
    temporary = path.with_suffix(".jsonl.tmp")
    with temporary.open("w", encoding="utf-8") as output:
        for index, chunk in enumerate(chunks, 1):
            text = chunk["content"]
            if len(text) > 8000:
                raise RuntimeError("Chunk excede 8.000 caracteres")
            spans = []
            for item in ner(text):
                start, end = int(item["start"]), int(item["end"])
                score = float(item["score"])
                if not (0 <= start < end <= len(text) and math.isfinite(score) and 0 <= score <= 1):
                    raise RuntimeError(f"Span inválido no chunk {chunk['point_id']}")
                spans.append({
                    "text": text[start:end].strip(), "label": normalize_label(item["entity_group"]),
                    "start": start, "end": end, "score": score,
                    "source": "bertimbau_first",
                })
            output.write(json.dumps({"point_id": chunk["point_id"], "spans": spans}, ensure_ascii=False) + "\n")
            if index % 20 == 0 or index == len(chunks):
                print(f"chunks_processed={index}/{len(chunks)}", flush=True)
    temporary.replace(path)
    print(json.dumps({"chunks": len(chunks), "output": str(path)}))


if __name__ == "__main__":
    main()
