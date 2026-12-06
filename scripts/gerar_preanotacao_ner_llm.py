#!/usr/bin/env python3
"""Gera a PRÉ-ANOTAÇÃO por LLM dos 48 chunks do golden set de NER.

ATENÇÃO: isto NÃO é anotação humana nem referência (gold). As menções abaixo
foram propostas por um LLM (Claude) lendo cada chunk inteiro, seguindo
curadoria/guia_anotacao_ner.md, e ainda precisam de revisão e adjudicação
humanas. Nenhum chunk sai como "concluido": o estado é "em_anotacao" ou, quando
há dúvida registrada em notes, "revisao_necessaria".

Os arquivos congelados curadoria/ner_gold_<divisão>.json NÃO são alterados.
A saída vai para curadoria/preanotacao_ner_llm/. Os offsets são calculados por
código: cada menção é procurada no texto do chunk, na ordem em que aparece,
e o script confere text[start:end] == menção. Espaços na menção casam com
qualquer sequência de espaços/quebras do payload, que é preservado.

Não roda BERTimbau, GLiNER nem calcula métricas.
Uso: .venv/bin/python scripts/gerar_preanotacao_ner_llm.py
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "curadoria" / "preanotacao_ner_llm"

T = {
    "P": "PESSOA", "O": "ORGANIZACAO", "G": "ORGAO_PUBLICO", "L": "LOCALIDADE",
    "PR": "PROGRAMA_PUBLICO", "F": "FUNDO_PUBLICO", "N": "NORMA_JURIDICA",
    "PL": "PROPOSICAO_LEGISLATIVA", "S": "SISTEMA_PUBLICO", "E": "EXAME_PUBLICO",
    "I": "INICIATIVA_PUBLICA", "INF": "PROJETO_INFRAESTRUTURA",
}
Z = {"c": "corpo", "h": "cabecalho", "r": "rodape", "a": "assinatura"}

PROVENIENCIA = ("PRÉ-ANOTAÇÃO POR LLM (Claude), NÃO REVISADA POR HUMANO; não usar como "
                "referência antes de revisão e adjudicação humanas.")

# Notas usadas em vários chunks.
PREFIXO = ("Nome parlamentar com prefixo ({}) incluído no span de PESSOA por ser o nome "
           "registrado; a regra 3 manda omitir títulos — adjudicar o limite.")
INTERNACIONAL = ("{} é organismo internacional: a taxonomia não tem tipo próprio; proposto "
                 "ORGANIZACAO — adjudicar (alternativa: ORGAO_PUBLICO).")

# Cada menção: (texto, tipo, zona[, opções]). Opções: "nb" = sem checar fronteira de
# palavra (texto colado a outra palavra no PDF); "re" = o texto já é uma regex.
# A ordem é a ordem de aparição no chunk; repetições são listadas uma a uma.
SPEC: dict[str, tuple[list, list[str]]] = {
    # ---------------- desenvolvimento ----------------
    "DEV-01": ([], [
        "CEFFAs / Centros Familiares de Formação por Alternância e as redes CFRs, EFAs e ECORs "
        "não anotados: designam tipos de instituição, não uma entidade única (regra 7 cita "
        "CEFFAs como caso de dúvida) — adjudicar.",
    ]),
    "DEV-02": ([
        ("Lei nº 9.394", "N", "c"),
        ("Amom Mandel", "P", "a"),
        ("PL n.268/2023", "PL", "r"),
    ], []),
    "DEV-03": ([
        ("CÂMARA DOS DEPUTADOS", "G", "h"),
        ("ADRIANA VENTURA", "P", "h"),
        ("NOVO", "O", "h"),
        ("SP", "L", "h"),
        ("Programa Pé de Meia", "PR", "c"),
        ("Lei nº 14.818", "N", "c"),
        ("Brasil", "L", "c"),
    ], []),
    "DEV-04": ([
        ("Luciano Ducci", "P", "h"),
        ("Organização Mundial de Saúde", "O", "c"),
        ("Congresso Nacional", "G", "c"),
        ("Organização Mundial de Saúde", "O", "c"),
        ("OMS", "O", "c"),
    ], [INTERNACIONAL.format("Organização Mundial de Saúde/OMS")]),
    "DEV-05": ([
        ("Lei nº 6.259", "N", "c"),
        ("Programa Nacional de Imunizações", "PR", "c"),
        ("Lei nº 6.259 /75", "N", "c"),
        ("Programa N acional de Imunização", "PR", "c"),
        ("SUS", "S", "c"),
        ("Dr. Allan Garcês", "P", "a"),
    ], [
        "\"Lei nº 6.259 /75\": o sufixo /75 foi incluído como parte da citação — adjudicar.",
        PREFIXO.format("Dr."),
    ]),
    "DEV-06": ([
        ("Programa Nacional de Saúde e Bem-Estar da Atleta Mulher", "PR", "c"),
        ("Ministérios da Saúde", "G", "c"),
        ("Ministério do Esporte", "G", "c"),
    ], [
        "\"Ministérios da Saúde\" está no plural no texto; anotado como o órgão Ministério da Saúde — adjudicar.",
    ]),
    "DEV-07": ([
        ("Darci de Matos", "P", "a"),
    ], []),
    "DEV-08": ([
        ("Senado Federal", "G", "c"),
        ("Câmara dos Deputados", "G", "c"),
    ], [
        "\"República\" (alto interesse da República) não anotada: referente genérico ao Estado, "
        "como o caso União da regra 7 — adjudicar.",
    ]),
    "DEV-09": ([
        ("CÂMARA DOS DEPUTADOS", "G", "h"),
        ("Raimundo Costa", "P", "h"),
        ("Congresso Nacional", "G", "c"),
        ("Raimundo Costa", "P", "r"),
        ("Câmara dos Deputados", "G", "r"),
    ], []),
    "DEV-10": ([
        ("Policial Katia Sastre", "P", "h"),
        ("Lei nº 8.072", "N", "c"),
        ("Lei dos Crimes Hediondos", "N", "c"),
        ("CONGRESSO NACIONAL", "G", "c"),
        ("Lei nº 8.072", "N", "c"),
        ("Lei dos Crimes Hediondos", "N", "c"),
        ("Lei nº 8.072", "N", "c"),
        ("Lei dos Crimes Hediondos", "N", "c"),
    ], [
        PREFIXO.format("Policial"),
        "Número da lei e nome entre parênteses anotados como duas menções de NORMA_JURIDICA.",
    ]),
    "DEV-11": ([
        ("Delegada Ione", "P", "h"),
        ("Protocolo Mulher Segura", "I", "c"),
        ("Congresso Nacional", "G", "c"),
        ("Protocolo Mulher Segura", "I", "c"),
    ], [
        PREFIXO.format("Delegada"),
        "\"Protocolo Mulher Segura\": protocolo nomeado criado pelo PL; proposto INICIATIVA_PUBLICA "
        "(alternativa: PROGRAMA_PUBLICO) — adjudicar.",
    ]),
    "DEV-12": ([
        ("PL n.4053/2025", "PL", "r", "nb"),
        ("Amanda Gentil", "P", "a", "nb"),
    ], []),
    "DEV-13": ([
        ("Constituição Federal", "N", "c"),
        ("Lei nº 11.494", "N", "c"),
        ("Fundo de Manutenção e Desenvolvimento da Educação Básica e de Valorização dos "
         "Profissionais da Educação", "F", "c"),
        ("FUNDEB", "F", "c"),
    ], [
        "\"CEFFAs\" não anotado (tipo de instituição; caso de dúvida da regra 7) — adjudicar.",
        "Nome por extenso do fundo e a sigla FUNDEB anotados como duas menções.",
    ]),
    "DEV-14": ([
        ("base nacional comum curricular", "N", "c"),
    ], [
        "\"base nacional comum curricular\" (BNCC, em minúsculas) proposta como NORMA_JURIDICA; "
        "pode ser lida como menção genérica — adjudicar o tipo e se deve ser anotada.",
        "\"comissão de valores mobiliários\" não anotada: aparece como tema de ensino em minúsculas, "
        "não como o órgão CVM — adjudicar.",
    ]),
    "DEV-15": ([
        ("Adriana Ventura", "P", "h"),
        ("Lei nº 14.818", "N", "c"),
        ("Adriana Ventura", "P", "a"),
        ("NOVO", "O", "a"),
        ("SP", "L", "a"),
        ("Ricardo Salles", "P", "a"),
        ("NOVO", "O", "a"),
        ("SP", "L", "a"),
        ("CÂMARA DOS DEPUTADOS", "G", "a"),
        ("Adriana Ventura", "P", "a"),
        ("PL n.163/2025", "PL", "r", "nb"),
    ], [
        "\"Infoleg - Autenticador\" não anotado: sistema informático da Câmara; a taxonomia "
        "SISTEMA_PUBLICO parece voltada a sistemas de política pública (ex.: SUS) — adjudicar.",
    ]),
    "DEV-16": ([
        ("Brasil", "L", "c"),
    ], []),
    "DEV-17": ([
        ("Organização Mundial da Saúde", "O", "c"),
        ("OMS", "O", "c"),
        ("Sociedade Brasileira de Imunização", "O", "c"),
        ("SBIM", "O", "c"),
        ("Brasil", "L", "c"),
    ], [INTERNACIONAL.format("Organização Mundial da Saúde/OMS")]),
    "DEV-18": ([
        ("Programa Nacional de Saúde e Bem-Estar da Atleta Mulher", "PR", "c"),
    ], []),
    "DEV-19": ([], ["Nenhuma entidade nomeada encontrada na leitura."]),
    "DEV-20": ([
        ("Ferrogrão", "INF", "c"),
        ("Rebio União", "L", "c"),
        ("Ferrogrão", "INF", "c"),
    ], [
        "\"Parque.\" no início é anafórico (nome do parque fica fora do chunk); não anotado.",
        "\"Aproveitamentos Hidrelétricos\" no fim está cortado pelo limite do chunk e não identifica "
        "o empreendimento; não anotado — adjudicar.",
    ]),
    "DEV-21": ([], ["Nenhuma entidade nomeada encontrada na leitura (\"órgão ambiental\" é genérico)."]),
    "DEV-22": ([
        ("Câmara dos Deputados", "G", "r"),
        ("Praça dos Três Poderes", "L", "r"),
        ("Brasília", "L", "r"),
        ("DF", "L", "r"),
        ("CÂMARA DOS DEPUTADOS", "G", "h", "nb"),
        ("POLICAL KATIA SASTRE", "P", "h"),
        ("PL", "O", "h"),
        ("SP", "L", "h"),
        ("Policial Katia Sastre", "P", "a"),
        ("PL n.1352/2021", "PL", "r", "nb"),
    ], [
        PREFIXO.format("Policial"),
        "\"POLICAL\" (sic) preservado como no PDF. \"PL\" em \"PL/SP\" anotado como partido (ORGANIZACAO).",
        "O cabeçalho da página seguinte aparece colado ao e-mail do rodapé; zona cabecalho.",
    ]),
    "DEV-23": ([
        ("Delegada Ione", "P", "a"),
        ("Avante", "O", "a"),
        ("MG", "L", "a"),
        ("Delegada Ione", "P", "a"),
    ], [
        PREFIXO.format("Delegada"),
        "\"Estado\" (por parte do Estado) não anotado: referente genérico, como o caso União da regra 7.",
    ]),
    "DEV-24": ([
        ("Ministérios da Justiça e Segurança Pública", "G", "c"),
    ], [
        "\"Ministérios da Justiça e Segurança Pública, do Turismo, da Cultura e dos Direitos Humanos\": "
        "coordenação elíptica; só o primeiro nome está completo e foi anotado. Turismo, Cultura e "
        "Direitos Humanos ficaram sem span — adjudicar.",
        "\"Poder Executivo\" não anotado (referente institucional genérico) — adjudicar.",
    ]),
    # ---------------- avaliação final ----------------
    "FINAL-01": ([], [
        "\"Dívida Ativa da União (DAU)\" não anotada: cadastro de créditos sem tipo correspondente na "
        "taxonomia — adjudicar.",
        "\"Censo da Educação Superior\" não anotado: levantamento estatístico; EXAME_PUBLICO seria a "
        "aproximação mais próxima — adjudicar. \"IES\" é classe genérica.",
    ]),
    "FINAL-02": ([
        ("Câmara dos Deputados", "G", "h"),
        ("Jadyel Alencar", "P", "h"),
        ("INEP", "G", "c"),
        ("Enem", "E", "c"),
    ], [
        "\"Poder Executivo\" não anotado (referente institucional genérico) — adjudicar.",
    ]),
    "FINAL-03": ([
        ("CÂMARA DOS DEPUTADOS", "G", "h"),
        ("Delegada Adriana Accorsi", "P", "h"),
        ("PT", "O", "h"),
        ("GO", "L", "h"),
        ("Delegada Adriana Accorsi", "P", "h"),
        ("Congresso Nacional", "G", "c"),
    ], [
        PREFIXO.format("Delegada"),
        "\"PROJETO DE LEI Nº XX\" não tem número real; não anotado.",
        "Filme \"Ainda Estou Aqui\" não anotado: obra audiovisual fora da taxonomia.",
    ]),
    "FINAL-04": ([
        ("CÉLIO SILVEIRA", "P", "h"),
        ("Sis tema Único de Saúde", "S", "c"),
        ("Congresso Nacional", "G", "c"),
        ("Sis tema Único de Saúde", "S", "c"),
        ("Siste ma Único de Saúde", "S", "c"),
        ("Organização M undial da Saúde", "O", "c"),
    ], [
        "Erros de extração (\"Sis tema\", \"Siste ma\", \"M undial\") preservados nos spans.",
        INTERNACIONAL.format("Organização Mundial da Saúde"),
    ]),
    "FINAL-05": ([
        ("CÂMARA DOS DEPUTADOS", "G", "h"),
        ("Ana Paula Lima", "P", "h"),
        ("PT", "O", "h"),
        ("SC", "L", "h"),
        ("ANA PAULA LIMA", "P", "h"),
        ("Decreto-Lei nº 2.848", "N", "c"),
        ("Código Penal", "N", "c"),
        ("Ministério da Saúde", "G", "c"),
        ("Congresso Nacional", "G", "c"),
        ("Decreto-Lei nº 2.848", "N", "c"),
        ("Código Penal", "N", "c"),
        ("Ministério da Saúde", "G", "c"),
        ("Decreto-Lei nº 2.848", "N", "c"),
        ("Código Penal", "N", "c"),
        ("Ministério da Saúde", "G", "c"),
    ], ["Número do decreto-lei e \"Código Penal\" entre parênteses anotados como duas menções."]),
    "FINAL-06": ([
        ("Mersinho Lucena", "P", "a", "nb"),
        ("PL n.354/2025", "PL", "r", "nb"),
    ], []),
    "FINAL-07": ([
        ("Constituição Federal", "N", "c"),
        ("Lei nº 9.795", "N", "c"),
        ("Lei nº 9.795", "N", "c"),
    ], []),
    "FINAL-08": ([
        ("C Â M A R A D O S D E P U T A D O S", "G", "h"),
        ("EVAIR VIEIRA DE MELO", "P", "h"),
        ("Política Nacional de Conservação do pau-brasil", "PR", "c"),
        ("PNCPB", "PR", "c"),
        ("Congresso Nacional", "G", "c"),
        ("Lei nº 12.651", "N", "c"),
    ], [
        "\"Política Nacional de Conservação do pau-brasil (PNCPB)\": política pública nomeada; a "
        "taxonomia não tem tipo para política, proposto PROGRAMA_PUBLICO — adjudicar.",
        "Cabeçalho com letras espaçadas preservado como no PDF.",
    ]),
    "FINAL-09": ([
        ("Lei nº 6.938", "N", "c"),
        ("Política Nacional do Meio Ambiente", "N", "c"),
        ("Política Nacional do Meio Ambiente", "PR", "c"),
        ("Lei da Reciprocidade Ambiental", "N", "c"),
    ], [
        "\"Política Nacional do Meio Ambiente\" entre parênteses após a Lei nº 6.938 foi tratada como "
        "nome da lei (NORMA_JURIDICA); no art. 14-A refere-se à política em si e foi proposta como "
        "PROGRAMA_PUBLICO — adjudicar os dois tipos.",
        "\"Lei nº   /2025\" sem número não anotada.",
    ]),
    "FINAL-10": ([
        ("Lei nº 13.709", "N", "c"),
        ("Abou Anni", "P", "a"),
        ("PL n.490/2022", "PL", "r", "nb"),
    ], []),
    "FINAL-11": ([
        ("Distrito Federal", "L", "c"),
    ], [
        "\"Distrito Federal\" aparece como ente federativo em \"Estados, Distrito Federal e Municípios\"; "
        "proposto LOCALIDADE (unidade federativa). Estados e Municípios são genéricos — adjudicar.",
    ]),
    "FINAL-12": ([
        ("ANDREIA SIQUEIRA", "P", "h"),
        ("Lei nº 14.811", "N", "c"),
        ("Congresso Nacional", "G", "c"),
        ("Lei nº 14.811", "N", "c"),
    ], []),
    "FINAL-13": ([
        ("PROIES", "PR", "c"),
    ], [
        "\"Educação\" na primeira linha é o fim de um nome cortado pelo limite do chunk; não anotado.",
        "\"União\" (créditos tributários da União) não anotada: caso de dúvida da regra 7 — adjudicar.",
    ]),
    "FINAL-14": ([
        ("Câmara dos Deputados", "G", "h"),
        ("Jadyel Alencar", "P", "h"),
        ("Convenção sobre os Direitos das Pessoas com Deficiência", "N", "c"),
        ("ONU", "O", "c"),
        ("Enem", "E", "c"),
        ("JADYEL ALENCAR", "P", "a"),
        ("REPUBLICANOS", "O", "a"),
        ("PI", "L", "a"),
        ("Câmara dos Deputados", "G", "r"),
        ("Brasília", "L", "r"),
        ("DF", "L", "r"),
    ], [INTERNACIONAL.format("ONU")]),
    "FINAL-15": ([
        ("Base Nacional Comum Curricular", "N", "c"),
        ("BNCC", "N", "c"),
    ], [
        "BNCC: documento normativo da educação básica; proposto NORMA_JURIDICA — adjudicar o tipo.",
    ]),
    "FINAL-16": ([
        ("CÉLIO SILVEIRA", "P", "a"),
        ("Célio Silveira", "P", "a"),
    ], ["URLs e títulos de matérias nas notas de rodapé não anotados."]),
    "FINAL-17": ([], ["Nenhuma entidade nomeada encontrada na leitura (\"sistema pátrio de imunização\" é genérico)."]),
    "FINAL-18": ([
        ("MERSINHO LUCENA", "P", "a"),
        ("PP", "O", "a"),
        ("PB", "L", "a"),
        ("Mersinho Lucena", "P", "a", "nb"),
        ("PL n.354/2025", "PL", "r", "nb"),
    ], ["\"sistema público de saúde\" em minúsculas tratado como descrição genérica, não como SUS."]),
    "FINAL-19": ([
        ("Constituição Federal", "N", "c"),
        ("Sargento Alexandre", "P", "a"),
        ("PL n.2322/2022", "PL", "r"),
    ], [
        PREFIXO.format("Sargento"),
        "\"de 1988\" deixado fora do span de Constituição Federal (data, regra 3).",
    ]),
    "FINAL-20": ([
        ("CITES", "N", "c"),
        ("Convenção sobre o Comércio Internacional das Espécies da Fauna e Flora Selvagens Ameaçadas de",
         "N", "c"),
    ], [
        "O nome por extenso da CITES está cortado pelo limite do chunk (termina em \"Ameaçadas de\"); "
        "anotado o trecho presente — adjudicar se o span truncado deve ficar.",
    ]),
    "FINAL-21": ([
        ("Constituição", "N", "c"),
        ("Amazônia", "L", "c"),
        ("Congresso Nacional", "G", "c"),
        ("PL n.3313/2025", "PL", "r", "nb"),
        ("Delegado Caveira", "P", "a", "nb"),
    ], [
        "\"Constituição\" sem \"Federal\" anotada como NORMA_JURIDICA (refere-se à Constituição Federal) — adjudicar.",
        "\"Poder Legislativo\" não anotado (referente institucional genérico) — adjudicar.",
        PREFIXO.format("Delegado"),
    ]),
    "FINAL-22": ([
        ("ABOU ANNI", "P", "a"),
        ("União Brasil", "O", "a"),
        ("SP", "L", "a"),
        ("Abou Anni", "P", "a"),
        ("PL n.490/2022", "PL", "r", "nb"),
    ], ["URLs nas notas de rodapé não anotadas."]),
    "FINAL-23": ([
        (r"Conselho\s+Nacional\s+de\s+Justic\s*̧a", "G", "c", "re"),
        ("Alberto Fraga", "P", "a", "nb"),
    ], [
        "\"Justic ̧a\" com cedilha combinante separada, preservada como no PDF.",
        "\"União\" (inteligência estatal da União) não anotada: caso de dúvida da regra 7 — adjudicar.",
    ]),
    "FINAL-24": ([
        ("PL n.3863/2025", "PL", "r", "nb"),
        ("Andreia Siqueira", "P", "a", "nb"),
    ], []),
}

def pattern(mention: str, options: tuple) -> str:
    if "re" in options:
        body = mention
    else:
        body = r"\s+".join(re.escape(part) for part in mention.split(" "))
    if "nb" in options:
        return body
    return rf"(?<!\w){body}(?!\w)"


def annotate(record: dict) -> dict:
    mentions, notes = SPEC[record["annotation_id"]]
    text = record["text"]
    cursor = 0
    entities = []
    for mention in mentions:
        surface, kind, zone, *options = mention
        match = re.compile(pattern(surface, tuple(options))).search(text, cursor)
        if not match:
            raise ValueError(f"{record['annotation_id']}: menção não encontrada após {cursor}: {surface!r}")
        start, end = match.span()
        entities.append({"start": start, "end": end, "text": text[start:end],
                         "type": T[kind], "zone": Z[zone]})
        cursor = end
    for entity in entities:
        assert text[entity["start"]:entity["end"]] == entity["text"]
    # Dúvida registrada ("adjudicar") -> revisao_necessaria; nunca "concluido".
    has_doubt = any("adjudicar" in note for note in notes)
    out = dict(record)
    out["entities"] = entities
    out["annotation_status"] = "revisao_necessaria" if has_doubt else "em_anotacao"
    out["notes"] = " ".join([PROVENIENCIA, *notes])
    return out


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    seen = set()
    for split in ("desenvolvimento", "avaliacao_final"):
        frozen = json.loads((ROOT / "curadoria" / f"ner_gold_{split}.json").read_text(encoding="utf-8"))
        annotated = [annotate(record) for record in frozen]
        seen.update(record["annotation_id"] for record in frozen)
        path = OUT / f"ner_gold_{split}_preanotado_llm.json"
        path.write_text(json.dumps(annotated, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(path.relative_to(ROOT), sum(len(r["entities"]) for r in annotated), "menções")
    missing = set(SPEC) ^ seen
    if missing:
        raise ValueError(f"IDs sem correspondência: {sorted(missing)}")


if __name__ == "__main__":
    main()
