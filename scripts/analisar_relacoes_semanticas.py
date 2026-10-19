"""Audita vizinhos semânticos entre PDFs sem consultar ou alterar o Qdrant.

Usa exclusivamente os vetores documentais e metadados locais produzidos por
analisar_embeddings.py, mais o manifesto e os PDFs para evidência textual.
"""

from __future__ import annotations

import csv
import hashlib
import itertools
import json
import re
from collections import Counter
from pathlib import Path

import numpy as np
from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "curadoria/analise_embeddings"
OUT = BASE / "relacoes_semanticas"
SEED = 20261018  # Seed da projeção UMAP já produzida; seleção usa ordenação estável.
HIGHLIGHTED = (
    ("PL 2949/2021", "PL 64/2023"),
    ("PL 4514/2024", "PL 867/2022"),
    ("PL 3998/2025", "PL 2385/2024"),
)


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def markdown_quote(value: str) -> str:
    return "\n".join("> " + line for line in value.splitlines())


def normalize_excerpt(raw: str, limit: int = 420) -> str:
    # Espaços são consolidados; palavras e pontuação não são reescritas.
    text = re.sub(r"\s+", " ", raw).strip()
    if len(text) <= limit:
        return text
    end = text.rfind(" ", 0, limit)
    return text[: end if end > limit // 2 else limit].rstrip() + " […]"


def pdf_evidence(relative_path: str) -> tuple[int, str]:
    pdf = PdfReader(ROOT / relative_path, strict=True)
    for page_index in range(min(2, len(pdf.pages))):
        text = pdf.pages[page_index].extract_text() or ""
        match = re.search(r"\bArt\.\s*1(?!\d)\s*[º°o]?[.]?", text, flags=re.IGNORECASE)
        if match:
            excerpt = normalize_excerpt(text[match.start() : match.start() + 700])
            if excerpt:
                return page_index + 1, excerpt
    for page_index in range(min(2, len(pdf.pages))):
        text = pdf.pages[page_index].extract_text() or ""
        excerpt = normalize_excerpt(text[:700])
        if excerpt:
            return page_index + 1, excerpt
    raise ValueError(f"PDF sem texto extraível: {relative_path}")


def main() -> None:
    order = read_csv(BASE / "ordem_documentos.csv")
    metadata_rows = read_csv(BASE / "metadados_documentos.csv")
    coordinate_rows = read_csv(BASE / "coordenadas_documentos.csv")
    manifest_rows = read_csv(ROOT / "curadoria/manifesto_corpus.csv")
    params = json.loads((BASE / "parametros_resultados.json").read_text(encoding="utf-8"))
    audit = json.loads((BASE / "auditoria_qdrant.json").read_text(encoding="utf-8"))
    vectors_path = BASE / "vetores_documentos_l2.npy"
    if sha256(vectors_path) != params["document_vector_file_sha256"]:
        raise ValueError("SHA-256 do arquivo de vetores mudou desde a projeção")
    vectors = np.load(vectors_path, allow_pickle=False)
    ids = [row["document_id"] for row in order]
    n = len(ids)
    if n != 120 or vectors.shape != (n, 1536):
        raise ValueError(f"Shape ou número de documentos inesperado: {vectors.shape}")
    if any(int(row["row_index"]) != i for i, row in enumerate(order)):
        raise ValueError("row_index não corresponde à posição na matriz")
    if len(set(ids)) != n or not np.isfinite(vectors).all():
        raise ValueError("IDs duplicados ou vetores inválidos")
    if not np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-6):
        raise ValueError("Vetores de entrada não estão normalizados em L2")
    if vectors.dtype.kind != "f" or params["embedding_dimension"] != 1536:
        raise ValueError("Tipo ou dimensão incompatível com os parâmetros registrados")
    if params["manifest_sha256"] != sha256(ROOT / "curadoria/manifesto_corpus.csv"):
        raise ValueError("Manifesto mudou desde a projeção")

    def keyed(rows: list[dict[str, str]], key: str) -> dict[str, dict[str, str]]:
        result = {row[key]: row for row in rows}
        if len(result) != len(rows) or set(result) != set(ids):
            raise ValueError(f"IDs desalinhados ou duplicados em {key}")
        return result

    meta = keyed(metadata_rows, "document_id")
    coords = keyed(coordinate_rows, "document_id")
    manifest = keyed(manifest_rows, "id")
    official: dict[str, set[int]] = {}
    official_names: dict[str, list[str]] = {}
    proposition_to_index: dict[str, int] = {}
    for i, doc_id in enumerate(ids):
        m, source = meta[doc_id], manifest[doc_id]
        if m["sha256"] != source["sha256"] or m["proposicao"] != source["proposicao"]:
            raise ValueError(f"Metadados divergem do manifesto para {doc_id}")
        if m["file_path"] != source["arquivo"] or m["tema_coleta"] != source["tema_coleta"]:
            raise ValueError(f"Caminho ou tema de coleta diverge para {doc_id}")
        if m["temas_oficiais"] != source["temas_oficiais"]:
            raise ValueError(f"Temas oficiais divergem para {doc_id}")
        if int(order[i]["n_chunks"]) < 1:
            raise ValueError(f"Documento sem chunks: {doc_id}")
        themes = json.loads(m["temas_oficiais"])
        official[doc_id] = {int(item["codTema"]) for item in themes}
        official_names[doc_id] = [item["tema"] for item in themes]
        if not official[doc_id]:
            raise ValueError(f"Temas oficiais ausentes: {doc_id}")
        if m["proposicao"] in proposition_to_index:
            raise ValueError(f"Proposição repetida: {m['proposicao']}")
        proposition_to_index[m["proposicao"]] = i
    if sum(int(row["n_chunks"]) for row in order) != 1289:
        raise ValueError("Soma de chunks da ordem não corresponde à auditoria anterior")

    # Cosseno em 1536 dimensões: os vetores foram normalizados na etapa anterior.
    similarity = vectors @ vectors.T
    if not np.isfinite(similarity).all() or not np.allclose(similarity, similarity.T, atol=1e-12):
        raise ValueError("Matriz de similaridade inválida")
    off_diagonal = similarity[np.triu_indices(n, k=1)]
    if float(off_diagonal.max()) > 1 + 1e-8 or float(off_diagonal.min()) < -1 - 1e-8:
        raise ValueError("Similaridade fora do intervalo [-1, 1]")

    def ranked(i: int) -> list[int]:
        return sorted((j for j in range(n) if j != i), key=lambda j: (-float(similarity[i, j]), ids[j]))

    ranking = [ranked(i) for i in range(n)]
    neighbor_rows: list[dict] = []
    doc_same_counts = []
    for i, doc_id in enumerate(ids):
        same_count = 0
        for rank, j in enumerate(ranking[i][:5], start=1):
            other = ids[j]
            same = meta[doc_id]["tema_coleta"] == meta[other]["tema_coleta"]
            same_count += same
            neighbor_rows.append({
                "document_id": doc_id,
                "proposicao": meta[doc_id]["proposicao"],
                "tema_coleta": meta[doc_id]["tema_coleta"],
                "rank": rank,
                "vizinho_id": other,
                "vizinho_proposicao": meta[other]["proposicao"],
                "vizinho_tema_coleta": meta[other]["tema_coleta"],
                "similaridade_cosseno": f"{similarity[i, j]:.10f}",
                "mesmo_tema_coleta": str(same).lower(),
                "temas_oficiais_em_comum": " | ".join(
                    name for item, name in zip(
                        json.loads(meta[doc_id]["temas_oficiais"]), official_names[doc_id]
                    ) if int(item["codTema"]) in official[other]
                ),
            })
        doc_same_counts.append(same_count)

    selected: list[tuple[int, int, str]] = []
    for prop_a, prop_b in HIGHLIGHTED:
        if prop_a not in proposition_to_index or prop_b not in proposition_to_index:
            raise ValueError(f"Par solicitado ausente: {prop_a}, {prop_b}")
        selected.append((proposition_to_index[prop_a], proposition_to_index[prop_b], "par_indicado"))

    themes = sorted({row["tema_coleta"] for row in metadata_rows})
    if len(themes) != 4:
        raise ValueError(f"Esperados quatro temas de coleta: {themes}")

    def best_pair(predicate) -> tuple[int, int]:
        candidates = ((i, j) for i in range(n) for j in range(i + 1, n) if predicate(i, j))
        return min(candidates, key=lambda pair: (-float(similarity[pair]), ids[pair[0]], ids[pair[1]]))

    for theme in themes:
        i, j = best_pair(lambda a, b: meta[ids[a]]["tema_coleta"] == theme == meta[ids[b]]["tema_coleta"])
        selected.append((i, j, "mesmo_tema_top1"))
    covered = {
        frozenset((meta[ids[i]]["tema_coleta"], meta[ids[j]]["tema_coleta"]))
        for i, j, _ in selected
    }
    for theme_a, theme_b in itertools.combinations(themes, 2):
        if frozenset((theme_a, theme_b)) in covered:
            continue
        i, j = best_pair(lambda a, b: {
            meta[ids[a]]["tema_coleta"], meta[ids[b]]["tema_coleta"]
        } == {theme_a, theme_b})
        selected.append((i, j, "temas_diferentes_top1"))

    # "Atípico visual" = maior distância até o 5º vizinho na figura UMAP;
    # o parceiro do par continua a ser escolhido exclusivamente pelo cosseno 1536D.
    xy = np.array([[float(coords[doc_id]["umap_1"]), float(coords[doc_id]["umap_2"])] for doc_id in ids])
    if not np.isfinite(xy).all():
        raise ValueError("Coordenadas UMAP inválidas")
    distances = np.sqrt(((xy[:, None, :] - xy[None, :, :]) ** 2).sum(axis=2))
    np.fill_diagonal(distances, np.inf)
    umap_fifth_distance = np.sort(distances, axis=1)[:, 4]
    used = {index for i, j, _ in selected for index in (i, j)}
    chosen_visual_themes: set[str] = set()
    for i in sorted(range(n), key=lambda index: (-float(umap_fifth_distance[index]), ids[index])):
        theme = meta[ids[i]]["tema_coleta"]
        if i in used or theme in chosen_visual_themes:
            continue
        selected.append((i, ranking[i][0], "umap_distancia_5viz"))
        chosen_visual_themes.add(theme)
        if len(chosen_visual_themes) == 2:
            break
    if len(selected) != 12 or len({frozenset((i, j)) for i, j, _ in selected}) != 12:
        raise ValueError("Seleção deveria conter 12 pares distintos")

    # Os PDFs usados como evidência são os mesmos caminhos registrados na projeção.
    selected_ids = {ids[index] for i, j, _ in selected for index in (i, j)}
    evidence = {}
    for doc_id in sorted(selected_ids):
        source = ROOT / meta[doc_id]["file_path"]
        if not source.is_file() or not source.resolve().is_relative_to(ROOT):
            raise ValueError(f"PDF ausente ou fora do repositório: {source}")
        if sha256(source) != meta[doc_id]["sha256"]:
            raise ValueError(f"PDF mudou desde a ingestão: {source}")
        evidence[doc_id] = pdf_evidence(meta[doc_id]["file_path"])

    pair_rows: list[dict] = []
    for number, (i, j, reason) in enumerate(selected, start=1):
        a, b = ids[i], ids[j]
        common = [name for item, name in zip(
            json.loads(meta[a]["temas_oficiais"]), official_names[a]
        ) if int(item["codTema"]) in official[b]]
        pair_rows.append({
            "par": number,
            "criterio_selecao": reason,
            "documento_a_id": a,
            "documento_a": meta[a]["proposicao"],
            "tema_coleta_a": meta[a]["tema_coleta"],
            "temas_oficiais_a": " | ".join(official_names[a]),
            "documento_b_id": b,
            "documento_b": meta[b]["proposicao"],
            "tema_coleta_b": meta[b]["tema_coleta"],
            "temas_oficiais_b": " | ".join(official_names[b]),
            "temas_oficiais_em_comum": " | ".join(common),
            "similaridade_cosseno": f"{similarity[i, j]:.10f}",
            "rank_b_para_a": ranking[i].index(j) + 1,
            "rank_a_para_b": ranking[j].index(i) + 1,
            "umap_distancia_5viz_a": f"{umap_fifth_distance[i]:.6f}",
            "umap_distancia_5viz_b": f"{umap_fifth_distance[j]:.6f}",
            "ementa_a": manifest[a]["ementa"],
            "ementa_b": manifest[b]["ementa"],
            "pdf_a": meta[a]["file_path"],
            "pagina_pdf_a": evidence[a][0],
            "trecho_pdf_a": evidence[a][1],
            "pdf_b": meta[b]["file_path"],
            "pagina_pdf_b": evidence[b][0],
            "trecho_pdf_b": evidence[b][1],
            "url_origem_a": manifest[a]["url_pdf"],
            "url_origem_b": manifest[b]["url_pdf"],
        })

    same = sum(row["mesmo_tema_coleta"] == "true" for row in neighbor_rows)
    overlap = sum(bool(row["temas_oficiais_em_comum"]) for row in neighbor_rows)
    cross_overlap = sum(
        row["mesmo_tema_coleta"] == "false" and bool(row["temas_oficiais_em_comum"])
        for row in neighbor_rows
    )
    summary = {
        "vector_file_sha256": params["document_vector_file_sha256"],
        "manifest_sha256": params["manifest_sha256"],
        "n_documents": n,
        "n_directed_neighbors": len(neighbor_rows),
        "same_collection_theme_count": same,
        "different_collection_theme_count": len(neighbor_rows) - same,
        "same_collection_theme_fraction": same / len(neighbor_rows),
        "official_theme_overlap_count": overlap,
        "official_theme_overlap_fraction": overlap / len(neighbor_rows),
        "cross_collection_theme_with_official_overlap_count": cross_overlap,
        "cross_collection_theme_without_official_overlap_count": len(neighbor_rows) - same - cross_overlap,
        "neighbors_same_collection_theme_per_document_distribution": dict(sorted(Counter(doc_same_counts).items())),
        "by_collection_theme": {
            theme: {
                "documents": sum(meta[doc_id]["tema_coleta"] == theme for doc_id in ids),
                "directed_neighbors": sum(row["tema_coleta"] == theme for row in neighbor_rows),
                "same_theme_neighbors": sum(
                    row["tema_coleta"] == theme and row["mesmo_tema_coleta"] == "true"
                    for row in neighbor_rows
                ),
            }
            for theme in themes
        },
        "cosine_all_pairs_min_median_max": [
            float(np.min(off_diagonal)), float(np.median(off_diagonal)), float(np.max(off_diagonal))
        ],
        "umap_fifth_neighbor_distance_min_median_max": [
            float(np.min(umap_fifth_distance)),
            float(np.median(umap_fifth_distance)),
            float(np.max(umap_fifth_distance)),
        ],
        "selection_count": len(selected),
        "selection_seed_reference": SEED,
        "audit_collection": audit.get("collection", "pln_legislacao_corpus"),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    write_csv(OUT / "cinco_vizinhos_por_documento.csv", neighbor_rows, list(neighbor_rows[0]))
    write_csv(OUT / "pares_para_revisao.csv", pair_rows, list(pair_rows[0]))
    (OUT / "resumo_quantitativo.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    evidence_lines = [
        "# Evidências textuais dos 12 pares\n",
        "As ementas abaixo são transcritas do `curadoria/manifesto_corpus.csv`. Os trechos "
        "são extraídos dos PDFs originais por `pypdf`: apenas espaços foram consolidados "
        "e trechos longos foram cortados com `[…]`. A fonte e a página estão indicadas.\n",
    ]
    for row in pair_rows:
        evidence_lines.extend([
            f"## Par {row['par']}: {row['documento_a']} × {row['documento_b']}\n",
            f"Critério: `{row['criterio_selecao']}`; cosseno 1536D: "
            f"**{float(row['similaridade_cosseno']):.4f}**; "
            f"ranks recíprocos: {row['rank_b_para_a']}/{row['rank_a_para_b']}.\n",
        ])
        for side in ("a", "b"):
            evidence_lines.extend([
                f"### {row[f'documento_{side}']}\n",
                f"Tema de coleta: `{row[f'tema_coleta_{side}']}`. "
                f"Temas oficiais: {row[f'temas_oficiais_{side}']}.\n",
                "**Ementa (manifesto):**\n",
                markdown_quote(row[f"ementa_{side}"]) + "\n",
                f"**PDF, página {row[f'pagina_pdf_{side}']} "
                f"(`{row[f'pdf_{side}']}`):**\n",
                markdown_quote(row[f"trecho_pdf_{side}"]) + "\n",
                f"Origem do PDF: {row[f'url_origem_{side}']}\n",
            ])
        evidence_lines.append(
            f"Temas oficiais compartilhados: {row['temas_oficiais_em_comum'] or 'nenhum'}.\n"
        )
    (OUT / "evidencias_pares.md").write_text(
        "\n".join(evidence_lines) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("Pares:")
    for row in pair_rows:
        print(row["par"], row["criterio_selecao"], row["documento_a"], row["documento_b"], row["similaridade_cosseno"])


if __name__ == "__main__":
    main()
