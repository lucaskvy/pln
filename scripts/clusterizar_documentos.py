"""K-Means exploratório sobre vetores documentais originais, sem Qdrant.

Execução: OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
    .venv/bin/python scripts/clusterizar_documentos.py
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
from collections import Counter
from pathlib import Path

import numpy as np
from sklearn import __version__ as sklearn_version
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "curadoria/analise_embeddings"
OUT = BASE / "clusterizacao_exploratoria"
SEED = 20261018
K_VALUES = range(2, 9)
N_INIT = 20
MAX_ITER = 300
TOL = 1e-4


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def keyed(rows: list[dict[str, str]], key: str, expected: set[str]) -> dict[str, dict[str, str]]:
    result = {row[key]: row for row in rows}
    if len(result) != len(rows) or set(result) != expected:
        raise ValueError(f"IDs duplicados ou desalinhados em {key}")
    return result


def make_plot(x: np.ndarray, y: np.ndarray, labels: np.ndarray, title: str, stem: str) -> None:
    # Importação tardia: o K-Means e a escolha de k não recebem projeções nem temas.
    os.environ.setdefault("MPLCONFIGDIR", "/tmp/pln-matplotlib-cache")
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams["svg.hashsalt"] = "pln-kmeans-20261018"
    colors = ("#4477AA", "#EE6677", "#228833", "#CCBB44", "#66CCEE", "#AA3377", "#BBBBBB", "#000000")
    fig, ax = plt.subplots(figsize=(8.2, 6.4), constrained_layout=True)
    for cluster in sorted(set(labels)):
        mask = labels == cluster
        ax.scatter(
            x[mask], y[mask], s=46, alpha=0.88, color=colors[cluster],
            edgecolors="white", linewidths=0.45,
            label=f"Cluster {cluster} (n={int(mask.sum())})",
        )
    ax.set_xlabel("Componente 1" if stem.startswith("pca") else "UMAP 1")
    ax.set_ylabel("Componente 2" if stem.startswith("pca") else "UMAP 2")
    ax.set_title(title)
    ax.grid(alpha=0.18)
    ax.legend(frameon=False, loc="best", fontsize=9)
    fig.savefig(OUT / f"{stem}.png", dpi=180)
    fig.savefig(OUT / f"{stem}.svg", metadata={"Date": None})
    plt.close(fig)


def main() -> None:
    order = read_csv(BASE / "ordem_documentos.csv")
    meta_rows = read_csv(BASE / "metadados_documentos.csv")
    coordinate_rows = read_csv(BASE / "coordenadas_documentos.csv")
    manifest_rows = read_csv(ROOT / "curadoria/manifesto_corpus.csv")
    params = json.loads((BASE / "parametros_resultados.json").read_text(encoding="utf-8"))
    ids = [row["document_id"] for row in order]
    if len(ids) != 120 or len(set(ids)) != 120:
        raise ValueError("Esperados 120 document_id distintos")
    if any(int(row["row_index"]) != i for i, row in enumerate(order)):
        raise ValueError("Ordem dos IDs não corresponde às linhas dos vetores")
    expected = set(ids)
    meta = keyed(meta_rows, "document_id", expected)
    coordinates = keyed(coordinate_rows, "document_id", expected)
    manifest = keyed(manifest_rows, "id", expected)
    source = BASE / "vetores_documentos_l2.npy"
    if sha256(source) != params["document_vector_file_sha256"]:
        raise ValueError("Arquivo de vetores difere do usado nas projeções anteriores")
    if sha256(ROOT / "curadoria/manifesto_corpus.csv") != params["manifest_sha256"]:
        raise ValueError("Manifesto difere do usado nas projeções anteriores")
    vectors = np.load(source, allow_pickle=False)
    if vectors.shape != (120, 1536) or vectors.dtype.kind != "f":
        raise ValueError(f"Dimensão ou tipo inesperado: {vectors.shape}, {vectors.dtype}")
    if not np.isfinite(vectors).all() or not np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-6):
        raise ValueError("Vetores não finitos ou não normalizados em L2")
    for doc_id in ids:
        m, item = meta[doc_id], manifest[doc_id]
        if (m["proposicao"], m["sha256"], m["file_path"], m["tema_coleta"], m["temas_oficiais"]) != (
            item["proposicao"], item["sha256"], item["arquivo"], item["tema_coleta"], item["temas_oficiais"]
        ):
            raise ValueError(f"Manifesto e metadados divergem para {doc_id}")
        if not item["ementa"].strip():
            raise ValueError(f"Ementa ausente no manifesto para {doc_id}")

    # Até a escolha de k, nem tema de coleta nem coordenadas 2D entram no modelo.
    experiments: list[tuple[int, KMeans, float, list[int]]] = []
    for k in K_VALUES:
        model = KMeans(
            n_clusters=k, random_state=SEED, n_init=N_INIT,
            max_iter=MAX_ITER, tol=TOL, algorithm="lloyd",
        ).fit(vectors)
        sizes = np.bincount(model.labels_, minlength=k).tolist()
        score = float(silhouette_score(vectors, model.labels_, metric="cosine"))
        experiments.append((k, model, score, sizes))
    # Silhouette cosseno máxima; empates: grupo mínimo maior e, depois, k menor.
    chosen_k, chosen, chosen_score, chosen_sizes = max(
        experiments, key=lambda result: (result[2], min(result[3]), -result[0])
    )
    labels = chosen.labels_
    OUT.mkdir(parents=True, exist_ok=True)

    metric_rows = [
        {
            "k": k,
            "silhouette_cosseno": f"{score:.10f}",
            "tamanhos_clusters": " | ".join(map(str, sizes)),
            "menor_cluster": min(sizes),
            "maior_cluster": max(sizes),
            "inercia_euclidiana": f"{model.inertia_:.10f}",
            "iteracoes": model.n_iter_,
        }
        for k, model, score, sizes in experiments
    ]
    write_csv(OUT / "metricas_k2_k8.csv", metric_rows, list(metric_rows[0]))

    assignment_rows = []
    for i, doc_id in enumerate(ids):
        cluster = int(labels[i])
        assignment_rows.append({
            "row_index": i,
            "document_id": doc_id,
            "proposicao": meta[doc_id]["proposicao"],
            "cluster": cluster,
            "distancia_euclidiana_centroide": f"{np.linalg.norm(vectors[i] - chosen.cluster_centers_[cluster]):.10f}",
            "tema_coleta_comparacao_posterior": meta[doc_id]["tema_coleta"],
        })
    write_csv(OUT / "atribuicoes_documentos.csv", assignment_rows, list(assignment_rows[0]))

    # A partir daqui, os temas são usados apenas para descrever o resultado pronto.
    themes = sorted({row["tema_coleta"] for row in meta_rows})
    composition_rows = []
    representative_rows = []
    for cluster in range(chosen_k):
        indices = np.flatnonzero(labels == cluster)
        counts = Counter(meta[ids[i]]["tema_coleta"] for i in indices)
        for theme in themes:
            composition_rows.append({
                "cluster": cluster,
                "tamanho": len(indices),
                "tema_coleta": theme,
                "documentos": counts[theme],
                "fracao_no_cluster": f"{counts[theme] / len(indices):.10f}",
            })
        ordered_indices = sorted(indices, key=lambda i: (
            float(np.linalg.norm(vectors[i] - chosen.cluster_centers_[cluster])), ids[i]
        ))
        for rank, i in enumerate(ordered_indices[:3], start=1):
            doc_id = ids[i]
            representative_rows.append({
                "cluster": cluster,
                "rank_centroide": rank,
                "document_id": doc_id,
                "proposicao": meta[doc_id]["proposicao"],
                "tema_coleta_comparacao_posterior": meta[doc_id]["tema_coleta"],
                "distancia_euclidiana_centroide": f"{np.linalg.norm(vectors[i] - chosen.cluster_centers_[cluster]):.10f}",
                "ementa_integral_manifesto": manifest[doc_id]["ementa"],
                "url_pdf": manifest[doc_id]["url_pdf"],
            })
    write_csv(OUT / "composicao_temas_coleta.csv", composition_rows, list(composition_rows[0]))
    write_csv(OUT / "representantes_clusters.csv", representative_rows, list(representative_rows[0]))

    xy_pca = np.array([[float(coordinates[doc_id]["pca_1"]), float(coordinates[doc_id]["pca_2"])] for doc_id in ids])
    xy_umap = np.array([[float(coordinates[doc_id]["umap_1"]), float(coordinates[doc_id]["umap_2"])] for doc_id in ids])
    if not np.isfinite(xy_pca).all() or not np.isfinite(xy_umap).all():
        raise ValueError("Coordenadas 2D inválidas")
    make_plot(xy_pca[:, 0], xy_pca[:, 1], labels,
              f"PCA existente, colorido por K-Means (k={chosen_k})", "pca_clusters")
    make_plot(xy_umap[:, 0], xy_umap[:, 1], labels,
              f"UMAP existente, colorido por K-Means (k={chosen_k})", "umap_clusters")

    configuration = {
        "input_vector_file": "curadoria/analise_embeddings/vetores_documentos_l2.npy",
        "input_vector_sha256": params["document_vector_file_sha256"],
        "manifest_sha256": params["manifest_sha256"],
        "coordinate_file": "curadoria/analise_embeddings/coordenadas_documentos.csv",
        "n_documents": len(ids),
        "dimension": vectors.shape[1],
        "method": "KMeans Euclidean on original L2-normalized document vectors",
        "silhouette_metric": "cosine",
        "k_tested": list(K_VALUES),
        "seed": SEED,
        "n_init": N_INIT,
        "max_iter": MAX_ITER,
        "tol": TOL,
        "algorithm": "lloyd",
        "chosen_k": chosen_k,
        "chosen_silhouette_cosine": chosen_score,
        "chosen_cluster_sizes": chosen_sizes,
        "selection_rule": "maximum cosine silhouette; ties by largest minimum cluster and then smallest k",
        "representative_rule": "three smallest Euclidean distances to fitted centroid in 1536D per cluster",
        "scikit_learn_version": sklearn_version,
        "numpy_version": np.__version__,
        "pca_explained_variance_sum_existing": params["pca"]["explained_variance_sum"],
    }
    (OUT / "configuracao_resultados.json").write_text(
        json.dumps(configuration, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    lines = [
        "# Clusterização exploratória dos 120 Projetos de Lei\n",
        "## Método\n",
        f"K-Means padrão (`scikit-learn {sklearn_version}`) foi ajustado aos **120 vetores documentais "
        "originais, normalizados em L2, de 1536 dimensões**. As coordenadas PCA e UMAP não "
        "participaram da formação dos grupos. Foram testados `k=2,…,8`, `random_state=20261018`, "
        "`n_init=20`, `algorithm='lloyd'`, `max_iter=300` e `tol=1e-4`. A silhouette foi "
        "calculada com **distância cosseno** sobre todos os 120 vetores. O modelo usa distância "
        "euclidiana nos vetores L2, conforme o K-Means padrão. Os temas de coleta não entraram "
        "no ajuste, na escolha de k ou na silhouette.\n",
        "## Métricas e escolha exploratória\n",
        "| k | Silhouette cosseno | Tamanhos por ID de cluster | Menor grupo |\n"
        "|---:|---:|---|---:|",
    ]
    for row in metric_rows:
        lines.append(
            f"| {row['k']} | {float(row['silhouette_cosseno']):.4f} | "
            f"{row['tamanhos_clusters'].replace(' | ', ', ')} | {row['menor_cluster']} |"
        )
    lines.extend([
        "",
        f"**Escolha exploratória: k={chosen_k}.** Foi o maior valor de silhouette no intervalo "
        f"testado ({chosen_score:.4f}) e produziu grupos de {min(chosen_sizes)} a "
        f"{max(chosen_sizes)} documentos. A escolha decorre da métrica e dos tamanhos, "
        "não do número de temas de coleta. O valor absoluto da silhouette é modesto; "
        "não indica fronteiras semânticas nítidas nem garante estabilidade fora desta configuração.\n",
        "## Composição após a formação dos grupos\n",
        "| Cluster | Tamanho | Educação | Meio Ambiente | Saúde | Segurança | Exemplares próximos ao centroide |\n"
        "|---:|---:|---:|---:|---:|---:|---|",
    ])
    for cluster in range(chosen_k):
        c = {r["tema_coleta"]: r["documentos"] for r in composition_rows if r["cluster"] == cluster}
        examples = ", ".join(r["proposicao"] for r in representative_rows if r["cluster"] == cluster)
        lines.append(
            f"| {cluster} | {chosen_sizes[cluster]} | {c.get('educacao', 0)} | "
            f"{c.get('meio_ambiente', 0)} | {c.get('saude', 0)} | "
            f"{c.get('seguranca', 0)} | {examples} |"
        )
    lines.extend([
        "",
        "Os IDs dos clusters são arbitrários. A tabela compara o resultado pronto com o **tema "
        "de coleta**, que é uma variável da curadoria e pode coexistir com outros temas oficiais. "
        "Essa concordância é descritiva e não constitui validação independente. "
        "A [tabela de representantes](representantes_clusters.csv) traz os três documentos "
        "mais próximos de cada centroide no espaço original, suas distâncias e as **ementas "
        "integrais registradas no manifesto**; nenhum resumo foi gerado por modelo.\n",
        "## Figuras\n",
        f"[PCA colorido](pca_clusters.png) · [UMAP colorido](umap_clusters.png). "
        "Ambos reutilizam as coordenadas já calculadas; versões SVG também foram salvas. "
        f"As duas componentes do PCA existente explicam juntas "
        f"{100 * params['pca']['explained_variance_sum']:.2f}% da variância. "
        "As cores mostram as atribuições em 1536D, não grupos extraídos das figuras.\n",
        "## Interpretação preliminar e limites\n",
        "As ementas dos representantes sugerem temas frequentes em cada grupo, e a tabela de "
        "composição mostra forte associação posterior com os temas de coleta. Isso é uma "
        "**hipótese para leitura humana**, não uma categoria semanticamente validada. "
        "K-Means impõe grupos exclusivos e depende de k, seed e geometria euclidiana; "
        "a silhouette foi medida em cosseno, portanto avalia outra noção de distância. "
        "O corpus foi selecionado por quatro temas oficiais, e a média simples dos chunks "
        "pode refletir texto legislativo padronizado ou repetido. As projeções 2D perdem "
        "informação e não comprovam separação no espaço original.\n",
        "Para a apresentação, use os grupos como **organização exploratória dos embeddings**, "
        "mostre a silhouette e os tamanhos, e destaque que a leitura integral dos documentos "
        "e a avaliação humana ainda estão pendentes. Não foram alterados Qdrant, PDFs, "
        "embeddings, anotações humanas ou Golden Set de NER.\n",
        "## Arquivos para reprodução\n",
        "`metricas_k2_k8.csv`, `atribuicoes_documentos.csv`, `composicao_temas_coleta.csv`, "
        "`representantes_clusters.csv` e `configuracao_resultados.json`. "
        "Comando: `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python "
        "scripts/clusterizar_documentos.py`.\n",
    ])
    (OUT / "relatorio.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"k escolhido: {chosen_k}; silhouette cosseno: {chosen_score:.6f}; tamanhos: {chosen_sizes}")
    print(f"Artefatos: {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
