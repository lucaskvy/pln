#!/usr/bin/env python3
"""Compara os modelos do template em 114 chunks, em container descartável."""

from __future__ import annotations

import json
import math
from pathlib import Path

import app as template
from span_merge import merge_span_sources, normalize_label

ROOT = Path("/app/curadoria")
INPUT = ROOT / "chunks_ner_piloto.jsonl"
OUTPUT = ROOT / "ner_iteracao2_componentes.jsonl"
BASE_LABELS = ["pessoa", "organização", "local", "norma", "instituição", "material", "processo"]
FOCUSED_LABELS = [
    "pessoa", "organização", "órgão público", "local", "instituição",
    "programa governamental", "norma jurídica", "proposição legislativa",
]


def bert_spans(raw: list, content: str) -> list[dict]:
    spans = []
    for item in raw:
        start, end = int(item.get("start") or 0), int(item.get("end") or 0)
        surface = content[start:end] if end > start else str(item.get("word") or "").replace("##", "")
        spans.append({
            "text": surface.strip(),
            "label": normalize_label(str(item.get("entity_group") or item.get("entity") or "")),
            "start": start, "end": end if end > start else start + len(surface),
            "source": "bertimbau", "score": float(item.get("score") or 0.0),
        })
    return spans


def gliner_spans(raw: list) -> list[dict]:
    return [{
        "text": str(item.get("text") or "").strip(),
        "label": normalize_label(str(item.get("label") or "")),
        "label_original": str(item.get("label") or ""),
        "start": int(item.get("start") or 0), "end": int(item.get("end") or 0),
        "source": "gliner", "score": float(item.get("score") or 0.0),
    } for item in raw]


def validate(spans: list[dict], content: str) -> None:
    for span in spans:
        start, end, score = span["start"], span["end"], span["score"]
        if not 0 <= start < end <= len(content):
            raise RuntimeError(f"Offsets inválidos: {span}")
        if content[start:end].strip() != span["text"]:
            raise RuntimeError(f"Texto e offsets divergentes: {span}")
        if not math.isfinite(score) or not 0 <= score <= 1:
            raise RuntimeError(f"Confiança inválida: {span}")


def main() -> None:
    chunks = [json.loads(line) for line in INPUT.read_text(encoding="utf-8").splitlines()]
    if len(chunks) != 114 or len({item["point_id"] for item in chunks}) != 114:
        raise RuntimeError("Amostra de chunks alterada")
    template._load_models()
    if template._bert_pipeline is None or template._gliner_model is None:
        raise RuntimeError("BERTimbau ou GLiNER indisponível")
    pipeline = template._bert_pipeline
    gliner = template._gliner_model
    tokenizer = pipeline.tokenizer
    temporary = OUTPUT.with_suffix(".jsonl.tmp")
    with temporary.open("w", encoding="utf-8") as output:
        for index, chunk in enumerate(chunks, 1):
            content = chunk["content"]
            if len(content) > 8000:
                raise RuntimeError(f"Chunk truncado: {chunk['point_id']}")
            # Chamadas diretas: qualquer erro de inferência interrompe o piloto,
            # diferentemente dos wrappers do serviço, que retornam [] em exceções.
            bert = bert_spans(pipeline(content), content)
            gliner_base = gliner_spans(gliner.predict_entities(
                content, BASE_LABELS, threshold=template.GLINER_THRESHOLD,
            ))
            gliner_focus = gliner_spans(gliner.predict_entities(
                content, FOCUSED_LABELS, threshold=template.GLINER_THRESHOLD,
            ))
            for spans in (bert, gliner_base, gliner_focus):
                validate(spans, content)
            tokens = tokenizer(content, return_offsets_mapping=True)
            subword_starts = sorted({int(start) for token, (start, end) in zip(
                tokenizer.convert_ids_to_tokens(tokens["input_ids"]), tokens["offset_mapping"]
            ) if token.startswith("##") and end > start})
            record = {
                "point_id": chunk["point_id"], "document_id": chunk["document_id"],
                "chunk_index": chunk["chunk_index"], "page_number": chunk["page_number"],
                "bertimbau": bert, "gliner_base": gliner_base,
                "gliner_refinado": gliner_focus,
                "hibrido_base": merge_span_sources(bert, gliner_base),
                "hibrido_refinado_template": merge_span_sources(bert, gliner_focus),
                "subword_starts": subword_starts,
            }
            output.write(json.dumps(record, ensure_ascii=False) + "\n")
            if index % 10 == 0 or index == len(chunks):
                print(f"chunks_processed={index}/{len(chunks)}", flush=True)
    temporary.replace(OUTPUT)
    print(json.dumps({"chunks": len(chunks), "output": str(OUTPUT)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
