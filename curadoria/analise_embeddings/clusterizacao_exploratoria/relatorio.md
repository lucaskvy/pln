# Clusterização exploratória dos 120 Projetos de Lei

## Método

K-Means padrão (`scikit-learn 1.9.1`) foi ajustado aos **120 vetores documentais originais, normalizados em L2, de 1536 dimensões**. As coordenadas PCA e UMAP não participaram da formação dos grupos. Foram testados `k=2,…,8`, `random_state=20261018`, `n_init=20`, `algorithm='lloyd'`, `max_iter=300` e `tol=1e-4`. A silhouette foi calculada com **distância cosseno** sobre todos os 120 vetores. O modelo usa distância euclidiana nos vetores L2, conforme o K-Means padrão. Os temas de coleta não entraram no ajuste, na escolha de k ou na silhouette.

## Métricas e escolha exploratória

| k | Silhouette cosseno | Tamanhos por ID de cluster | Menor grupo |
|---:|---:|---|---:|
| 2 | 0.1316 | 67, 53 | 53 |
| 3 | 0.1645 | 36, 52, 32 | 32 |
| 4 | 0.1918 | 32, 30, 29, 29 | 29 |
| 5 | 0.1722 | 15, 27, 30, 31, 17 | 15 |
| 6 | 0.1648 | 16, 28, 24, 24, 10, 18 | 10 |
| 7 | 0.1643 | 17, 24, 17, 6, 29, 20, 7 | 6 |
| 8 | 0.1518 | 9, 17, 29, 20, 15, 8, 16, 6 | 6 |

**Escolha exploratória: k=4.** Foi o maior valor de silhouette no intervalo testado (0.1918) e produziu grupos de 29 a 32 documentos. A escolha decorre da métrica e dos tamanhos, não do número de temas de coleta. O valor absoluto da silhouette é modesto; não indica fronteiras semânticas nítidas nem garante estabilidade fora desta configuração.

## Composição após a formação dos grupos

| Cluster | Tamanho | Educação | Meio Ambiente | Saúde | Segurança | Exemplares próximos ao centroide |
|---:|---:|---:|---:|---:|---:|---|
| 0 | 32 | 0 | 0 | 29 | 3 | PL 3134/2023, PL 2826/2022, PL 1574/2022 |
| 1 | 30 | 2 | 1 | 0 | 27 | PL 256/2023, PL 2791/2021, PL 4053/2025 |
| 2 | 29 | 1 | 28 | 0 | 0 | PL 6542/2025, PL 3313/2025, PL 3008/2022 |
| 3 | 29 | 27 | 1 | 1 | 0 | PL 2368/2021, PL 163/2025, PL 4126/2021 |

Os IDs dos clusters são arbitrários. A tabela compara o resultado pronto com o **tema de coleta**, que é uma variável da curadoria e pode coexistir com outros temas oficiais. Essa concordância é descritiva e não constitui validação independente. A [tabela de representantes](representantes_clusters.csv) traz os três documentos mais próximos de cada centroide no espaço original, suas distâncias e as **ementas integrais registradas no manifesto**; nenhum resumo foi gerado por modelo.

## Figuras

[PCA colorido](pca_clusters.png) · [UMAP colorido](umap_clusters.png). Ambos reutilizam as coordenadas já calculadas; versões SVG também foram salvas. As duas componentes do PCA existente explicam juntas 18.57% da variância. As cores mostram as atribuições em 1536D, não grupos extraídos das figuras.

## Interpretação preliminar e limites

As ementas dos representantes sugerem temas frequentes em cada grupo, e a tabela de composição mostra forte associação posterior com os temas de coleta. Isso é uma **hipótese para leitura humana**, não uma categoria semanticamente validada. K-Means impõe grupos exclusivos e depende de k, seed e geometria euclidiana; a silhouette foi medida em cosseno, portanto avalia outra noção de distância. O corpus foi selecionado por quatro temas oficiais, e a média simples dos chunks pode refletir texto legislativo padronizado ou repetido. As projeções 2D perdem informação e não comprovam separação no espaço original.

Para a apresentação, use os grupos como **organização exploratória dos embeddings**, mostre a silhouette e os tamanhos, e destaque que a leitura integral dos documentos e a avaliação humana ainda estão pendentes. Não foram alterados Qdrant, PDFs, embeddings, anotações humanas ou Golden Set de NER.

## Arquivos para reprodução

`metricas_k2_k8.csv`, `atribuicoes_documentos.csv`, `composicao_temas_coleta.csv`, `representantes_clusters.csv` e `configuracao_resultados.json`. Comando: `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python scripts/clusterizar_documentos.py`.

