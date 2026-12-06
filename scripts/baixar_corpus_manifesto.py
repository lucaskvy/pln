#!/usr/bin/env python3
"""Baixa os PDFs do corpus a partir do manifesto canônico e confere o SHA-256.

A pasta data/ não é versionada. Este script recria os 120 PDFs nos caminhos
registrados em curadoria/manifesto_corpus.csv (coluna `arquivo`), a partir da
coluna `url_pdf`. Arquivos já presentes com o hash certo não são baixados de novo.
Um PDF com hash diferente do manifesto é recusado e não é gravado.

Uso: .venv/bin/python scripts/baixar_corpus_manifesto.py
"""

from __future__ import annotations

import csv
import hashlib
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "curadoria/manifesto_corpus.csv"
TENTATIVAS = 4


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    with MANIFEST.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    session = requests.Session()
    session.headers["User-Agent"] = "Mozilla/5.0 (corpus PLN)"
    presentes = baixados = 0
    falhas = []
    for i, row in enumerate(rows, 1):
        destino = (ROOT / row["arquivo"]).resolve()
        if not destino.is_relative_to(ROOT / "data"):
            raise ValueError(f"Caminho fora de data/: {row['arquivo']}")
        if destino.is_file() and sha256(destino.read_bytes()) == row["sha256"]:
            presentes += 1
            continue
        conteudo = None
        for tentativa in range(TENTATIVAS):
            try:
                resposta = session.get(row["url_pdf"], timeout=60)
                resposta.raise_for_status()
                conteudo = resposta.content
                break
            except requests.RequestException as erro:
                print(f"  {row['id']}: tentativa {tentativa + 1} falhou ({erro})", file=sys.stderr)
                time.sleep(3 * (tentativa + 1))
        if conteudo is None:
            falhas.append((row["id"], "download falhou"))
            continue
        if sha256(conteudo) != row["sha256"]:
            falhas.append((row["id"], "SHA-256 diferente do manifesto"))
            continue
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(conteudo)
        baixados += 1
        print(f"{i}/{len(rows)} {row['proposicao']} baixado")
        time.sleep(0.5)  # não sobrecarregar o site da Câmara
    print(f"\n{len(rows)} PDFs no manifesto: {presentes} já presentes, {baixados} baixados, {len(falhas)} falhas.")
    for pid, motivo in falhas:
        print(f"  FALHA {pid}: {motivo}")
    return 1 if falhas else 0


if __name__ == "__main__":
    raise SystemExit(main())
