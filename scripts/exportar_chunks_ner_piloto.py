#!/usr/bin/env python3
"""Exporta somente os chunks da amostra NER, sem vetores ou escritas no Qdrant."""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

from qdrant_client import QdrantClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts.extrair_entidades_piloto import chunks_for_document, selected_rows  # noqa: E402


def main() -> None:
    rows = selected_rows()
    client = QdrantClient(
        url=f"http://{os.getenv('QDRANT_HOST', '127.0.0.1')}:{os.getenv('QDRANT_PORT', '6333')}",
        api_key=os.environ["QDRANT_API_KEY"], check_compatibility=False,
    )
    chunks = [chunk for row in rows for chunk in chunks_for_document(client, row)]
    if len(chunks) != 114 or len({chunk["point_id"] for chunk in chunks}) != len(chunks):
        raise RuntimeError("A amostra anterior de 114 chunks mudou")
    path = ROOT / "curadoria/chunks_ner_piloto.jsonl"
    with path.open("w", encoding="utf-8") as output:
        for chunk in chunks:
            exported = {key: chunk[key] for key in (
                "point_id", "document_id", "chunk_index", "page_number", "content",
                "tema_coleta", "ano", "primeiro_autor", "file_path", "sha256", "url_pdf",
            )}
            output.write(json.dumps(exported, ensure_ascii=False) + "\n")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    print(json.dumps({"chunks": len(chunks), "sha256_export": digest,
                      "qdrant_points": client.count("pln_legislacao_corpus", exact=True).count}))


if __name__ == "__main__":
    main()
