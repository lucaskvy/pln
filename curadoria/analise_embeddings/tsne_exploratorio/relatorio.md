# t-SNE exploratório dos embeddings documentais

Foram projetados **120 vetores documentais L2 de 1.536 dimensões** já existentes, com uma linha por `document_id` em `ordem_documentos.csv`. Os hashes dos vetores e o alinhamento com as atribuições K-Means foram conferidos antes da execução. Nenhum tema oficial, tema de coleta ou rótulo de cluster participou do ajuste.

## Parâmetros

`scikit-learn 1.9.1`; t-SNE 2D; `metric=cosine`; `perplexity=30` (vizinhança local moderada para 120 documentos); `init=pca`; `random_state=20261018`; `learning_rate=50`; `early_exaggeration=12`; `max_iter=1000`; `method=barnes_hut`; `angle=0.5`; `n_jobs=1`. A execução recomenda `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1`. Divergência KL final: **0.371805**. Os parâmetros completos, versões e hashes estão em [configuracao_resultados.json](configuracao_resultados.json).

## Visualizações e leitura

- [Sem categorias](tsne_documentos.png) ([SVG](tsne_documentos.svg)): somente a geometria projetada.
- [Mesmas coordenadas, coloridas pelos quatro clusters K-Means existentes](tsne_clusters.png) ([SVG](tsne_clusters.svg)): cores aplicadas depois do ajuste; tamanhos 32, 30, 29 e 29. [Coordenadas por documento](coordenadas_tsne.csv).

O t-SNE tenta preservar relações de vizinhança local do espaço original. Posições absolutas, orientação, distâncias entre regiões e tamanhos aparentes dos grupos na figura não têm interpretação métrica direta. Separação visual não prova clusters nem valida seus nomes temáticos; esses grupos vêm de outro método, aplicado previamente em 1.536 dimensões. O t-SNE é uma visualização complementar ao [PCA e UMAP](../relatorio.md), sem substituir a análise quantitativa nos vetores originais.

## Reprodução

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python scripts/visualizar_tsne_documentos.py
```
