"""Auditoria reproduzível do manifesto principal e dos PDFs locais."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

from coletar_pls import PROJECT_ROOT, TEMAS
from corpus_definitivo import (
    AMOSTRA, HISTORICO, LIMIAR_SEMELHANCA, MANIFESTO, conferir_linha,
    fragmentos, ler_csv, maior_semelhanca,
)
from curadoria_diversa import MAX_AUTOR, SEED, normalizar, salvar_csv, CAMPOS_TRIAGEM


def executar(meta: int) -> None:
    linhas = ler_csv(MANIFESTO)
    amostra = ler_csv(AMOSTRA)
    historico = ler_csv(HISTORICO)
    erros: list[str] = []
    if linhas[:20] != amostra:
        erros.append("Os 20 registros aprovados não foram preservados integralmente")
    if len(linhas) != meta:
        erros.append(f"Esperados {meta} documentos; encontrados {len(linhas)}")
    ids = [l["id"] for l in linhas]
    hashes = [l["sha256"] for l in linhas]
    if len(set(ids)) != len(ids) or len(set(hashes)) != len(hashes):
        erros.append("IDs ou hashes repetidos no manifesto")
    if set(ids) & {l["id"] for l in historico} or set(hashes) & {l["sha256"] for l in historico}:
        erros.append("Sobreposição com a amostra histórica")

    temas = Counter(l["tema_coleta"] for l in linhas)
    anos = Counter(int(l["ano"]) for l in linhas)
    faixas = Counter((l["tema_coleta"], int(l["ano"])) for l in linhas)
    autores = Counter(
        f"id:{l['primeiro_autor_id']}" if l["primeiro_autor_id"] else f"nome:{normalizar(l['primeiro_autor'])}"
        for l in linhas
    )
    if any(temas[t] != meta // 4 for t in TEMAS):
        erros.append("Distribuição por tema divergente")
    if any(faixas[(t, ano)] != meta // 20 for t in TEMAS for ano in range(2021, 2026)):
        erros.append("Distribuição por tema/ano divergente")
    if max(autores.values(), default=0) > MAX_AUTOR:
        erros.append("Limite de três PDFs por primeiro autor excedido")

    paginas, caracteres, bytes_total = 0, 0, 0
    temas_multiplos, sem_autor_id, com_justificativa = 0, 0, 0
    vistos: dict[str, set[tuple[str, ...]]] = {}
    maior_par = (0.0, "", "")
    pares_25: list[tuple[str, str, float]] = []
    ementas = Counter(normalizar(l["ementa"]) for l in linhas)
    for n, linha in enumerate(linhas, 1):
        pid = linha["id"]
        try:
            if not linha["primeiro_autor"] or not linha["data_apresentacao"].startswith(f"{linha['ano']}-"):
                raise ValueError("Autor ou data de apresentação inválidos")
            if linha["seed"] != SEED or not linha["justificativa_tema"]:
                raise ValueError("Seed ou justificativa temática ausente")
            host = urlparse(linha["url_pdf"]).hostname or ""
            if not host.endswith(".camara.leg.br") and host != "camara.leg.br" and not host.endswith(".camara.gov.br") and host != "camara.gov.br":
                raise ValueError("URL de origem fora dos domínios da Câmara")
            _, texto = conferir_linha(linha, 15, 1500)
            atual = fragmentos(texto)
            similaridade, similar_id = maior_semelhanca(atual, vistos)
            if similaridade > maior_par[0]:
                maior_par = similaridade, pid, similar_id
            if similaridade >= 0.25:
                pares_25.append((pid, similar_id, similaridade))
            vistos[pid] = atual
            paginas += int(linha["paginas"])
            caracteres += int(linha["caracteres"])
            bytes_total += int(linha["tamanho_bytes"])
            temas_multiplos += len(json.loads(linha["temas_oficiais"])) > 1
            sem_autor_id += not bool(linha["primeiro_autor_id"])
            com_justificativa += "justifica" in normalizar(texto)
        except Exception as erro:
            erros.append(f"{pid}: {erro}")
        if n % 20 == 0:
            print(f"Auditados {n}/{len(linhas)} PDFs", flush=True)
    if maior_par[0] >= LIMIAR_SEMELHANCA:
        erros.append(f"Conteúdo quase idêntico: {maior_par}")
    if any(contagem > 1 for contagem in ementas.values()):
        erros.append("Ementas idênticas no corpus")

    # Os selecionados numa rodada anterior podem reaparecer nas páginas consultadas.
    # O status final corresponde ao resultado consolidado daquela rodada.
    meta_por_tema = meta // 4
    triagem_path = PROJECT_ROOT / f"curadoria/triagem_corpus_{meta_por_tema}_por_tema.csv"
    triagem = ler_csv(triagem_path)
    ids_corpus = set(ids)
    for registro in triagem:
        if registro["id"] in ids_corpus:
            registro["status_coleta"] = "selecionado_no_corpus"
    salvar_csv(triagem_path, CAMPOS_TRIAGEM, triagem)
    status = Counter(l["status_coleta"].split(":")[0] for l in triagem)
    status_tema = Counter(l["status_tema"] for l in triagem)
    selecionados_unicos = len({l["id"] for l in triagem if l["status_coleta"] == "selecionado_no_corpus"})

    linhas_relatorio = [
        f"# Qualidade do corpus — {meta} PDFs", "",
        "## Resultado", "",
        f"- PDFs: {len(linhas)}; proposições únicas: {len(set(ids))}; hashes únicos: {len(set(hashes))}.",
        f"- Páginas: {paginas}; caracteres extraíveis: {caracteres}; bytes: {bytes_total}.",
        f"- Primeiros autores distintos: {len(autores)}; maior concentração: {max(autores.values(), default=0)}; sem ID de autor: {sem_autor_id}.",
        f"- PDFs com mais de um tema oficial: {temas_multiplos}; com seção de justificação detectada: {com_justificativa}.",
        f"- Duplicatas de ID, SHA-256 ou ementa: {len(ids)-len(set(ids))}, {len(hashes)-len(set(hashes))}, {sum(c-1 for c in ementas.values())}.",
        f"- Maior similaridade de conjuntos de cinco palavras: {maior_par[0]:.3f}, entre IDs {maior_par[1]} e {maior_par[2]}; limiar de exclusão: {LIMIAR_SEMELHANCA:.2f}.",
        f"- Pares com similaridade ≥ 0,25: {len(pares_25)}.",
        "", "## Distribuição", "",
        "| Tema de seleção | 2021 | 2022 | 2023 | 2024 | 2025 | Total |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for tema in TEMAS:
        numeros = [faixas[(tema, ano)] for ano in range(2021, 2026)]
        linhas_relatorio.append(f"| {tema} | " + " | ".join(map(str, numeros + [temas[tema]])) + " |")
    linhas_relatorio += [
        f"| Total | " + " | ".join(str(anos[ano]) for ano in range(2021, 2026)) + f" | {len(linhas)} |",
        "", "## Triagem e rejeições", "",
        f"- Registros consultados: {len(triagem)}; status temático: {dict(status_tema)}.",
        f"- Resultado da coleta: {dict(status)}.",
        f"- Linhas de triagem selecionadas: {status['selecionado_no_corpus']}; IDs únicos nessas linhas: {selecionados_unicos}. Um ID pode aparecer em mais de um tema oficial consultado.",
        f"- Motivos por candidato: `{triagem_path.name}`. Páginas e parâmetros: `paginas_corpus_{meta_por_tema}_por_tema.json`.",
        "- A classificação de ementa é uma triagem conservadora. Os casos `revisao_necessaria` ficam fora do corpus até revisão humana.",
        "", "## Verificações", "",
        "- Cada PDF foi reaberto em modo estrito e conferido quanto a cabeçalho, ano, páginas, texto em português, Art. 1º, tamanho e SHA-256.",
        "- Os 20 registros aprovados foram comparados integralmente com o manifesto da amostra; a amostra histórica foi mantida separada.",
        f"- Erros: {len(erros)}.",
    ]
    linhas_relatorio += [f"  - {erro}" for erro in erros]
    if pares_25:
        linhas_relatorio += ["", "## Pares para inspeção", ""]
        linhas_relatorio += [f"- {a} / {b}: {s:.3f}" for a, b, s in sorted(pares_25, key=lambda x: -x[2])[:20]]
    destino = PROJECT_ROOT / ("curadoria/qualidade_60.md" if meta == 60 else "curadoria/qualidade_corpus.md")
    destino.write_text("\n".join(linhas_relatorio) + "\n", encoding="utf-8")
    print(f"Erros: {len(erros)}; similaridade máxima: {maior_par[0]:.3f}; relatório: {destino}", flush=True)
    if erros:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--meta", type=int, choices=(60, 120), required=True)
    executar(parser.parse_args().meta)
