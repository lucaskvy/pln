# Demonstração do projeto de PLN — 5 a 10 minutos

## 1. Objetivo e corpus (1 min)

Investigar recuperação e organização semântica de Projetos de Lei (PLs) em português. O [manifesto canônico](curadoria/manifesto_corpus.csv) reúne **120 PDFs da Câmara dos Deputados (2021–2025)**: 30 selecionados por Educação, Saúde, Meio Ambiente e Segurança Pública. Um PL aparece uma só vez, mesmo quando possui vários temas oficiais. A seleção e as exclusões estão na [metodologia](curadoria/metodologia_corpus.md) e no [relatório de qualidade](curadoria/qualidade_corpus.md).

## 2. Pipeline executado (2 min)

`PDFs → texto por página → chunks de 1.000 caracteres com sobreposição de 200 → embeddings OpenAI text-embedding-3-small → Qdrant`

Os PDFs não são versionados (`data/`); [`scripts/baixar_corpus_manifesto.py`](scripts/baixar_corpus_manifesto.py) os baixa das URLs do manifesto e confere o SHA-256. O [script de ingestão](scripts/ingerir_corpus.py) lê exclusivamente o manifesto, confere caminhos e SHA-256, preserva a página e usa `enhance=False`. IDs UUIDv5 e conferência dos pontos existentes permitem retomada sem duplicação. A ingestão completa foi executada em 12 lotes; a [auditoria final](curadoria/relatorio_ingestao_completa.md) registrou **120 PDFs, 1.289 chunks e 1.290 pontos**, contando o ponto de controle ID `0`. Uma reexecução reconheceu todos os documentos como completos sem solicitar novos embeddings.

**Coleção original:** `pln_legislacao_corpus`. Cada chunk tem vetor denso `dense` de **1.536 dimensões** com distância cosseno e vetor `sparse` para busca lexical. O payload preserva ID/proposição, nome e caminho relativo do PDF, URL, tema de seleção, todos os temas oficiais, ano, autor, SHA-256, página, índice do chunk, texto e versão de processamento. O ponto ID `0` é metadado, não um chunk. Seu campo `document_count=0` está desatualizado; a contagem auditada é de **120 documentos**.

**Coleções exploratórias por cluster:** `pln_cluster_0_saude` (32 PDFs/308 chunks), `pln_cluster_1_seguranca` (30/308), `pln_cluster_2_meio_ambiente` (29/401) e `pln_cluster_3_educacao` (29/272). Elas reutilizam os pontos e vetores existentes, sem o ID `0`; os nomes dos temas são interpretações, não classificações oficiais. Veja o [relatório da transferência e validação](curadoria/analise_embeddings/clusterizacao_exploratoria/relatorio_colecoes_qdrant.md).

## 3. Qdrant local (1 min)

Na raiz do repositório, com o `.env` local já configurado:

```bash
docker compose config --quiet
docker compose up -d qdrant
docker compose ps qdrant
curl -fsS http://127.0.0.1:6333/readyz
```

Abra `http://127.0.0.1:6333/dashboard` e compare a coleção original às quatro coleções por cluster. A [configuração Compose](docker-compose.yml) restringe as portas 6333/6334 a `127.0.0.1`, usa autenticação e persiste os dados em `volumes/qdrant/`. Não exiba a chave do `.env`. O backend do professor oferece busca densa/léxica/híbrida em [src/vector_store.py](src/vector_store.py) e `POST /api/search` em [app.py](app.py); uma busca densa com **nova consulta textual** gera embedding via OpenAI. Ela depende do ponto ID `0` para identificar o modelo e, portanto, não foi validada nas coleções derivadas sem esse ponto. A auditoria de ingestão já documenta uma recuperação com vetor armazenado na coleção original, sem nova chamada paga.

Se for necessário mostrar a interface do template, inicie-a **antes** da apresentação; pelo `depends_on`, o Compose também sobe n8n e PostgreSQL. O serviço NER é opcional e usa o profile `gliner` (limite configurado de 4 GB de RAM):

```bash
docker compose up -d rag-demo-app
docker compose ps rag-demo-app qdrant n8n postgres
docker compose --profile gliner up -d --no-deps gliner-bert
docker compose --profile gliner ps gliner-bert
```

## 4. Resultados para mostrar (3 min)

| Etapa executada | Abrir na apresentação | Resultado essencial |
|---|---|---|
| PCA e UMAP, sem temas como entrada | [PCA](curadoria/analise_embeddings/pca_documentos.png), [UMAP](curadoria/analise_embeddings/umap_documentos.png), [relatório](curadoria/analise_embeddings/relatorio.md) | Um vetor por PDF: média dos chunks e normalização L2. PCA 2D explica **18,57%** da variância. |
| t-SNE complementar | [Sem categorias](curadoria/analise_embeddings/tsne_exploratorio/tsne_documentos.png), [colorido pelos clusters](curadoria/analise_embeddings/tsne_exploratorio/tsne_clusters.png), [relatório e parâmetros](curadoria/analise_embeddings/tsne_exploratorio/relatorio.md) | Mesmos 120 vetores documentais, sem temas ou clusters no ajuste; perplexidade 30 e seed fixa. As cores são sobrepostas às coordenadas depois da redução. |
| Vizinhos em 1.536D | [Relatório](curadoria/analise_embeddings/relacoes_semanticas/relatorio_relacoes_semanticas.md), [12 pares para revisão](curadoria/analise_embeddings/relacoes_semanticas/pares_para_revisao.csv) | **521/600 (86,8%)** vínculos aos cinco vizinhos são do mesmo tema de coleta; **79** cruzam temas. |
| K-Means nos vetores originais | [Métricas](curadoria/analise_embeddings/clusterizacao_exploratoria/metricas_k2_k8.csv), [PCA colorido](curadoria/analise_embeddings/clusterizacao_exploratoria/pca_clusters.png), [UMAP colorido](curadoria/analise_embeddings/clusterizacao_exploratoria/umap_clusters.png), [relatório](curadoria/analise_embeddings/clusterizacao_exploratoria/relatorio.md) | Teste `k=2…8`, seed fixa e `n_init=20`; **k=4** teve a maior silhouette cosseno (**0,1918**), com grupos de 32, 30, 29 e 29 PDFs. Os temas foram comparados **depois** do agrupamento. [Representantes e ementas](curadoria/analise_embeddings/clusterizacao_exploratoria/representantes_clusters.csv). |
| NER piloto | [Primeiro piloto](curadoria/relatorio_ner_piloto.md), [segunda iteração](curadoria/relatorio_ner_iteracao2.md), [guia de anotação](curadoria/guia_anotacao_ner.md) | BERTimbau/GLiNER foram testados em **12 PDFs / 114 chunks**; fragmentação e falsos positivos motivaram revisão humana antes da escala completa. |
| **Golden set do RAG (entrega final)** | [Relatório PDF](curadoria/golden_set_rag/relatorio_golden_set.pdf), [golden set](curadoria/golden_set_rag/golden_set_perguntas.json), [resultados](curadoria/golden_set_rag/resultados.csv), [prints](curadoria/golden_set_rag/prints/) | 3 perguntas por collection (15 no total), feitas ao chat RAG (`/api/chat`, `gpt-4o-mini`). **10/15 deram certo.** O PL esperado veio entre os 3 trechos do contexto em 15/15; os 5 erros vêm de trechos certos que ficaram fora do contexto, de chunks que cortam artigos e de PDFs sem o número do PL no cabeçalho. |
| GLiNER + busca esparsa | [Relatório com resultados reais](curadoria/relatorio_demo_gliner_busca_esparsa.md), [script somente leitura](scripts/demo_gliner_busca_esparsa.py) | Duas entidades extraídas de chunks reais foram usadas como consultas lexicais no Qdrant, com rankings e pontuações. Os vetores esparsos foram gerados do texto integral, não das entidades. |

Com `qdrant` e `gliner-bert` saudáveis, reproduza a demonstração NER + busca esparsa sem ligar a aplicação ou fazer chamadas pagas:

```bash
.venv/bin/python scripts/demo_gliner_busca_esparsa.py
```

## 5. Estado e próximos passos (1 min)

**Implementado e testado neste corpus:** coleta/validação de 120 PDFs, ingestão e auditoria dos 1.289 chunks, recuperação com vetor existente, PCA/UMAP/t-SNE documentais, vizinhos cosseno, K-Means exploratório, pilotos NER, demonstração local GLiNER + busca esparsa e avaliação do chat RAG com golden set de perguntas nas 5 collections, com Recall@K e MRR, mais um golden set ampliado de 45 perguntas que compara busca densa, léxica e híbrida ([relatório](curadoria/golden_set_rag/relatorio_golden_set.pdf)). Os scripts dessas análises ficam em [scripts/](scripts/).

**Preparado, ainda sem avaliação humana concluída:** [Golden Set NER](curadoria/guia_anotacao_ner.md), com 24 chunks de desenvolvimento e 24 de avaliação final ainda sem revisão humana. Os 48 chunks já têm uma [pré-anotação declarada por LLM](curadoria/preanotacao_ner_llm/README.md), que não é referência e não foi usada em métricas; [avaliação dos 12 pares](curadoria/analise_embeddings/relacoes_semanticas/avaliacao_humana_pares.csv), com apenas o par 01 preliminar. O processamento NER dos 1.289 chunks e a validação semântica dos clusters **não foram realizados**. O chat foi avaliado pelo caminho local do template (`/api/chat` sem n8n); upload e integrações n8n são recursos do template, não resultados avaliados neste corpus. Para a busca densa funcionar nas collections de cluster, sem o ponto ID 0, o backend agora deduz o modelo pela dimensão do vetor.

**Limites metodológicos:** os quatro temas orientaram a curadoria do corpus, portanto a concordância posterior dos clusters com eles não é validação independente. A média simples de chunks pode enfatizar trechos repetidos; a silhouette de 0,1918 é modesta e as projeções 2D, inclusive t-SNE, não provam categorias. A busca esparsa por entidade é lexical e pode retornar outros programas com palavras em comum. Próximo passo: revisar manualmente pares e documentos representativos, concluir as anotações NER e só então avaliar qualidade de recuperação e entidades com referência humana.
