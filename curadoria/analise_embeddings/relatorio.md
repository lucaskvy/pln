# Análise exploratória dos embeddings documentais

- **Fonte:** collection `pln_legislacao_corpus` em modo somente leitura; 1290 pontos lidos, 1 ponto de controle excluído e **1289 chunks** de **120 PDFs**.
- **Modelo/schema:** `text-embedding-3-small`, vetor `dense` de 1536 dimensões, distância `Cosine`; vetor esparso `sparse` presente e validado.
- **Integridade:** 0 divergências impeditivas; repetições exatas adicionais de vetores densos: 1. Os 27 campos de payload estão presentes nos 1289 chunks. As normas dos vetores densos variam de 0.99999999 a 1.00000001.
- **Chunks por PDF:** mínimo 4, Q1 6, mediana 9, Q3 12, máximo 35, média 10.74.
- **PCA:** PC1 9.55%, PC2 9.02%, soma 18.57% da variância dos vetores documentais normalizados.

## Método

Para cada PDF, calculou-se a média aritmética dos vetores densos de todos os seus chunks e, depois, a normalização L2. É um **baseline metodológico**: cada chunk recebe o mesmo peso, independentemente do tamanho ou da quantidade de informação. Documentos com muitos chunks podem ter contribuição maior de trechos repetidos, cabeçalhos e rodapés.

Os 120 vetores documentais foram reduzidos por `PCA(n_components=2, svd_solver='full')` e por `UMAP(n_components=2, n_neighbors=15, min_dist=0.1, metric='cosine', random_state=20261018, transform_seed=20261018, n_jobs=1)`. Nenhum tema oficial ou rótulo de coleta entrou na média, na normalização, no PCA ou no UMAP; todos os pontos têm a mesma cor. Os temas estão apenas em `metadados_documentos.csv` para comparação posterior.

## Observações e limites

O ponto de controle ID `0` tem vetor denso de norma 0 e declara `document_count=0`, enquanto o scroll validou **120** documentos. O campo diverge da contagem observada e não foi alterado.

No PDF de ID `2449728`, os chunks 2 e 5 têm o mesmo hash de conteúdo e vetor denso idêntico; sua repetição pesa duas vezes na média simples.

A variância das duas componentes do PCA informa quanta variação linear a figura mostra; não mede a qualidade dos temas nem demonstra agrupamentos. O UMAP enfatiza vizinhanças e suas distâncias 2D dependem dos parâmetros e da seed. Proximidade ou separação visual em 2D não prova a existência de clusters no espaço original. Nenhuma clusterização foi executada.

O scroll não é um snapshot transacional. A contagem antes e depois foi igual e os índices de chunk foram conferidos, mas uma substituição concorrente sem mudança na contagem não seria detectada apenas por essa checagem. Os valores SHA-256 dos PDFs registrados nos payloads foram comparados aos do manifesto; os bytes dos PDFs não foram reprocessados nesta etapa.

## Artefatos

- `pca_documentos.png`/`.svg` e `umap_documentos.png`/`.svg`: figuras sem cores temáticas.
- `coordenadas_documentos.csv`: posições 2D por `document_id`.
- `vetores_documentos_l2.npy` e `ordem_documentos.csv`: vetores de entrada e ordem das linhas.
- `metadados_documentos.csv`: temas e metadados, separados das projeções.
- `auditoria_qdrant.json` e `parametros_resultados.json`: schema, contagens, validações e versões.

**Próxima decisão humana:** confirmar se a média simples por chunk é o baseline desejado antes de comparar temas ou experimentar outras agregações.
