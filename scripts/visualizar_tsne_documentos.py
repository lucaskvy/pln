#!/usr/bin/env python3
"""Projeta vetores documentais existentes por t-SNE, sem usar temas ou refazer K-Means.

Execução: OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
    .venv/bin/python scripts/visualizar_tsne_documentos.py
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
from collections import Counter
from pathlib import Path

os.environ.setdefault("MPLBACKEND", "Agg")
os.environ.setdefault("MPLCONFIGDIR", "/tmp/pln-matplotlib-cache")

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from sklearn import __version__ as sklearn_version
from sklearn.manifold import TSNE

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "curadoria/analise_embeddings"
CLUSTER = BASE / "clusterizacao_exploratoria"
OUT = BASE / "tsne_exploratorio"
SEED = 20261018
PERPLEXITY = 30.0
COLORS = ("#4477AA", "#EE6677", "#228833", "#CCBB44")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def plot(xy: np.ndarray, labels: np.ndarray | None, stem: str) -> None:
    fig, ax = plt.subplots(figsize=(8.2, 6.4), constrained_layout=True)
    if labels is None:
        ax.scatter(xy[:, 0], xy[:, 1], s=46, color="#245a81", alpha=0.86,
                   edgecolors="white", linewidths=0.45)
        ax.set_title("t-SNE dos 120 Projetos de Lei — sem categorias")
    else:
        for cluster in range(4):
            mask = labels == cluster
            ax.scatter(xy[mask, 0], xy[mask, 1], s=46, color=COLORS[cluster],
                       alpha=0.86, edgecolors="white", linewidths=0.45,
                       label=f"Cluster {cluster} (n={int(mask.sum())})")
        ax.set_title("Mesmo t-SNE, colorido pelo K-Means existente")
        ax.legend(frameon=False, loc="best", fontsize=9)
    ax.set(xlabel="t-SNE 1", ylabel="t-SNE 2")
    ax.grid(alpha=0.16)
    fig.savefig(OUT / f"{stem}.png", dpi=180)
    fig.savefig(OUT / f"{stem}.svg", metadata={"Date": None})
    plt.close(fig)


def main() -> None:
    vector_path = BASE / "vetores_documentos_l2.npy"
    order_path = BASE / "ordem_documentos.csv"
    assignment_path = CLUSTER / "atribuicoes_documentos.csv"
    baseline = json.loads((BASE / "parametros_resultados.json").read_text(encoding="utf-8"))
    cluster_config = json.loads((CLUSTER / "configuracao_resultados.json").read_text(encoding="utf-8"))
    vector_hash = sha256(vector_path)
    if vector_hash != baseline["document_vector_file_sha256"] or vector_hash != cluster_config["input_vector_sha256"]:
        raise ValueError("Vetores diferem dos arquivos usados em PCA/UMAP/K-Means")
    vectors = np.load(vector_path, allow_pickle=False)
    if vectors.shape != (120, 1536) or vectors.dtype.kind != "f":
        raise ValueError(f"Formato inesperado dos vetores: {vectors.shape}, {vectors.dtype}")
    if not np.isfinite(vectors).all() or not np.allclose(np.linalg.norm(vectors, axis=1), 1.0, atol=1e-6):
        raise ValueError("Vetores não finitos ou sem normalização L2")

    order = rows(order_path)
    assignments = rows(assignment_path)
    ids = [row["document_id"] for row in order]
    if (len(ids) != 120 or len(set(ids)) != 120 or ids != sorted(ids)
            or any(int(row["row_index"]) != i for i, row in enumerate(order))):
        raise ValueError("Ordem dos 120 document_id inválida ou desalinhada")
    if (len(assignments) != 120 or
            any(row["document_id"] != ids[i] or int(row["row_index"]) != i
                for i, row in enumerate(assignments))):
        raise ValueError("Atribuições K-Means desalinhadas dos vetores")
    labels = np.array([int(row["cluster"]) for row in assignments], dtype=np.int8)
    counts = Counter(labels.tolist())
    if (cluster_config["chosen_k"] != 4 or sorted(counts) != list(range(4))
            or [counts[i] for i in range(4)] != cluster_config["chosen_cluster_sizes"]):
        raise ValueError("IDs ou tamanhos dos clusters diferem da configuração validada")

    # O ajuste recebe exclusivamente a matriz original 1536D. Rótulos entram só no segundo gráfico.
    model = TSNE(
        n_components=2, perplexity=PERPLEXITY, metric="cosine", init="pca",
        random_state=SEED, learning_rate=50.0, early_exaggeration=12.0,
        max_iter=1000, n_iter_without_progress=300, min_grad_norm=1e-7,
        method="barnes_hut", angle=0.5, n_jobs=1,
    )
    xy = model.fit_transform(vectors)
    if xy.shape != (120, 2) or not np.isfinite(xy).all():
        raise ValueError("Projeção t-SNE inválida")
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "coordenadas_tsne.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(("row_index", "document_id", "tsne_1", "tsne_2"))
        for i, doc_id in enumerate(ids):
            writer.writerow((i, doc_id, f"{xy[i, 0]:.10f}", f"{xy[i, 1]:.10f}"))

    plt.rcParams["svg.hashsalt"] = "pln-tsne-20261018"
    plot(xy, None, "tsne_documentos")
    plot(xy, labels, "tsne_clusters")
    config = {
        "input_vectors": "curadoria/analise_embeddings/vetores_documentos_l2.npy",
        "input_vectors_sha256": vector_hash,
        "document_order": "curadoria/analise_embeddings/ordem_documentos.csv",
        "document_order_sha256": sha256(order_path),
        "cluster_assignments_for_color_only": "curadoria/analise_embeddings/clusterizacao_exploratoria/atribuicoes_documentos.csv",
        "cluster_assignments_sha256": sha256(assignment_path),
        "n_documents": len(ids), "input_dimension": vectors.shape[1],
        "method": "t-SNE on original L2-normalized document vectors",
        "n_components": 2, "perplexity": PERPLEXITY, "metric": "cosine",
        "init": "pca", "random_state": SEED, "learning_rate": 50.0,
        "early_exaggeration": 12.0, "max_iter": 1000,
        "n_iter_without_progress": 300, "min_grad_norm": 1e-7,
        "optimization_method": "barnes_hut", "angle": 0.5, "n_jobs": 1,
        "kl_divergence": float(model.kl_divergence_),
        "scikit_learn_version": sklearn_version, "numpy_version": np.__version__,
        "matplotlib_version": matplotlib.__version__,
        "coordinates_sha256": sha256(OUT / "coordenadas_tsne.csv"),
        "cluster_sizes_for_color_only": {str(i): counts[i] for i in range(4)},
    }
    (OUT / "configuracao_resultados.json").write_text(
        json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    report = f"""# t-SNE exploratório dos embeddings documentais

Foram projetados **120 vetores documentais L2 de 1.536 dimensões** já existentes, com uma linha por `document_id` em `ordem_documentos.csv`. Os hashes dos vetores e o alinhamento com as atribuições K-Means foram conferidos antes da execução. Nenhum tema oficial, tema de coleta ou rótulo de cluster participou do ajuste.

## Parâmetros

`scikit-learn {sklearn_version}`; t-SNE 2D; `metric=cosine`; `perplexity=30` (vizinhança local moderada para 120 documentos); `init=pca`; `random_state={SEED}`; `learning_rate=50`; `early_exaggeration=12`; `max_iter=1000`; `method=barnes_hut`; `angle=0.5`; `n_jobs=1`. A execução recomenda `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1`. Divergência KL final: **{model.kl_divergence_:.6f}**. Os parâmetros completos, versões e hashes estão em [configuracao_resultados.json](configuracao_resultados.json).

## Visualizações e leitura

- [Sem categorias](tsne_documentos.png) ([SVG](tsne_documentos.svg)): somente a geometria projetada.
- [Mesmas coordenadas, coloridas pelos quatro clusters K-Means existentes](tsne_clusters.png) ([SVG](tsne_clusters.svg)): cores aplicadas depois do ajuste; tamanhos 32, 30, 29 e 29. [Coordenadas por documento](coordenadas_tsne.csv).

O t-SNE tenta preservar relações de vizinhança local do espaço original. Posições absolutas, orientação, distâncias entre regiões e tamanhos aparentes dos grupos na figura não têm interpretação métrica direta. Separação visual não prova clusters nem valida seus nomes temáticos; esses grupos vêm de outro método, aplicado previamente em 1.536 dimensões. O t-SNE é uma visualização complementar ao [PCA e UMAP](../relatorio.md), sem substituir a análise quantitativa nos vetores originais.

## Reprodução

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python scripts/visualizar_tsne_documentos.py
```
"""
    (OUT / "relatorio.md").write_text(report, encoding="utf-8")
    print(f"120 documentos; t-SNE 2D; KL={model.kl_divergence_:.6f}; artefatos em {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
