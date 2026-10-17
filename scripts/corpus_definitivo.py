"""Amplia a amostra aprovada sem alterar os manifestos anteriores."""

from __future__ import annotations

import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from pypdf import PdfReader

from coletar_pls import (
    PROJECT_ROOT, TEMAS, api_json, baixar_pdf, caminho_registrado, obter_temas,
    sessao_http,
)
from curadoria_diversa import (
    CAMPOS_MANIFESTO, CAMPOS_TRIAGEM, MAX_AUTOR, MAX_CONSULTAS_POR_FAIXA,
    SEED, buscar_candidatos, classificar_ementa, normalizar, primeiro_autor,
    salvar_csv, validar_texto_pdf,
)

MANIFESTO = PROJECT_ROOT / "curadoria/manifesto_corpus.csv"
AMOSTRA = PROJECT_ROOT / "curadoria/manifesto_candidato.csv"
HISTORICO = PROJECT_ROOT / "curadoria/manifesto.csv"
LIMIAR_SEMELHANCA = 0.55
ANOS = list(range(2021, 2026))
EXCLUSOES_MANUAIS = {
    "2363262": "Dispositivo institui somente data comemorativa; conteúdo legislativo curto para o corpus de políticas ambientais",
}
REGISTRO_EXCLUSOES = PROJECT_ROOT / "curadoria/exclusoes_corpus.csv"


def ler_csv(caminho: Path) -> list[dict]:
    with caminho.open(newline="", encoding="utf-8") as arquivo:
        return list(csv.DictReader(arquivo))


def texto_pdf(caminho: Path) -> str:
    leitor = PdfReader(caminho, strict=True)
    return " ".join(pagina.extract_text() or "" for pagina in leitor.pages)


def fragmentos(texto: str) -> set[tuple[str, ...]]:
    palavras = re.findall(r"[a-z]+", normalizar(texto))
    return set(zip(*(palavras[i:] for i in range(5))))


def maior_semelhanca(atual: set[tuple[str, ...]], anteriores: dict[str, set[tuple[str, ...]]]) -> tuple[float, str]:
    maior, outro = 0.0, ""
    for pid, fragmentos_anteriores in anteriores.items():
        intersecao = len(atual & fragmentos_anteriores)
        uniao = len(atual) + len(fragmentos_anteriores) - intersecao
        valor = intersecao / uniao if uniao else 0.0
        if valor > maior:
            maior, outro = valor, pid
    return maior, outro


def conferir_linha(linha: dict, max_paginas: int, min_caracteres: int) -> tuple[Path, str]:
    relativo = Path(linha["arquivo"])
    caminho = (PROJECT_ROOT / relativo).resolve()
    if relativo.is_absolute() or not caminho.is_relative_to(PROJECT_ROOT) or not caminho.is_file():
        raise RuntimeError(f"Caminho inválido ou PDF ausente: {relativo}")
    conteudo = caminho.read_bytes()
    if hashlib.sha256(conteudo).hexdigest() != linha["sha256"] or len(conteudo) != int(linha["tamanho_bytes"]):
        raise RuntimeError(f"Integridade divergente: {relativo}")
    paginas, caracteres = validar_texto_pdf(conteudo, int(linha["ano"]), min_caracteres, max_paginas)
    if paginas != int(linha["paginas"]) or caracteres != int(linha["caracteres"]):
        raise RuntimeError(f"Contagem de páginas/caracteres divergente: {relativo}")
    if linha["status_tema"] != "aprovada" or classificar_ementa(linha["tema_coleta"], linha["ementa"])[0] != "aprovada":
        raise RuntimeError(f"Relevância temática insuficiente: {linha['id']}")
    temas = json.loads(linha["temas_oficiais"])
    if not temas or linha["tema_oficial"] not in {t.get("tema") for t in temas}:
        raise RuntimeError(f"Tema oficial ausente dos metadados: {linha['id']}")
    texto = texto_pdf(caminho)
    if not re.search(r"\bart\.?\s*1(?:o)?\b", normalizar(texto)):
        raise RuntimeError(f"Texto sem dispositivo legislativo inicial: {linha['id']}")
    return caminho, texto


def preparar_existentes(max_paginas: int, min_caracteres: int) -> tuple[list[dict], set[str], set[str], Counter, Counter, dict]:
    amostra = ler_csv(AMOSTRA)
    if len(amostra) != 20 or Counter(l["tema_coleta"] for l in amostra) != Counter({tema: 5 for tema in TEMAS}):
        raise RuntimeError("A amostra aprovada de 20 PDFs está ausente ou incompleta")
    linhas = ler_csv(MANIFESTO) if MANIFESTO.exists() else [dict(l) for l in amostra]
    if {l["id"] for l in amostra} - {l["id"] for l in linhas}:
        raise RuntimeError("O manifesto principal perdeu PDFs da amostra aprovada")
    ids, hashes, fragmentos_anteriores = set(), set(), {}
    autores, faixas = Counter(), Counter()
    for linha in linhas:
        if linha["id"] in ids or linha["sha256"] in hashes:
            raise RuntimeError(f"ID ou SHA-256 duplicado no manifesto: {linha['id']}")
        _, texto = conferir_linha(linha, max_paginas, min_caracteres)
        ids.add(linha["id"])
        hashes.add(linha["sha256"])
        autor = f"id:{linha['primeiro_autor_id']}" if linha["primeiro_autor_id"] else f"nome:{normalizar(linha['primeiro_autor'])}"
        autores[autor] += 1
        faixas[(linha["tema_coleta"], int(linha["ano"]))] += 1
        fragmentos_anteriores[linha["id"]] = fragmentos(texto)
    if any(valor > MAX_AUTOR for valor in autores.values()):
        raise RuntimeError("O manifesto principal excede o limite de autoria")
    return linhas, ids, hashes, autores, faixas, fragmentos_anteriores


def aplicar_exclusoes() -> None:
    """Conserva o PDF rejeitado em pasta de revisão e retira só sua linha do corpus."""
    if not MANIFESTO.exists():
        return
    linhas = ler_csv(MANIFESTO)
    rejeitadas = [l for l in linhas if l["id"] in EXCLUSOES_MANUAIS]
    if not rejeitadas:
        return
    if any(l["id"] in {a["id"] for a in ler_csv(AMOSTRA)} for l in rejeitadas):
        raise RuntimeError("Exclusão manual afetaria a amostra aprovada")
    anteriores = ler_csv(REGISTRO_EXCLUSOES) if REGISTRO_EXCLUSOES.exists() else []
    registros = list(anteriores)
    for linha in rejeitadas:
        origem = (PROJECT_ROOT / linha["arquivo"]).resolve()
        if not origem.is_file() or hashlib.sha256(origem.read_bytes()).hexdigest() != linha["sha256"]:
            raise RuntimeError(f"PDF rejeitado ausente ou alterado: {linha['id']}")
        destino = PROJECT_ROOT / "data/corpus_legislativo_revisao" / origem.name
        if destino.exists():
            raise RuntimeError(f"Destino de revisão já existe: {destino}")
        registros.append({"id": linha["id"], "tema_coleta": linha["tema_coleta"],
                          "ano": linha["ano"], "motivo": EXCLUSOES_MANUAIS[linha["id"]],
                          "arquivo_original": linha["arquivo"], "arquivo_revisao": caminho_registrado(destino),
                          "sha256": linha["sha256"]})
    salvar_csv(REGISTRO_EXCLUSOES,
               ["id", "tema_coleta", "ano", "motivo", "arquivo_original", "arquivo_revisao", "sha256"], registros)
    salvar_csv(MANIFESTO, CAMPOS_MANIFESTO, [l for l in linhas if l["id"] not in EXCLUSOES_MANUAIS])
    for linha in rejeitadas:
        origem = PROJECT_ROOT / linha["arquivo"]
        destino = PROJECT_ROOT / "data/corpus_legislativo_revisao" / origem.name
        destino.parent.mkdir(parents=True, exist_ok=True)
        origem.rename(destino)
        print(f"EXCLUIDO DO CORPUS {linha['id']}: {EXCLUSOES_MANUAIS[linha['id']]}", flush=True)


def executar_corpus(por_tema: int, anos: list[int], saida: Path, max_paginas: int, min_caracteres: int) -> int:
    if por_tema not in (15, 30):
        raise ValueError("O corpus definitivo aceita somente 15 ou 30 PDFs por tema")
    if sorted(set(anos)) != ANOS:
        raise ValueError("Use exatamente os anos 2021 a 2025")
    saida = (PROJECT_ROOT / saida).resolve()
    if not saida.is_relative_to(PROJECT_ROOT):
        raise ValueError("A pasta de saída precisa estar dentro do repositório")
    aplicar_exclusoes()
    linhas, ids, hashes, autores, faixas, textos = preparar_existentes(max_paginas, min_caracteres)
    if len(linhas) > por_tema * len(TEMAS):
        raise ValueError("A meta solicitada é menor que o corpus já consolidado")
    if all(faixas[(tema, ano)] >= por_tema // 5 for tema in TEMAS for ano in ANOS):
        print(f"Corpus já completo: {len(linhas)} PDFs; manifesto e PDFs inalterados")
        return 0

    historico = ler_csv(HISTORICO)
    ids_historicos = {l["id"] for l in historico}
    hashes_historicos = {l["sha256"] for l in historico}
    if ids & ids_historicos or hashes & hashes_historicos:
        raise RuntimeError("O manifesto principal coincide com a amostra histórica")

    sessao = sessao_http()
    temas = obter_temas(sessao)
    pools, triagem, paginas = buscar_candidatos(sessao, temas, ANOS)
    cache_autores: dict[str, tuple[str, str, str, str]] = {}
    falhas: set[str] = set()
    ementas = {normalizar(l["ementa"]) for l in linhas}
    triagem_path = PROJECT_ROOT / f"curadoria/triagem_corpus_{por_tema}_por_tema.csv"
    paginas_path = PROJECT_ROOT / f"curadoria/paginas_corpus_{por_tema}_por_tema.json"

    def tentar(candidato: dict, tema: str, ano: int, preferir_novo: bool) -> bool:
        item, registro = candidato["item"], candidato["triagem"]
        pid = str(item["id"])
        if pid in EXCLUSOES_MANUAIS:
            registro["status_coleta"] = "revisao_manual_sem_dispositivo_substantivo"
            return False
        if pid in ids:
            if registro["status_coleta"] != "selecionado":
                registro["status_coleta"] = "ja_no_corpus"
            return False
        if pid in ids_historicos:
            registro["status_coleta"] = "amostra_historica_excluida"
            return False
        if pid in falhas:
            return False
        try:
            if pid not in cache_autores:
                cache_autores[pid] = primeiro_autor(sessao, pid)
            nome, autor_id, autor_uri, chave_autor = cache_autores[pid]
            registro["primeiro_autor"] = nome
            if not chave_autor:
                registro["status_coleta"] = "autor_nao_informado"
                falhas.add(pid)
                return False
            if autores[chave_autor] >= MAX_AUTOR:
                registro["status_coleta"] = "limite_autor"
                return False
            if preferir_novo and autores[chave_autor]:
                registro["status_coleta"] = "autor_ja_representado"
                return False

            detalhe = api_json(sessao, f"/proposicoes/{pid}").get("dados", {})
            apresentacao = str(detalhe.get("dataApresentacao") or "")
            if detalhe.get("siglaTipo") != "PL" or detalhe.get("ano") != ano or not apresentacao.startswith(f"{ano}-"):
                raise ValueError("Metadados detalhados de tipo/ano/apresentação inconsistentes")
            ementa = (detalhe.get("ementa") or "").replace("\n", " ").strip()
            status, justificativa = classificar_ementa(tema, ementa)
            registro["status_tema"], registro["justificativa_tema"] = status, justificativa
            if status != "aprovada":
                registro["status_coleta"] = "revisao_ementa_detalhada"
                falhas.add(pid)
                return False
            if normalizar(ementa) in ementas:
                registro["status_coleta"] = "ementa_identica"
                return False
            temas_oficiais = api_json(sessao, f"/proposicoes/{pid}/temas").get("dados", [])
            if int(temas[tema][0]) not in {int(t["codTema"]) for t in temas_oficiais}:
                raise ValueError("Tema consultado ausente da classificação oficial detalhada")
            url = detalhe.get("urlInteiroTeor") or item.get("urlInteiroTeor")
            pdf = baixar_pdf(sessao, url, 10 * 1024 * 1024)
            sha = hashlib.sha256(pdf).hexdigest()
            if sha in hashes or sha in hashes_historicos:
                registro["status_coleta"] = "sha256_duplicado"
                falhas.add(pid)
                return False
            paginas_pdf, caracteres = validar_texto_pdf(pdf, ano, min_caracteres, max_paginas)
            destino = saida / tema / f"PL_{detalhe.get('numero') or item.get('numero')}_{ano}_{pid}.pdf"
            if destino.exists():
                raise ValueError("Arquivo já existe sem registro no manifesto")
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(pdf)
            try:
                _, texto = conferir_linha({
                    "arquivo": caminho_registrado(destino), "sha256": sha,
                    "tamanho_bytes": str(len(pdf)), "ano": str(ano), "paginas": str(paginas_pdf),
                    "caracteres": str(caracteres), "status_tema": status,
                    "tema_coleta": tema, "ementa": ementa, "temas_oficiais": json.dumps(temas_oficiais),
                    "tema_oficial": temas[tema][1], "id": pid,
                }, max_paginas, min_caracteres)
                f = fragmentos(texto)
                semelhanca, similar_id = maior_semelhanca(f, textos)
                if semelhanca >= LIMIAR_SEMELHANCA:
                    registro["status_coleta"] = f"conteudo_muito_semelhante:{similar_id}:{semelhanca:.3f}"
                    falhas.add(pid)
                    return False
                numero = detalhe.get("numero") or item.get("numero")
                linha = {
                    "id": pid, "tema_coleta": tema, "tema_oficial": temas[tema][1],
                    "proposicao": f"PL {numero}/{ano}", "ano": ano,
                    "data_apresentacao": apresentacao, "primeiro_autor": nome,
                    "primeiro_autor_id": autor_id, "primeiro_autor_uri": autor_uri,
                    "ementa": ementa,
                    "temas_oficiais": json.dumps(temas_oficiais, ensure_ascii=False, sort_keys=True),
                    "status_tema": status, "justificativa_tema": justificativa,
                    "url_pdf": url, "paginas": paginas_pdf, "caracteres": caracteres,
                    "tamanho_bytes": len(pdf), "sha256": sha,
                    "arquivo": caminho_registrado(destino), "pagina_origem": registro["pagina_origem"],
                    "seed": SEED, "limite_autor_excedido": "nao",
                }
                salvar_csv(MANIFESTO, CAMPOS_MANIFESTO, linhas + [linha])
                linhas.append(linha)
                ids.add(pid)
                hashes.add(sha)
                autores[chave_autor] += 1
                faixas[(tema, ano)] += 1
                textos[pid] = f
                ementas.add(normalizar(ementa))
                registro["status_coleta"] = "selecionado"
                print(f"SELECIONADO {len(linhas)}/{por_tema*4} {tema}/{ano}: {linha['proposicao']} — {nome}", flush=True)
                return True
            finally:
                if pid not in ids:
                    destino.unlink(missing_ok=True)
        except Exception as erro:
            falhas.add(pid)
            registro["status_coleta"] = f"erro: {str(erro)[:120]}"
            return False

    try:
        alvo_anual = por_tema // 5
        for rodada in range(1, alvo_anual + 1):
            for ano in ANOS:
                for tema in TEMAS:
                    if faixas[(tema, ano)] >= rodada:
                        continue
                    grupo = pools[(tema, ano)][:MAX_CONSULTAS_POR_FAIXA]
                    for preferir_novo in (True, False):
                        if faixas[(tema, ano)] >= rodada:
                            break
                        for candidato in grupo:
                            if tentar(candidato, tema, ano, preferir_novo):
                                break
                    if faixas[(tema, ano)] < rodada:
                        print(f"FALTA {tema}/{ano}: {faixas[(tema, ano)]}/{rodada}", flush=True)
    finally:
        salvar_csv(triagem_path, CAMPOS_TRIAGEM, triagem)
        paginas_path.write_text(json.dumps({
            "seed": SEED, "meta_por_tema": por_tema, "anos": ANOS,
            "max_autor": MAX_AUTOR, "max_consultas_por_faixa": MAX_CONSULTAS_POR_FAIXA,
            "limiar_semelhanca_5gramas": LIMIAR_SEMELHANCA,
            "min_caracteres": min_caracteres, "max_paginas": max_paginas,
            "paginas_consultadas": paginas,
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    completos = all(faixas[(tema, ano)] == por_tema // 5 for tema in TEMAS for ano in ANOS)
    print(f"TOTAL {len(linhas)}; por tema {dict(Counter(l['tema_coleta'] for l in linhas))}; autores {len(autores)}; completo={completos}", flush=True)
    return 0 if completos else 1
