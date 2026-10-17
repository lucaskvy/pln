"""Amostragem legislativa reproduzível, separada do corpus histórico.

Usa somente a API oficial, requests, pypdf e a biblioteca padrão. A triagem
da ementa é conservadora: os casos ambíguos ficam para revisão humana.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from pypdf import PdfReader

from coletar_pls import (
    PROJECT_ROOT,
    TEMAS,
    api_json,
    avaliar_pdf,
    baixar_pdf,
    caminho_registrado,
    obter_temas,
    sessao_http,
)

SEED = "pln-legislativo-diverso-v1"
MAX_AUTOR = 3
MAX_CONSULTAS_POR_FAIXA = 30
MANIFESTO = PROJECT_ROOT / "curadoria" / "manifesto_candidato.csv"
TRIAGEM = PROJECT_ROOT / "curadoria" / "triagem_candidatos.csv"
RELATORIO = PROJECT_ROOT / "curadoria" / "metodologia_amostra_candidata.md"

# Cada aprovação exige sinais de domínio E de ação específica. As expressões
# são aplicadas à ementa normalizada; não substituem a leitura humana do PDF.
REGRAS = {
    "educacao": {
        "dominio": [r"\beducac\w*", r"\bensin\w*", r"\bescol\w*", r"\bestudant\w*", r"\balun\w*", r"\bprofessor\w*", r"\buniversid\w*"],
        "acao": [r"\bpedagog\w*", r"\bcurricul\w*", r"\baprendiz\w*", r"\balfabetiz\w*", r"\bmatricul\w*", r"\bformac\w*", r"\baula\w*", r"\bprograma\b", r"\bconscientiz\w*", r"\badapt\w*", r"\bavaliac\w*", r"\bacesso\b"],
    },
    "saude": {
        "dominio": [r"\bsaude\b", r"\bsus\b", r"\bhospital\w*", r"\bmedic\w*", r"\bpacient\w*", r"\bdoenc\w*", r"\bsanitari\w*", r"\baliment\w*", r"\bnutric\w*", r"\bimuniz\w*"],
        "acao": [r"\bprevenc\w*", r"\batendiment\w*", r"\bdiagnos\w*", r"\btratament\w*", r"\bvacin\w*", r"\bassistenc\w*", r"\bcobertura\b", r"\bvigilancia\b", r"\brotul\w*", r"\bseguranca alimentar\b", r"\bacesso\b", r"\binclus\w*", r"\bimplement\w*"],
    },
    "meio_ambiente": {
        "dominio": [r"\bambient\w*", r"\bclim\w*", r"\bbiodivers\w*", r"\bconservac\w*", r"\bflorest\w*", r"\becossistem\w*", r"\bresidu\w*", r"\benergia renov\w*", r"\bsolar\b", r"\beolica\b", r"\bemiss\w*", r"\bdesmat\w*", r"\bsustentab\w*", r"\brecurso\w* natur\w*"],
        "acao": [r"\bprotec\w*", r"\bpreserv\w*", r"\breduc\w*", r"\brecuper\w*", r"\bgestao\b", r"\bincentiv\w*", r"\bpolitica\b", r"\blicenc\w*", r"\bmanejo\b", r"\bcombate\b", r"\bprioriz\w*"],
    },
    "seguranca": {
        "dominio": [r"\bseguranca publica\b", r"\bpolici\w*", r"\bcriminal\w*", r"\bcrime\w*", r"\bviolenc\w*", r"\btrafic\w*", r"\barmament\w*", r"\barmas?\b", r"\bpenitenci\w*", r"\bpris\w*", r"\bhomicid\w*", r"\broub\w*", r"\bfeminicid\w*", r"\bcorridas ilegais\b", r"\brachas?\b"],
        "acao": [r"\bprevenc\w*", r"\bcombat\w*", r"\brepress\w*", r"\binvestig\w*", r"\bpoliciament\w*", r"\bdenunc\w*", r"\bfiscaliz\w*", r"\bpatrulh\w*", r"\bpena\b", r"\bpunic\w*", r"\bprotec\w*"],
    },
}

CAMPOS_MANIFESTO = [
    "id", "tema_coleta", "tema_oficial", "proposicao", "ano", "data_apresentacao",
    "primeiro_autor", "primeiro_autor_id", "primeiro_autor_uri", "ementa",
    "temas_oficiais", "status_tema", "justificativa_tema", "url_pdf", "paginas",
    "caracteres", "tamanho_bytes", "sha256", "arquivo", "pagina_origem", "seed",
    "limite_autor_excedido",
]
CAMPOS_TRIAGEM = [
    "id", "tema_coleta", "ano", "pagina_origem", "proposicao", "ementa",
    "status_tema", "justificativa_tema", "status_coleta", "primeiro_autor",
]


def normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", (texto or "").lower())
    return "".join(c for c in texto if not unicodedata.combining(c))


def classificar_ementa(tema: str, ementa: str) -> tuple[str, str]:
    texto = normalizar(ementa)
    if len(texto.split()) < 10:
        return "revisao_necessaria", "Ementa curta: contexto insuficiente"

    def sinais(chave: str) -> tuple[list[str], list[str]]:
        regra = REGRAS[chave]
        return (
            [m.group(0) for p in regra["dominio"] if (m := re.search(p, texto))],
            [m.group(0) for p in regra["acao"] if (m := re.search(p, texto))],
        )

    dominio, acao = sinais(tema)
    if not dominio:
        return "fora_do_escopo", "Sem sinal específico do domínio na ementa"
    if not acao:
        return "revisao_necessaria", f"Domínio: {', '.join(dominio[:3])}; falta ação específica"
    concorrentes = [chave for chave in REGRAS if chave != tema and all(sinais(chave))]
    if concorrentes:
        return "revisao_necessaria", (
            f"Domínio: {', '.join(dominio[:3])}; ação: {', '.join(acao[:3])}; "
            f"também compatível com {', '.join(concorrentes)}"
        )
    return "aprovada", f"Domínio: {', '.join(dominio[:3])}; ação: {', '.join(acao[:3])}"


def salvar_csv(caminho: Path, campos: list[str], linhas: list[dict]) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_suffix(caminho.suffix + ".tmp")
    with temporario.open("w", newline="", encoding="utf-8") as arquivo:
        writer = csv.DictWriter(arquivo, fieldnames=campos, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(linhas)
    temporario.replace(caminho)


def carregar_manifesto() -> list[dict]:
    if not MANIFESTO.exists():
        return []
    with MANIFESTO.open(newline="", encoding="utf-8") as arquivo:
        linhas = list(csv.DictReader(arquivo))
    for linha in linhas:
        caminho = (PROJECT_ROOT / linha["arquivo"]).resolve()
        if not caminho.is_relative_to(PROJECT_ROOT) or not caminho.is_file():
            raise RuntimeError(f"Arquivo ausente ou fora do repositório: {linha['arquivo']}")
        if hashlib.sha256(caminho.read_bytes()).hexdigest() != linha["sha256"]:
            raise RuntimeError(f"SHA-256 divergente: {linha['arquivo']}")
    return linhas


def pagina_final(resposta: dict) -> int:
    for link in resposta.get("links", []):
        if link.get("rel") == "last":
            try:
                return int(parse_qs(urlparse(link["href"]).query)["pagina"][0])
            except (KeyError, ValueError, IndexError):
                break
    return 1


def chave_ordem(tema: str, ano: int, pid: str) -> str:
    return hashlib.sha256(f"{SEED}|{tema}|{ano}|{pid}".encode()).hexdigest()


def buscar_candidatos(sessao, temas: dict, anos: list[int]) -> tuple[dict, list[dict], dict]:
    pools: dict[tuple[str, int], list[dict]] = {}
    triagem: list[dict] = []
    paginas_consultadas: dict[str, list[int]] = {}
    for ano in sorted(anos):
        for tema, (codigo, _) in temas.items():
            params = {"siglaTipo": "PL", "ano": ano, "codTema": codigo,
                      "itens": 100, "ordem": "DESC", "ordenarPor": "id"}
            primeira = api_json(sessao, "/proposicoes", {**params, "pagina": 1})
            ultima = pagina_final(primeira)
            paginas = sorted({1, max(1, (ultima + 1) // 2), ultima})
            paginas_consultadas[f"{tema}/{ano}"] = paginas
            vistos: set[str] = set()
            elegiveis: list[dict] = []
            for pagina in paginas:
                resposta = primeira if pagina == 1 else api_json(sessao, "/proposicoes", {**params, "pagina": pagina})
                for item in resposta.get("dados", []):
                    pid = str(item.get("id") or "")
                    if not pid or pid in vistos:
                        continue
                    vistos.add(pid)
                    ementa = (item.get("ementa") or "").replace("\n", " ").strip()
                    if item.get("ano") != ano or not str(item.get("dataApresentacao") or "").startswith(f"{ano}-"):
                        status, razao = "metadados_inconsistentes", "Ano da proposição e data de apresentação divergentes"
                    else:
                        status, razao = classificar_ementa(tema, ementa)
                    linha = {"id": pid, "tema_coleta": tema, "ano": ano, "pagina_origem": pagina,
                             "proposicao": f"PL {item.get('numero', '?')}/{ano}", "ementa": ementa,
                             "status_tema": status, "justificativa_tema": razao,
                             "status_coleta": "nao_consultado", "primeiro_autor": ""}
                    triagem.append(linha)
                    if status == "aprovada":
                        elegiveis.append({"item": item, "triagem": linha})
            elegiveis.sort(key=lambda x: chave_ordem(tema, ano, str(x["item"]["id"])))
            pools[(tema, ano)] = elegiveis
            print(f"{tema}/{ano}: páginas {paginas}, {len(vistos)} IDs, {len(elegiveis)} ementas aprovadas", flush=True)
    return pools, triagem, paginas_consultadas


def primeiro_autor(sessao, pid: str) -> tuple[str, str, str, str]:
    autores = api_json(sessao, f"/proposicoes/{pid}/autores").get("dados", [])
    if not autores:
        return "", "", "", ""
    autores.sort(key=lambda a: (int(a.get("ordemAssinatura") or 999999), -int(a.get("proponente") or 0)))
    autor = autores[0]
    nome = str(autor.get("nome") or "").strip()
    uri = str(autor.get("uri") or "").strip()
    identificador = uri.rstrip("/").rsplit("/", 1)[-1] if uri else ""
    if not identificador.isdigit():
        identificador = ""
    chave = f"id:{identificador}" if identificador else f"nome:{normalizar(nome)}"
    return nome, identificador, uri, chave if nome else ""


def validar_texto_pdf(conteudo: bytes, ano: int, min_caracteres: int, max_paginas: int) -> tuple[int, int]:
    paginas, caracteres = avaliar_pdf(conteudo, min_caracteres, max_paginas)
    if b"%%EOF" not in conteudo[-2048:]:
        raise ValueError("PDF sem marcador final %%EOF")
    leitor = PdfReader(io.BytesIO(conteudo), strict=True)
    if leitor.is_encrypted:
        raise ValueError("PDF criptografado")
    texto = re.sub(r"\s+", " ", " ".join(p.extract_text() or "" for p in leitor.pages)).strip()
    inicio = normalizar(texto[:900])
    if not re.search(r"\bprojeto\s+de\s+lei\b", inicio) or not re.search(rf"\bde\s+{ano}\b|/{ano}\b", inicio):
        raise ValueError("Cabeçalho do PDF não confirma tipo e ano da proposição")
    palavras = re.findall(r"\b[a-z]+\b", normalizar(texto))
    funcionais = {"de", "da", "do", "das", "dos", "e", "a", "o", "as", "os", "para", "que", "em", "por", "com", "sobre", "lei", "art", "fica"}
    if not palavras or sum(p in funcionais for p in palavras) / len(palavras) < 0.15:
        raise ValueError("Texto não passou na triagem de português")
    return paginas, caracteres


def executar_amostra(por_tema: int, anos: list[int], saida: Path, max_paginas: int, min_caracteres: int) -> int:
    if por_tema > 5:
        raise ValueError("O modo de amostra diversa está limitado a 5 PDFs por tema nesta etapa")
    if sorted(set(anos)) != list(range(2021, 2026)):
        raise ValueError("O modo de amostra diversa exige os anos de 2021 a 2025")
    saida = (PROJECT_ROOT / saida).resolve()
    if not saida.is_relative_to(PROJECT_ROOT):
        raise ValueError("A pasta de saída precisa estar dentro do repositório")
    linhas = carregar_manifesto()
    contagem = Counter(l["tema_coleta"] for l in linhas)
    if all(contagem[tema] >= por_tema for tema in TEMAS):
        print(f"Amostra candidata já completa: {len(linhas)} PDFs; nenhum arquivo alterado")
        return 0

    historico_path = PROJECT_ROOT / "curadoria" / "manifesto.csv"
    with historico_path.open(newline="", encoding="utf-8") as arquivo:
        historico = list(csv.DictReader(arquivo))
    ids_usados = {l["id"] for l in historico + linhas}
    hashes_usados = {l["sha256"] for l in historico + linhas}
    autores_contagem = Counter((f"id:{l['primeiro_autor_id']}" if l.get("primeiro_autor_id") else f"nome:{normalizar(l.get('primeiro_autor', ''))}") for l in linhas)
    sessao = sessao_http()
    temas = obter_temas(sessao)
    pools, triagem, paginas_consultadas = buscar_candidatos(sessao, temas, anos)
    cache_autores: dict[str, tuple[str, str, str, str]] = {}
    falhas: set[str] = set()

    def tentar(candidato: dict, tema: str, ano: int, permitir_repetido: bool = False, permitir_excesso: bool = False) -> bool:
        item, registro = candidato["item"], candidato["triagem"]
        pid = str(item["id"])
        if pid in ids_usados or pid in falhas:
            return False
        try:
            if pid not in cache_autores:
                cache_autores[pid] = primeiro_autor(sessao, pid)
            nome_autor, autor_id, autor_uri, chave_autor = cache_autores[pid]
            registro["primeiro_autor"] = nome_autor
            if not chave_autor:
                registro["status_coleta"] = "autor_nao_informado"
                return False
            if not permitir_repetido and autores_contagem[chave_autor]:
                registro["status_coleta"] = "autor_ja_representado"
                return False
            if not permitir_excesso and autores_contagem[chave_autor] >= MAX_AUTOR:
                registro["status_coleta"] = "limite_autor"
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
                return False
            temas_oficiais = api_json(sessao, f"/proposicoes/{pid}/temas").get("dados", [])
            if int(temas[tema][0]) not in {int(t["codTema"]) for t in temas_oficiais}:
                raise ValueError("Tema consultado ausente da classificação oficial detalhada")
            url = detalhe.get("urlInteiroTeor") or item.get("urlInteiroTeor")
            pdf = baixar_pdf(sessao, url, 10 * 1024 * 1024)
            sha = hashlib.sha256(pdf).hexdigest()
            if sha in hashes_usados:
                registro["status_coleta"] = "sha256_duplicado"
                return False
            paginas, caracteres = validar_texto_pdf(pdf, ano, min_caracteres, max_paginas)
            numero = detalhe.get("numero") or item.get("numero")
            pasta = saida / tema
            pasta.mkdir(parents=True, exist_ok=True)
            destino = pasta / f"PL_{numero}_{ano}_{pid}.pdf"
            if destino.exists():
                raise ValueError("Arquivo candidato já existe sem registro no manifesto")
            destino.write_bytes(pdf)
            linha = {
                "id": pid, "tema_coleta": tema, "tema_oficial": temas[tema][1],
                "proposicao": f"PL {numero}/{ano}", "ano": ano,
                "data_apresentacao": apresentacao, "primeiro_autor": nome_autor,
                "primeiro_autor_id": autor_id, "primeiro_autor_uri": autor_uri,
                "ementa": ementa, "temas_oficiais": json.dumps(temas_oficiais, ensure_ascii=False, sort_keys=True),
                "status_tema": status, "justificativa_tema": justificativa,
                "url_pdf": url, "paginas": paginas, "caracteres": caracteres,
                "tamanho_bytes": len(pdf), "sha256": sha, "arquivo": caminho_registrado(destino),
                "pagina_origem": registro["pagina_origem"], "seed": SEED,
                "limite_autor_excedido": "sim" if autores_contagem[chave_autor] >= MAX_AUTOR else "nao",
            }
            linhas.append(linha)
            ids_usados.add(pid)
            hashes_usados.add(sha)
            autores_contagem[chave_autor] += 1
            contagem[tema] += 1
            salvar_csv(MANIFESTO, CAMPOS_MANIFESTO, linhas)
            registro["status_coleta"] = "selecionado"
            print(f"SELECIONADO {tema}/{ano}: {linha['proposicao']} — {nome_autor}", flush=True)
            return True
        except Exception as erro:
            falhas.add(pid)
            registro["status_coleta"] = f"erro: {str(erro)[:120]}"
            return False

    # Um documento por ano e tema, preferindo primeiro autor ainda ausente.
    for ano in sorted(anos):
        for tema in TEMAS:
            if contagem[tema] >= por_tema:
                continue
            grupo = pools[(tema, ano)]
            for candidato in grupo[:MAX_CONSULTAS_POR_FAIXA]:
                if tentar(candidato, tema, ano):
                    break
            else:
                for candidato in grupo[:MAX_CONSULTAS_POR_FAIXA]:
                    if tentar(candidato, tema, ano, permitir_repetido=True):
                        break

    # Completa lacunas sem forçar a distribuição anual, mantendo o teto de autor.
    for tema in TEMAS:
        if contagem[tema] >= por_tema:
            continue
        grupo = [c for ano in sorted(anos) for c in pools[(tema, ano)]]
        grupo.sort(key=lambda c: chave_ordem(tema, int(c["triagem"]["ano"]), str(c["item"]["id"])))
        for candidato in grupo:
            if contagem[tema] >= por_tema:
                break
            tentar(candidato, tema, int(candidato["triagem"]["ano"]), permitir_repetido=True)

    # Autor acima do teto é último recurso, e fica explicitamente sinalizado.
    for tema in TEMAS:
        if contagem[tema] >= por_tema:
            continue
        for ano in sorted(anos):
            for candidato in pools[(tema, ano)]:
                if contagem[tema] >= por_tema:
                    break
                tentar(candidato, tema, ano, permitir_repetido=True, permitir_excesso=True)

    salvar_csv(TRIAGEM, CAMPOS_TRIAGEM, triagem)
    status_counts = Counter(l["status_tema"] for l in triagem)
    texto = [
        "# Metodologia da amostra candidata", "",
        f"- Seed de ordenação: `{SEED}`; meta: {por_tema} PDFs por tema.",
        f"- Anos: {', '.join(map(str, sorted(anos)))}. Em cada ano/tema, páginas 1, central e final do resultado por ID decrescente; IDs dessas páginas ordenados por SHA-256 da seed, tema, ano e ID.",
        "- Primeira passagem: um PDF por ano/tema e preferência por primeiro autor ainda não representado; segunda passagem completa lacunas sob teto de três PDFs por autor; excesso só no último recurso e fica marcado.",
        "- A classificação oficial filtra candidatos. A ementa precisa conter sinais distintos de domínio e ação; concorrência entre temas ou contexto insuficiente recebe `revisao_necessaria`.",
        "- PDFs exigem cabeçalho coerente, leitura estrita, texto extraível, indicador de português, tamanho e páginas dentro dos limites. IDs e SHA-256 são únicos também em relação à amostra histórica.",
        "- A triagem por ementa é conservadora e não substitui revisão humana integral. A API pode mudar; o manifesto fixa IDs, página de origem, seed, URLs e hashes, enquanto este relatório registra todas as páginas consultadas.",
        "", "## Páginas consultadas", "",
    ]
    texto += [f"- {chave}: {', '.join(map(str, paginas))}" for chave, paginas in paginas_consultadas.items()]
    texto += ["", "## Resultado", "", f"- Total: {len(linhas)} PDFs.",
              f"- Distribuição: {dict(contagem)}.",
              f"- Primeiros autores distintos: {len(autores_contagem)}; maior concentração: {max(autores_contagem.values(), default=0)}.",
              f"- Triagem de ementas: {dict(status_counts)}.",
              f"- Casos de revisão: consultar `{TRIAGEM.name}` (status `revisao_necessaria`).",
              "", "## Documentos selecionados", ""]
    texto += [f"- {l['tema_coleta']}: {l['proposicao']} ({l['ano']}), {l['primeiro_autor']}; {l['justificativa_tema']}" for l in linhas]
    RELATORIO.write_text("\n".join(texto) + "\n", encoding="utf-8")
    print(f"TOTAL {len(linhas)}; por tema {dict(contagem)}; autores distintos {len(autores_contagem)}", flush=True)
    return 0 if all(contagem[tema] >= por_tema for tema in TEMAS) else 1
