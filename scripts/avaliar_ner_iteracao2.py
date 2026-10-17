#!/usr/bin/env python3
"""Audita e compara extrações NER sem alterar modelos, PDFs ou Qdrant."""

from __future__ import annotations

import csv
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "curadoria"
VERSION = "ner-piloto-v2-2026-10-17"
MODES = (
    "bertimbau", "bertimbau_first", "gliner_base", "gliner_refinado",
    "hibrido_base", "hibrido_refinado_template",
)
LABEL_MAP = {
    "NORMA_JURÍDICA": "NORMA",
    "PROPOSIÇÃO_LEGISLATIVA": "PROPOSICAO",
    "ÓRGÃO_PÚBLICO": "ORGAO_PUBLICO",
    "PROGRAMA_GOVERNAMENTAL": "PROGRAMA",
}
GENERIC = {
    "PER": {"vítima", "vítimas", "mulher", "mulheres", "pessoas", "pessoa", "aluno", "alunos", "jovens", "adolescentes", "atletas", "mulheres atletas", "empreendedor", "agressor", "crianças"},
    "LOC": {"campo", "meio rural", "áreas rurais", "portos", "terminais de transporte", "aeroportos", "mundo", "país", "floresta"},
    "ORG": {"ministério", "centro", "casa", "escolas", "hotéis", "grupo de proteção integral", "organizações especializadas na saúde da mulher"},
    "INSTITUICAO": {"escolas", "escolas públicas", "poder público", "poder executivo", "instituições hospitalares", "prefeituras", "sala das sessões"},
    "ORGAO_PUBLICO": {"poder público", "poder executivo", "poderes legislativo", "executivo", "judiciário", "república"},
}
BOILERPLATE = {
    "câmara dos deputados", "congresso nacional", "sala das sessões", "mesa", "infoleg",
}
UF_CODES = {"AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO"}


def normalized(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip().casefold()


def canonical_form(text: str, label: str) -> str:
    key = normalized(text)
    if label == "PER":
        key = re.sub(r"^(?:(?:dep|dr|dra|sr|sra)\.|deputad[oa]|delegad[oa]|policial)\s+", "", key)
        key = re.sub(r"^(?:(?:dep|dr|dra|sr|sra)\.|deputad[oa]|delegad[oa]|policial)\s+", "", key)
    return key


def mapped_label(label: str) -> str:
    return LABEL_MAP.get(label, label)


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=columns)
        writer.writeheader()
        writer.writerows({key: row.get(key, "") for key in columns} for row in rows)


def repair_pdf_field_join(span: dict, content: str) -> dict:
    """Separa campos de formulário colados pela extração do PDF."""
    item = dict(span)
    item["label"] = mapped_label(item["label"])
    item["texto_original"] = item["text"]
    item["transformacao"] = ""
    surface = item["text"]
    if re.search(r"(?i)apresentação$", surface) and re.search(r"(?i)\bPL\s*n\.?\s*\d+/\d{4}", surface):
        item["end"] -= len("Apresentação")
        item["text"] = content[item["start"]:item["end"]].strip()
        item["transformacao"] = "corte_campo_apresentacao_colado"
    elif item["label"] == "PER" and surface.endswith("Para") and re.match(
        r"(?i)\s+verificar\s+a\s+assinatura", content[item["end"]:item["end"] + 32]
    ):
        item["end"] -= len("Para")
        item["text"] = content[item["start"]:item["end"]].strip()
        item["transformacao"] = "corte_campo_assinatura_colado"
    if item["label"] == "NORMA" and re.fullmatch(r"(?i)PL\s*n\.?\s*\d+/\d{4}", item["text"]):
        item["label"] = "PROPOSICAO"
        item["transformacao"] = ";".join(filter(None, (item["transformacao"], "tipo_pl_por_identificador")))
    return item


def reason(span: dict, content: str) -> str:
    """Regras determinísticas; toda exclusão permanece na tabela de decisões."""
    label = mapped_label(span["label"])
    surface = span["text"].strip()
    key = normalized(surface)
    start, end = span["start"], span["end"]
    if label in {"MISC", "MATERIAL", "PROCESSO"}:
        return "tipo_fora_do_escopo_de_entidades_nomeadas"
    if not any(letter.isalpha() for letter in surface):
        return "sem_letras"
    if re.fullmatch(r"CD\d{10,}", surface, flags=re.I):
        return "codigo_de_assinatura"
    if re.search(r"(?i)apresentação$", surface) or re.search(r"(?i)\b\w+para$", surface) and "verificar a assinatura" in content[end:end + 50].casefold():
        return "campo_de_assinatura_colado"
    if any(start < match.end() and end > match.start() for match in re.finditer(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", content)):
        return "fragmento_de_email"
    if any(start < match.end() and end > match.start() for match in re.finditer(
        r"(?i)\b(?:NOVO|PL|PP|PSB|Cidadania)/[A-Z]{2}\b", content
    )):
        return "sigla_partido_uf_no_cabecalho"
    if start > 0 and content[start - 1].isalnum():
        return "inicio_dentro_de_palavra"
    if end < len(content) and content[end].isalnum() and not any(
        marker in span.get("transformacao", "") for marker in (
            "corte_campo_apresentacao_colado", "corte_campo_assinatura_colado"
        )
    ):
        return "fim_dentro_de_palavra"
    if len(surface) == 1:
        return "inicial_isolada"
    if surface.upper() in UF_CODES and label != "LOC":
        return "sigla_de_uf_com_tipo_incompativel"
    if label == "LOC" and re.fullmatch(r"[A-Z]{2,7}/[A-Z]{2}", surface):
        return "partido_e_uf_no_cabecalho"
    if label == "ORG" and surface.upper() in {"PL", "PP", "PSB", "NOVO"}:
        return "sigla_partidaria_ou_pl_ambigua"
    if key in BOILERPLATE:
        return "formula_ou_cabecalho_legislativo"
    if label == "ORG" and key == "dos deputados":
        return "fragmento_de_cabecalho"
    if label == "LOC" and key.startswith("cep "):
        return "endereco_de_rodape"
    if key in GENERIC.get(label, set()):
        return "termo_generico"
    if label == "NORMA" and not re.search(r"\d", surface) and key not in {
        "constituição federal", "lei de diretrizes e bases da educação nacional",
        "lei dos crimes hediondos", "lei maria da penha", "maria da penha",
    }:
        return "norma_sem_identificador_ou_nome_proprio"
    if label == "NORMA" and re.fullmatch(r"art(?:igo)?\.?\s*\d+[ºo°a-z-]*", key):
        return "artigo_sem_norma_identificada"
    if label in {"ORG", "INSTITUICAO", "ORGAO_PUBLICO"} and re.match(
        r"^(instituições?|órgãos?|entidades?|escolas?|universidades?|clubes?|federações?)\b", key,
    ) and not any(char.isdigit() for char in key):
        return "classe_institucional_generica"
    if label == "PROGRAMA" and key in {"programa", "programas"}:
        return "programa_sem_nome"
    if label == "PROPOSICAO" and (
        not re.search(r"\d", surface) or re.search(r"(?i)projeto\s+de\s+lei\s+n[º°o]?\s*,?\s*de\s*\d{4}", surface)
    ):
        return "proposicao_sem_identificador"
    if label == "NORMA" and key.startswith("projeto de lei") and not re.search(r"\d", surface):
        return "formulario_de_proposicao_sem_numero"
    return ""


def priority(span: dict) -> tuple[int, int, int, int, float]:
    label = mapped_label(span["label"])
    specificity = {"PROGRAMA": 4, "ORGAO_PUBLICO": 4, "PROPOSICAO": 4,
                   "NORMA": 3, "INSTITUICAO": 3, "PER": 2, "ORG": 2, "LOC": 2}.get(label, 0)
    source = 1 if span["source"] == "bertimbau_first" else 0
    person_word_boundary = 1 if label == "PER" and source and len(span["text"].split()) >= 2 else 0
    return (specificity, person_word_boundary, len(span["text"]), source, span["score"])


def overlaps(first: dict, second: dict) -> bool:
    return first["start"] < second["end"] and second["start"] < first["end"]


def main() -> None:
    chunks = {item["point_id"]: item for item in read_jsonl(OUT / "chunks_ner_piloto.jsonl")}
    components = read_jsonl(OUT / "ner_iteracao2_componentes.jsonl")
    first = {item["point_id"]: item["spans"] for item in read_jsonl(OUT / "ner_iteracao2_bert_first.jsonl")}
    if not (len(chunks) == len(components) == len(first) == 114):
        raise RuntimeError("Tabelas com números diferentes de chunks")
    raw_rows, decisions, curated = [], [], []
    counts = Counter()
    for record in components:
        point_id = record["point_id"]
        chunk = chunks[point_id]
        content = chunk["content"]
        views = {mode: (first[point_id] if mode == "bertimbau_first" else record[mode]) for mode in MODES}
        for mode, spans in views.items():
            counts[mode] += len(spans)
            for span in spans:
                raw_rows.append({
                    "mode": mode, "document_id": chunk["document_id"], "tema_coleta": chunk["tema_coleta"],
                    "point_id": point_id, "page_number": chunk["page_number"], "chunk_index": chunk["chunk_index"],
                    "text": span["text"], "label": mapped_label(span["label"]),
                    "label_original": span.get("label_original", span["label"]), "source": span["source"],
                    "score": span["score"], "start": span["start"], "end": span["end"],
                })
        candidates = []
        for source_mode in ("bertimbau_first", "gliner_refinado"):
            for span in views[source_mode]:
                item = repair_pdf_field_join(span, content)
                item["label"] = mapped_label(item["label"])
                item["mode"] = source_mode
                item["document_id"] = chunk["document_id"]
                item["tema_coleta"] = chunk["tema_coleta"]
                item["point_id"] = point_id
                item["page_number"] = chunk["page_number"]
                item["chunk_index"] = chunk["chunk_index"]
                item["status"] = "rejeitada" if (why := reason(item, content)) else "pendente"
                item["motivo"] = why
                candidates.append(item)
        accepted = []
        for item in sorted((item for item in candidates if item["status"] == "pendente"), key=priority, reverse=True):
            if any(overlaps(item, previous) for previous in accepted):
                item["status"] = "rejeitada"
                item["motivo"] = "sobreposicao_com_mencao_prioritaria"
            else:
                item["status"] = "mantida"
                item["motivo"] = ""
                accepted.append(item)
        decisions.extend(candidates)
        curated.extend(sorted(accepted, key=lambda item: (item["start"], item["end"])))
    base_columns = ["document_id", "tema_coleta", "point_id", "page_number", "chunk_index", "text", "label", "source", "score", "start", "end"]
    write_csv(OUT / "ner_iteracao2_brutas.csv", raw_rows,
              ["mode", *base_columns, "label_original"])
    write_csv(OUT / "ner_iteracao2_decisoes.csv", decisions,
              ["mode", *base_columns, "label_original", "texto_original", "transformacao", "status", "motivo"])
    write_csv(OUT / "ner_iteracao2_curadas.csv", curated, [*base_columns, "texto_original", "transformacao"])

    frequencies: dict[tuple[str, str], dict] = {}
    for item in curated:
        key = (item["label"], canonical_form(item["text"], item["label"]))
        group = frequencies.setdefault(key, {"label": key[0], "forma_normalizada": key[1],
                                             "exemplo": item["text"], "por_documento": Counter()})
        group["por_documento"][item["document_id"]] += 1
    frequency_rows = []
    for group in frequencies.values():
        by_doc = group["por_documento"]
        frequency_rows.append({
            "label": group["label"], "forma_normalizada": group["forma_normalizada"],
            "exemplo": group["exemplo"], "mencoes_totais": sum(by_doc.values()),
            "frequencia_documental": len(by_doc),
            "mencoes_por_documento": ";".join(f"{key}:{by_doc[key]}" for key in sorted(by_doc)),
        })
    frequency_rows.sort(key=lambda item: (-item["frequencia_documental"], -item["mencoes_totais"], item["label"], item["forma_normalizada"]))
    write_csv(OUT / "ner_iteracao2_frequencias.csv", frequency_rows,
              ["label", "forma_normalizada", "exemplo", "mencoes_totais", "frequencia_documental", "mencoes_por_documento"])
    summary = {
        "version": VERSION, "documents": len({item["document_id"] for item in chunks.values()}),
        "chunks": len(chunks), "counts_by_mode": dict(counts),
        "candidate_mentions": len(decisions), "curated_mentions": len(curated),
        "unique_normalized_forms_with_type": len(frequency_rows),
        "documents_with_curated_mentions": len({item["document_id"] for item in curated}),
        "decisions_by_reason": dict(Counter(item["motivo"] for item in decisions if item["status"] == "rejeitada")),
        "curated_by_label": dict(Counter(item["label"] for item in curated)),
        "curated_by_source": dict(Counter(item["source"] for item in curated)),
    }
    (OUT / "ner_iteracao2_resumo.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
