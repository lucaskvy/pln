#!/usr/bin/env python3
"""Coleta Projetos de Lei da Câmara em PDF e valida o texto para curadoria de PLN.

Uso de teste: .venv/bin/python scripts/coletar_pls.py --por-tema 1
Uso ampliado: .venv/bin/python scripts/coletar_pls.py --por-tema 30

Requer: requests e pypdf (em scripts/requirements-curadoria.txt)
PDFs: data/corpus_legislativo/ (ignorado pelo .gitignore do template)
Manifesto: curadoria/manifesto.csv (versionável)
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import re
import sys
import time
import unicodedata
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

import requests
from pypdf import PdfReader
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

PROJECT_ROOT = Path(__file__).resolve().parent.parent
API = "https://dadosabertos.camara.leg.br/api/v2"
TEMAS = {
    "educacao": "educa",
    "saude": "saude",
    "meio_ambiente": "meio ambiente",
    "seguranca": "seguranca",
}
COLUNAS = ["id", "tema_coleta", "tema_oficial", "proposicao", "data_apresentacao", "ementa", "url_pdf", "paginas", "caracteres", "tamanho_bytes", "sha256", "arquivo"]


def normalizar(texto: str) -> str:
    s = unicodedata.normalize("NFKD", str(texto))
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def sessao_http() -> requests.Session:
    s = requests.Session()
    retry = Retry(total=3, backoff_factor=1.0, status_forcelist=[429, 500, 502, 503, 504], allowed_methods=["GET"])
    s.mount("https://", HTTPAdapter(max_retries=retry))
    s.headers.update({"Accept": "application/json", "User-Agent": "pln-curadoria-academica/1.0"})
    return s


def api_json(sessao: requests.Session, caminho: str, params=None) -> dict:
    resposta = sessao.get(f"{API}{caminho}", params=params, timeout=30)
    resposta.raise_for_status()
    return resposta.json()


def obter_temas(sessao: requests.Session) -> dict:
    dados = api_json(sessao, "/referencias/proposicoes/codTema").get("dados", [])
    saida = {}
    for chave, busca in TEMAS.items():
        opcoes = [(x.get("cod"), x.get("nome", "")) for x in dados if busca in normalizar(x.get("nome", ""))]
        if not opcoes:
            disponiveis = ", ".join(x.get("nome", "") for x in dados)
            raise RuntimeError(f"Não encontrei tema '{chave}' na API. Temas disponíveis: {disponiveis}")
        codigo, nome = opcoes[0]
        saida[chave] = (codigo, nome)
    return saida


def baixar_pdf(sessao: requests.Session, url: str, max_bytes: int) -> bytes:
    parsed = urlparse(url or "")
    host = (parsed.hostname or "").lower()
    if (parsed.scheme not in {"http", "https"} or
        not (host == "camara.leg.br" or host.endswith(".camara.leg.br") or
             host == "camara.gov.br" or host.endswith(".camara.gov.br"))):
        raise ValueError("URL integral ausente ou fora dos domínios da Câmara")
    with sessao.get(url, stream=True, timeout=(15, 40), headers={"Accept": "application/pdf, */*"}) as r:
        r.raise_for_status()
        tam = int(r.headers.get("Content-Length") or 0)
        if tam > max_bytes:
            raise ValueError("arquivo acima do limite")
        corpo = bytearray()
        for pedaco in r.iter_content(128 * 1024):
            corpo.extend(pedaco)
            if len(corpo) > max_bytes:
                raise ValueError("arquivo acima do limite")
    if not bytes(corpo[:5]) == b"%PDF-":
        raise ValueError("o link não retornou um PDF")
    return bytes(corpo)


def avaliar_pdf(conteudo: bytes, min_caracteres: int, max_paginas: int) -> tuple[int, int]:
    pdf = PdfReader(io.BytesIO(conteudo), strict=False)
    paginas = len(pdf.pages)
    if paginas < 2 or paginas > max_paginas:
        raise ValueError(f"PDF com {paginas} páginas, fora de 2–{max_paginas}")
    texto = " ".join((pagina.extract_text() or "") for pagina in pdf.pages)
    caracteres = len(re.sub(r"\s+", " ", texto).strip())
    if caracteres < min_caracteres:
        raise ValueError(f"texto insuficiente ({caracteres} caracteres)")
    return paginas, caracteres


def carregar_existentes(caminho: Path) -> tuple[list[dict], set[str], set[str]]:
    if not caminho.is_file():
        return [], set(), set()
    with caminho.open(newline="", encoding="utf-8") as f:
        linhas = list(csv.DictReader(f))
    def existe_pdf(linha: dict) -> bool:
        arquivo = Path(linha.get("arquivo", ""))
        if not arquivo.is_absolute():
            arquivo = PROJECT_ROOT / arquivo
        return arquivo.is_file()

    linhas = [x for x in linhas if existe_pdf(x)]
    return linhas, {x["id"] for x in linhas}, {x["sha256"] for x in linhas}


def salvar_manifesto(caminho: Path, linhas: list[dict]) -> None:
    """Grava os metadados de forma atômica para permitir retomar coletas interrompidas."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_suffix(".csv.tmp")
    with temporario.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUNAS)
        writer.writeheader()
        writer.writerows(linhas)
    temporario.replace(caminho)


def caminho_registrado(arquivo: Path) -> str:
    """Usa caminhos relativos ao repositório sempre que possível."""
    try:
        return arquivo.resolve().relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return str(arquivo.resolve())


def main() -> int:
    parser = argparse.ArgumentParser(description="Coleta PDFs de Projetos de Lei para o corpus de PLN")
    parser.add_argument("--por-tema", type=int, default=5, help="PDFs válidos por tema (inicial: 5; completo: 30)")
    parser.add_argument("--anos", type=int, nargs="+", help="Anos de busca")
    parser.add_argument("--max-paginas", type=int, default=15)
    parser.add_argument("--min-caracteres", type=int, default=1500)
    parser.add_argument("--saida", type=Path, help="Pasta dos PDFs")
    modos = parser.add_mutually_exclusive_group()
    modos.add_argument("--amostra-diversa", action="store_true", help="Seleciona amostra separada por ano, autor e relevância temática")
    modos.add_argument("--corpus-definitivo", action="store_true", help="Amplia o corpus aprovado com cotas anuais e de autoria")
    args = parser.parse_args()
    if args.por_tema < 1:
        parser.error("--por-tema deve ser positivo")
    if args.corpus_definitivo:
        from corpus_definitivo import executar_corpus

        return executar_corpus(
            por_tema=args.por_tema,
            anos=args.anos or list(range(2021, 2026)),
            saida=args.saida or Path("data/corpus_legislativo_definitivo"),
            max_paginas=args.max_paginas,
            min_caracteres=args.min_caracteres,
        )
    if args.amostra_diversa:
        from curadoria_diversa import executar_amostra

        return executar_amostra(
            por_tema=args.por_tema,
            anos=args.anos or list(range(2021, 2026)),
            saida=args.saida or Path("data/corpus_legislativo_candidato"),
            max_paginas=args.max_paginas,
            min_caracteres=args.min_caracteres,
        )
    args.anos = args.anos or [2025, 2024]
    args.saida = args.saida or Path("data/corpus_legislativo")
    if not args.saida.is_absolute():
        args.saida = PROJECT_ROOT / args.saida
    args.saida.mkdir(parents=True, exist_ok=True)
    csv_path = PROJECT_ROOT / "curadoria" / "manifesto.csv"
    linhas, ids, hashes = carregar_existentes(csv_path)
    s = sessao_http()
    try:
        temas = obter_temas(s)
    except Exception as exc:
        print(f"ERRO ao consultar temas oficiais: {exc}", file=sys.stderr)
        return 1

    for chave, (cod, nome) in temas.items():
        existentes = sum(x["tema_coleta"] == chave for x in linhas)
        print(f"\n=== {chave} | tema oficial: {nome} ({cod}) | já coletados: {existentes} ===")
        if existentes >= args.por_tema:
            continue
        pasta = args.saida / chave
        pasta.mkdir(exist_ok=True)
        vistos_no_loop = set()
        for ano in args.anos:
            if existentes >= args.por_tema:
                break
            for pagina in range(1, 11):
                if existentes >= args.por_tema:
                    break
                try:
                    resposta = api_json(s, "/proposicoes", {"siglaTipo": "PL", "ano": ano, "codTema": cod, "itens": 100, "pagina": pagina, "ordem": "DESC", "ordenarPor": "id"})
                    candidatos = resposta.get("dados", [])
                except Exception as exc:
                    print(f"  Consulta ano={ano}, página={pagina}: {exc}")
                    break
                if not candidatos:
                    break
                for item in candidatos:
                    if existentes >= args.por_tema:
                        break
                    pid = str(item.get("id") or "")
                    if not pid or pid in ids or pid in vistos_no_loop:
                        continue
                    vistos_no_loop.add(pid)
                    try:
                        detalhe = api_json(s, f"/proposicoes/{pid}").get("dados", {})
                        apresentacao = detalhe.get("dataApresentacao") or item.get("dataApresentacao") or ""
                        if (detalhe.get("siglaTipo") != "PL" or
                            detalhe.get("ano") != ano or
                            not str(apresentacao).startswith(f"{ano}-")):
                            raise ValueError(
                                f"metadados inconsistentes: ano={detalhe.get('ano')}, "
                                f"apresentação={apresentacao} (busca={ano})"
                            )
                        url = detalhe.get("urlInteiroTeor") or item.get("urlInteiroTeor")
                        pdf = baixar_pdf(s, url, 10 * 1024 * 1024)
                        sha = hashlib.sha256(pdf).hexdigest()
                        if sha in hashes:
                            continue
                        n_paginas, n_chars = avaliar_pdf(pdf, args.min_caracteres, args.max_paginas)
                        numero = detalhe.get("numero") or item.get("numero") or pid
                        nome_pdf = f"PL_{numero}_{ano}_{pid}.pdf"
                        destino = pasta / nome_pdf
                        destino.write_bytes(pdf)
                        linha = {
                            "id": pid,
                            "tema_coleta": chave,
                            "tema_oficial": nome,
                            "proposicao": f"PL {numero}/{ano}",
                            "data_apresentacao": apresentacao,
                            "ementa": (detalhe.get("ementa") or item.get("ementa") or "").replace("\n", " "),
                            "url_pdf": url,
                            "paginas": n_paginas,
                            "caracteres": n_chars,
                            "tamanho_bytes": len(pdf),
                            "sha256": sha,
                            "arquivo": caminho_registrado(destino),
                        }
                        linhas.append(linha)
                        ids.add(pid)
                        hashes.add(sha)
                        existentes += 1
                        salvar_manifesto(csv_path, linhas)
                        print(f"  OK {linha['proposicao']} | {n_paginas} páginas | {n_chars} caracteres")
                    except Exception as exc:
                        print(f"  Ignorado id={pid}: {str(exc)[:120]}")
                    time.sleep(0.15)
                if len(candidatos) < 100:
                    break
        print(f"Total para {chave}: {existentes}/{args.por_tema}")
        salvar_manifesto(csv_path, linhas)

    print("\n=== RESUMO ===")
    for tema, n in Counter(l["tema_coleta"] for l in linhas).items():
        print(f"{tema}: {n}")
    print(f"Total de PDFs únicos e validados: {len(linhas)}")
    print(f"Metadados: {csv_path.resolve()}")
    if len(linhas) < args.por_tema * len(TEMAS):
        print("ATENÇÃO: a coleta ficou abaixo da meta. Revise os motivos de descarte acima ou amplie os anos.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
