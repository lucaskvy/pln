#!/usr/bin/env python3
"""Audita vetores do Qdrant e projeta médias documentais sem rótulos temáticos."""

from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

os.environ.setdefault("MPLBACKEND", "Agg")
os.environ.setdefault("MPLCONFIGDIR", "/tmp/pln-matplotlib-cache")
os.environ.setdefault("NUMBA_NUM_THREADS", "1")

import matplotlib.pyplot as plt
import numpy as np
import requests
import umap
from sklearn.decomposition import PCA

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts.preparar_golden_ner import read_key  # noqa: E402

COLLECTION = "pln_legislacao_corpus"
MANIFEST = ROOT / "curadoria/manifesto_corpus.csv"
OUTPUT = ROOT / "curadoria/analise_embeddings"
BATCH_SIZE = 64
SEED = 20261018
UMAP_NEIGHBORS = 15
UMAP_MIN_DIST = 0.1
EXPECTED_DIMENSION = 1536
EXPECTED_MODEL = "text-embedding-3-small"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def api(session: requests.Session, method: str, path: str, body: dict | None = None) -> dict:
    url = f"http://127.0.0.1:6333{path}"
    response = session.request(method, url, json=body, timeout=60)
    if response.status_code != 200:
        raise RuntimeError(f"Qdrant {method} {path}: HTTP {response.status_code}")
    document = response.json()
    if document.get("status") != "ok":
        raise RuntimeError(f"Qdrant {method} {path}: status inesperado")
    return document["result"]


def manifest_rows() -> dict[str, dict]:
    with MANIFEST.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    if len(rows) != 120 or len({row["id"] for row in rows}) != 120:
        raise RuntimeError("Manifesto canônico não contém 120 IDs distintos")
    return {row["id"]: row for row in rows}


def scroll_all(session: requests.Session) -> list[dict]:
    result = []
    offset = None
    while True:
        body = {"limit": BATCH_SIZE, "with_payload": True, "with_vector": True}
        if offset is not None:
            body["offset"] = offset
        page = api(session, "POST", f"/collections/{COLLECTION}/points/scroll", body)
        result.extend(page["points"])
        offset = page.get("next_page_offset")
        if offset is None:
            break
    return result


def finite_vector(value: object, dimension: int, context: str) -> np.ndarray:
    if not isinstance(value, list) or len(value) != dimension or any(
        isinstance(x, bool) or not isinstance(x, (float, int)) for x in value
    ):
        raise ValueError(f"Vetor denso ausente, não numérico ou com dimensão incorreta: {context}")
    vector = np.asarray(value, dtype=np.float64)
    if not np.isfinite(vector).all() or np.linalg.norm(vector) <= 1e-12:
        raise ValueError(f"Vetor denso não finito ou nulo: {context}")
    return vector


def validate_sparse(value: object, context: str) -> int:
    if not isinstance(value, dict):
        raise ValueError(f"Vetor esparso ausente: {context}")
    indices, values = value.get("indices"), value.get("values")
    if (not isinstance(indices, list) or not isinstance(values, list) or not indices
            or len(indices) != len(values) or any(type(i) is not int or i < 0 for i in indices)
            or len(indices) != len(set(indices))
            or any(isinstance(x, bool) or not isinstance(x, (int, float))
                   or not math.isfinite(x) or x <= 0 for x in values)):
        raise ValueError(f"Vetor esparso inválido: {context}")
    return len(indices)


def audit(points: list[dict], manifest: dict[str, dict], dimension: int) -> tuple[dict, dict]:
    groups: dict[str, list[tuple[int, np.ndarray]]] = defaultdict(list)
    seen_points: set[str] = set()
    controls: list[dict] = []
    issues: list[str] = []
    payload_fields = Counter()
    processing_versions = Counter()
    dense_norms, sparse_sizes = [], []
    vector_digests = Counter()
    vector_digest_points: dict[str, list[dict]] = defaultdict(list)
    observed_docs: dict[str, dict] = {}
    for point in points:
        point_id = str(point.get("id"))
        payload = point.get("payload") or {}
        if point_id in seen_points:
            issues.append(f"Ponto repetido no scroll: {point_id}")
            continue
        seen_points.add(point_id)
        if point_id == "0" or (not payload.get("document_id") and payload.get("name") == COLLECTION):
            control_dense = (point.get("vector") or {}).get("dense")
            controls.append({"id": point_id, "name": payload.get("name"),
                             "embedding_model": payload.get("embedding_model"),
                             "model_config": payload.get("model_config"),
                             "document_count": payload.get("document_count"),
                             "dense_norm": float(np.linalg.norm(control_dense)) if isinstance(control_dense, list) else None})
            continue
        doc_id = payload.get("document_id")
        if not isinstance(doc_id, str) or doc_id not in manifest:
            issues.append(f"Ponto sem document_id válido no manifesto: {point_id}")
            continue
        row = manifest[doc_id]
        payload_fields.update(payload.keys())
        for key, expected in (("sha256", row["sha256"]), ("file_path", row["arquivo"]),
                              ("url_pdf", row["url_pdf"]), ("tema_coleta", row["tema_coleta"]),
                              ("ano", int(row["ano"]))):
            if payload.get(key) != expected:
                issues.append(f"Payload {key} divergente do manifesto: {point_id}")
        index = payload.get("chunk_index")
        if type(index) is not int or index < 0 or payload.get("chunk_id") != point_id:
            issues.append(f"Identificador ou índice do chunk inconsistente: {point_id}")
            continue
        page = payload.get("page_number")
        if type(page) is not int or not 1 <= page <= int(row["paginas"]):
            issues.append(f"Página fora do manifesto: {point_id}")
        content = payload.get("content")
        if (not isinstance(content, str) or not content.strip()
                or payload.get("content_sha256") != sha256(content.encode("utf-8"))):
            issues.append(f"Conteúdo ou hash inválido: {point_id}")
        vector_obj = point.get("vector")
        if not isinstance(vector_obj, dict):
            issues.append(f"Vetores nomeados ausentes: {point_id}")
            continue
        try:
            dense = finite_vector(vector_obj.get("dense"), dimension, point_id)
            sparse_size = validate_sparse(vector_obj.get("sparse"), point_id)
        except ValueError as error:
            issues.append(str(error))
            continue
        groups[doc_id].append((index, dense))
        observed_docs.setdefault(doc_id, payload)
        processing_versions[payload.get("processing_version")] += 1
        dense_norms.append(float(np.linalg.norm(dense)))
        sparse_sizes.append(sparse_size)
        vector_digest = sha256(dense.astype("<f8", copy=False).tobytes())
        vector_digests[vector_digest] += 1
        vector_digest_points[vector_digest].append({"point_id": point_id, "document_id": doc_id,
                                                     "chunk_index": index, "content_sha256": payload.get("content_sha256")})
    for doc_id, indexed in groups.items():
        indices = [index for index, _ in indexed]
        if len(indices) != len(set(indices)) or sorted(indices) != list(range(len(indices))):
            issues.append(f"Chunks repetidos ou ausentes: documento {doc_id}")
        expected = len(indices)
        for point in points:
            payload = point.get("payload") or {}
            if payload.get("document_id") == doc_id and payload.get("total_chunks") != expected:
                issues.append(f"total_chunks divergente: documento {doc_id}")
                break
    required_fields = {"document_id", "chunk_id", "chunk_index", "total_chunks", "content",
                       "content_sha256", "sha256", "file_path", "page_number",
                       "processing_version", "tema_coleta", "temas_oficiais"}
    for key in sorted(required_fields):
        if payload_fields[key] != sum(len(items) for items in groups.values()):
            issues.append(f"Campo obrigatório ausente em parte dos chunks: {key}")
    if set(groups) != set(manifest):
        issues.append(f"Documentos ausentes/extras: {len(set(manifest)-set(groups))}/{len(set(groups)-set(manifest))}")
    stats = {
        "points_scrolled": len(points), "control_points": controls,
        "chunk_points_validated": sum(len(x) for x in groups.values()),
        "documents_validated": len(groups), "payload_field_presence": dict(sorted(payload_fields.items())),
        "processing_versions": dict(processing_versions),
        "dense_norm_min_median_max": [float(x) for x in (np.min(dense_norms), np.median(dense_norms), np.max(dense_norms))] if dense_norms else [],
        "sparse_nonzero_min_median_max": [float(x) for x in (np.min(sparse_sizes), np.median(sparse_sizes), np.max(sparse_sizes))] if sparse_sizes else [],
        "exact_duplicate_dense_vectors_beyond_first": sum(n - 1 for n in vector_digests.values()),
        "exact_duplicate_dense_vector_groups": [items for items in vector_digest_points.values() if len(items) > 1],
        "issues": issues,
    }
    return groups, stats


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def figure(coords: np.ndarray, title: str, xlab: str, ylab: str, basename: str) -> None:
    fig, ax = plt.subplots(figsize=(7.5, 6), constrained_layout=True)
    ax.scatter(coords[:, 0], coords[:, 1], s=40, color="#245a81", alpha=0.82,
               edgecolors="white", linewidths=0.4)
    ax.set(title=title, xlabel=xlab, ylabel=ylab)
    ax.grid(alpha=0.16)
    for extension, dpi in (("png", 180), ("svg", 100)):
        fig.savefig(OUTPUT / f"{basename}.{extension}", dpi=dpi)
    plt.close(fig)


def main() -> None:
    manifest = manifest_rows()
    session = requests.Session()
    session.headers["api-key"] = read_key()
    info = api(session, "GET", f"/collections/{COLLECTION}")
    schema = info["config"]["params"]
    dense_config = schema.get("vectors", {}).get("dense", {})
    sparse_names = sorted((schema.get("sparse_vectors") or {}).keys())
    dimension = dense_config.get("size")
    if dimension != EXPECTED_DIMENSION or sparse_names != ["sparse"]:
        raise RuntimeError(f"Schema vetorial inesperado: dimensão={dimension}, esparsos={sparse_names}")
    count_before = api(session, "POST", f"/collections/{COLLECTION}/points/count", {"exact": True})["count"]
    points = scroll_all(session)
    count_after = api(session, "POST", f"/collections/{COLLECTION}/points/count", {"exact": True})["count"]
    groups, stats = audit(points, manifest, dimension)
    stats.update({"collection_status": info.get("status"), "collection_points_info": info.get("points_count"),
                  "count_before": count_before, "count_after": count_after,
                  "dense_config": dense_config, "sparse_names": sparse_names})
    controls = stats["control_points"]
    if count_before != count_after or count_before != len(points):
        stats["issues"].append("Contagem da collection mudou ou difere do scroll completo")
    if len(controls) != 1 or controls[0]["id"] != "0":
        stats["issues"].append("Pontos de controle inesperados")
    model = controls[0].get("model_config") if controls else {}
    if not isinstance(model, dict) or model.get("model") != EXPECTED_MODEL or model.get("dimension") != dimension:
        stats["issues"].append("Modelo ou dimensão do ponto de controle divergente")
    if len(stats["processing_versions"]) != 1 or None in stats["processing_versions"]:
        stats["issues"].append("Versões de processamento misturadas")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "auditoria_qdrant.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if stats["issues"]:
        raise RuntimeError(f"Auditoria encontrou {len(stats['issues'])} divergências; veja auditoria_qdrant.json")
    ids = sorted(groups)
    doc_vectors = []
    counts, pre_norms = [], []
    for doc_id in ids:
        chunks = [vector for _, vector in sorted(groups[doc_id], key=lambda pair: pair[0])]
        mean = np.mean(np.stack(chunks), axis=0)
        norm = float(np.linalg.norm(mean))
        if not math.isfinite(norm) or norm <= 1e-12:
            raise RuntimeError(f"Média documental nula: {doc_id}")
        doc_vectors.append(mean / norm)
        counts.append(len(chunks))
        pre_norms.append(norm)
    matrix = np.stack(doc_vectors)
    if not np.isfinite(matrix).all() or matrix.shape != (120, dimension):
        raise RuntimeError("Matriz documental inválida")
    pca = PCA(n_components=2, svd_solver="full")
    pca_xy = pca.fit_transform(matrix)
    reducer = umap.UMAP(n_components=2, n_neighbors=UMAP_NEIGHBORS,
                        min_dist=UMAP_MIN_DIST, metric="cosine", random_state=SEED,
                        transform_seed=SEED, n_jobs=1, low_memory=True)
    umap_xy = reducer.fit_transform(matrix)
    if not np.isfinite(pca_xy).all() or not np.isfinite(umap_xy).all():
        raise RuntimeError("Coordenadas de PCA/UMAP inválidas")
    np.save(OUTPUT / "vetores_documentos_l2.npy", matrix, allow_pickle=False)
    write_csv(OUTPUT / "ordem_documentos.csv", [{"row_index": i, "document_id": doc_id, "n_chunks": counts[i],
              "mean_norm_before_l2": format(pre_norms[i], ".12g")} for i, doc_id in enumerate(ids)])
    write_csv(OUTPUT / "coordenadas_documentos.csv", [{"document_id": doc_id,
              "pca_1": format(pca_xy[i, 0], ".12g"), "pca_2": format(pca_xy[i, 1], ".12g"),
              "umap_1": format(umap_xy[i, 0], ".12g"), "umap_2": format(umap_xy[i, 1], ".12g")}
              for i, doc_id in enumerate(ids)])
    # Apenas depois das projeções: temas oficiais ficam em tabela separada.
    write_csv(OUTPUT / "metadados_documentos.csv", [{"document_id": doc_id,
              "proposicao": manifest[doc_id]["proposicao"], "ano": manifest[doc_id]["ano"],
              "primeiro_autor": manifest[doc_id]["primeiro_autor"],
              "tema_coleta": manifest[doc_id]["tema_coleta"],
              "temas_oficiais": manifest[doc_id]["temas_oficiais"],
              "file_path": manifest[doc_id]["arquivo"], "sha256": manifest[doc_id]["sha256"]}
              for doc_id in ids])
    ratios = [float(value) for value in pca.explained_variance_ratio_]
    figure(pca_xy, "PCA 2D dos embeddings documentais · sem temas", "Componente principal 1",
           "Componente principal 2", "pca_documentos")
    figure(umap_xy, "UMAP 2D dos embeddings documentais · sem temas", "UMAP 1", "UMAP 2", "umap_documentos")
    packages = {name: version(name) for name in ("numpy", "scikit-learn", "umap-learn", "matplotlib", "requests")}
    result = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "collection": COLLECTION, "manifest_sha256": sha256(MANIFEST.read_bytes()),
        "model": model.get("model"), "embedding_dimension": dimension,
        "processing_version": next(iter(stats["processing_versions"])),
        "aggregation": "arithmetic mean of all dense chunk vectors per PDF, then L2 normalization",
        "document_order": "document_id ascending; see ordem_documentos.csv",
        "document_vector_file_sha256": sha256((OUTPUT / "vetores_documentos_l2.npy").read_bytes()),
        "pca": {"n_components": 2, "svd_solver": "full", "explained_variance_ratio": ratios,
                "explained_variance_sum": sum(ratios)},
        "umap": {"n_components": 2, "n_neighbors": UMAP_NEIGHBORS,
                 "min_dist": UMAP_MIN_DIST, "metric": "cosine", "random_state": SEED,
                 "transform_seed": SEED, "n_jobs": 1, "low_memory": True},
        "packages": packages,
        "chunks_per_document": {"min": min(counts), "q1": float(np.percentile(counts, 25)),
                                "median": float(np.median(counts)), "q3": float(np.percentile(counts, 75)),
                                "max": max(counts), "mean": float(np.mean(counts))},
        "mean_norm_before_l2_min_median_max": [float(np.min(pre_norms)), float(np.median(pre_norms)), float(np.max(pre_norms))],
        "theme_counts_for_later_comparison_only": dict(Counter(row["tema_coleta"] for row in manifest.values())),
    }
    (OUTPUT / "parametros_resultados.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    warning = (f"O ponto de controle ID `0` tem vetor denso de norma {controls[0]['dense_norm']:g} "
               f"e declara `document_count={controls[0]['document_count']}`, enquanto o scroll validou "
               f"**{len(ids)}** documentos. O campo diverge da contagem observada e não foi alterado.")
    duplicate_groups = stats["exact_duplicate_dense_vector_groups"]
    duplicate_note = (f"No PDF de ID `{duplicate_groups[0][0]['document_id']}`, os chunks "
                      f"{duplicate_groups[0][0]['chunk_index']} e {duplicate_groups[0][1]['chunk_index']} "
                      "têm o mesmo hash de conteúdo e vetor denso idêntico; sua repetição pesa duas vezes "
                      "na média simples.") if len(duplicate_groups) == 1 and len(duplicate_groups[0]) == 2 else (
                      f"Há {len(duplicate_groups)} grupos de vetores densos exatamente repetidos; "
                      "os pontos correspondentes constam em `auditoria_qdrant.json`.")
    lines = [
        "# Análise exploratória dos embeddings documentais", "",
        f"- **Fonte:** collection `{COLLECTION}` em modo somente leitura; {len(points)} pontos lidos, "
        f"{len(controls)} ponto de controle excluído e **{sum(counts)} chunks** de **{len(ids)} PDFs**.",
        f"- **Modelo/schema:** `{model.get('model')}`, vetor `dense` de {dimension} dimensões, distância "
        f"`{dense_config.get('distance')}`; vetor esparso `sparse` presente e validado.",
        f"- **Integridade:** {len(stats['issues'])} divergências impeditivas; "
        f"repetições exatas adicionais de vetores densos: {stats['exact_duplicate_dense_vectors_beyond_first']}. "
        f"Os {len(stats['payload_field_presence'])} campos de payload estão presentes "
        f"nos {sum(counts)} chunks. "
        f"As normas dos vetores densos variam de {min(stats['dense_norm_min_median_max']):.8f} "
        f"a {max(stats['dense_norm_min_median_max']):.8f}.",
        f"- **Chunks por PDF:** mínimo {min(counts)}, Q1 {result['chunks_per_document']['q1']:g}, "
        f"mediana {result['chunks_per_document']['median']:g}, Q3 {result['chunks_per_document']['q3']:g}, "
        f"máximo {max(counts)}, média {result['chunks_per_document']['mean']:.2f}.",
        f"- **PCA:** PC1 {ratios[0]*100:.2f}%, PC2 {ratios[1]*100:.2f}%, soma {sum(ratios)*100:.2f}% "
        "da variância dos vetores documentais normalizados.",
        "", "## Método", "",
        "Para cada PDF, calculou-se a média aritmética dos vetores densos de todos os seus chunks e, "
        "depois, a normalização L2. É um **baseline metodológico**: cada chunk recebe o mesmo peso, "
        "independentemente do tamanho ou da quantidade de informação. Documentos com muitos chunks "
        "podem ter contribuição maior de trechos repetidos, cabeçalhos e rodapés.",
        "", "Os 120 vetores documentais foram reduzidos por `PCA(n_components=2, svd_solver='full')` "
        f"e por `UMAP(n_components=2, n_neighbors={UMAP_NEIGHBORS}, min_dist={UMAP_MIN_DIST}, "
        f"metric='cosine', random_state={SEED}, transform_seed={SEED}, n_jobs=1)`. "
        "Nenhum tema oficial ou rótulo de coleta entrou na média, na normalização, no PCA ou no UMAP; "
        "todos os pontos têm a mesma cor. Os temas estão apenas em `metadados_documentos.csv` para comparação posterior.",
        "", "## Observações e limites", "", warning, "", duplicate_note,
        "", "A variância das duas componentes do PCA informa quanta variação linear a figura mostra; "
        "não mede a qualidade dos temas nem demonstra agrupamentos. O UMAP enfatiza vizinhanças "
        "e suas distâncias 2D dependem dos parâmetros e da seed. Proximidade ou separação visual "
        "em 2D não prova a existência de clusters no espaço original. Nenhuma clusterização foi executada.",
        "", "O scroll não é um snapshot transacional. A contagem antes e depois foi igual e os índices "
        "de chunk foram conferidos, mas uma substituição concorrente sem mudança na contagem não seria detectada "
        "apenas por essa checagem. Os valores SHA-256 dos PDFs registrados nos payloads foram "
        "comparados aos do manifesto; os bytes dos PDFs não foram reprocessados nesta etapa.",
        "", "## Artefatos", "",
        "- `pca_documentos.png`/`.svg` e `umap_documentos.png`/`.svg`: figuras sem cores temáticas.",
        "- `coordenadas_documentos.csv`: posições 2D por `document_id`.",
        "- `vetores_documentos_l2.npy` e `ordem_documentos.csv`: vetores de entrada e ordem das linhas.",
        "- `metadados_documentos.csv`: temas e metadados, separados das projeções.",
        "- `auditoria_qdrant.json` e `parametros_resultados.json`: schema, contagens, validações e versões.",
        "", "**Próxima decisão humana:** confirmar se a média simples por chunk é o baseline desejado "
        "antes de comparar temas ou experimentar outras agregações."
    ]
    (OUTPUT / "relatorio.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"points": len(points), "control_points": len(controls), "chunks": sum(counts),
                      "documents": len(ids), "pca_variance_sum": sum(ratios), "output": str(OUTPUT)},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
