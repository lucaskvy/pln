# Projeto de PLN — análise semântica de Projetos de Lei

**Demonstração do corpus, indexação vetorial, extração de entidades e descoberta de agrupamentos temáticos**

## Visão geral

O projeto investiga como técnicas de Processamento de Linguagem Natural (PLN) permitem **organizar, recuperar e comparar semanticamente Projetos de Lei (PLs)** da Câmara dos Deputados.

Foram selecionados **120 PDFs de 2021 a 2025**, distribuídos igualmente entre quatro temas de coleta: **Educação, Saúde, Meio Ambiente e Segurança Pública** (30 documentos por tema). Os textos foram extraídos, divididos em chunks, transformados em vetores e armazenados no **Qdrant**. Em seguida, os documentos foram analisados com técnicas de redução de dimensionalidade e **K-Means**, para comparar os grupos encontrados com as classificações previamente conhecidas.

O ponto de investigação é: **os documentos se organizam por semelhança semântica de forma compatível com os temas da fonte? E o que os documentos que atravessam esses temas revelam?**

| Indicador | Resultado |
|---|---:|
| PDFs distintos | **120** |
| Chunks de texto indexados | **1.289** |
| Modelo de embeddings densos | `text-embedding-3-small` |
| Dimensões por vetor denso | **1.536** |
| Coleções Qdrant | **5** (original + 4 derivadas) |
| Agrupamentos documentais | **4** |
| Concordância descritiva com os temas de coleta | **111/120 (92,5%)** |
| Silhouette cosseno do K-Means (k=4) | **0,1918** |
| Golden set ampliado, só busca (45 perguntas) | MRR por trecho: densa 0,62, léxica 0,74, híbrida 0,70 |
| Golden set do chat RAG (3 perguntas × 5 coleções) | **10/15** certas; MRR 1,00 por documento e 0,66 por trecho |

### Sequência da demonstração

| Etapa | Evidência exibida |
|---|---|
| **1 — Corpus** | Manifesto e critérios de seleção dos 120 PDFs |
| **2 — Indexação** | Coleção original, texto e metadados de um chunk no Qdrant |
| **3 — Análise** | PCA/UMAP/t-SNE, métricas de k e resultado do K-Means |
| **4 — Coleções** | Quatro coleções derivadas e contagens de pontos |
| **5 — Filtros** | Projetos que mudaram de tema predominante no cluster |
| **6 — Entidades** | GLiNER e resultados reais da busca esparsa |
| **7 — Golden set** | 15 perguntas ao chat RAG, Recall@K/MRR e prints de acertos e erros ([relatório](curadoria/golden_set_rag/relatorio_golden_set.pdf)) |
| **8 — Conclusões** | Evidências, limitações e trabalho futuro |

---

## 1. Corpus e decisões de curadoria

**Fonte:** PDFs originais da Câmara dos Deputados, com identificação da proposição, URL, autoria, ano e classificações temáticas oficiais.

A seleção adotou uma amostra equilibrada entre quatro áreas. Cada PDF aparece uma única vez, mesmo quando a proposição possui vários temas oficiais. Isso facilita a comparação posterior, mas **introduz um recorte temático prévio**: a análise não pretende provar que esses são os únicos quatro temas naturais da legislação brasileira.

**Evidências no repositório:**

- [Metodologia de seleção](curadoria/metodologia_corpus.md) — critérios de inclusão e exclusão.
- [Manifesto canônico dos 120 PDFs](curadoria/manifesto_corpus.csv) — inventário e metadados.
- [Relatório de qualidade](curadoria/qualidade_corpus.md) — verificações realizadas na curadoria.

## 2. Do PDF ao Qdrant: preparação e indexação

```text
120 PDFs da Câmara
        │
        ▼
Extração do texto por página
        │
        ▼
Chunking: 1.000 caracteres, sobreposição de 200
        │
        ├───────────────┐
        ▼               ▼
Embeddings densos    Vetores esparsos
(OpenAI, 1536D)      (representação lexical)
        │               │
        └───────┬───────┘
                ▼
  Qdrant: pln_legislacao_corpus
   1.289 chunks + 1 ponto de controle
```

**Por que dividir em chunks?** Para representar e recuperar passagens dos PDFs sem depender de um único vetor para todo o documento. Cada chunk mantém metadados que permitem localizar a proposição e a página de origem.

**Dois tipos de representação:**

- **`dense`:** vetor semântico de 1.536 dimensões, utilizado para similaridade vetorial.
- **`sparse`:** representação lexical baseada nos termos dos chunks e sua ponderação, utilizada na busca esparsa. **Não foi construída exclusivamente a partir de entidades do GLiNER.**

O [script de ingestão](scripts/ingerir_corpus.py) utiliza o manifesto, valida caminhos e hashes SHA-256 e conserva a referência à página. A ingestão foi realizada em 12 lotes e validada sem duplicações em uma nova execução.

[Relatório de ingestão e auditoria](curadoria/relatorio_ingestao_completa.md)

### Demonstração 1 — inspecionar a coleção original

Acesse o [dashboard local do Qdrant](http://127.0.0.1:6333/dashboard) → **Collections** → `pln_legislacao_corpus` → **Points**.

Observe um ponto de texto (não o ponto de controle ID `0`). No payload, os campos permitem localizar e interpretar o conteúdo:

| Campo | Significado |
|---|---|
| `document_id` / `proposicao` | Identificação do PDF e do Projeto de Lei |
| `tema_coleta` | Área utilizada para selecionar o PDF |
| `temas_oficiais` | Todas as classificações temáticas registradas na fonte |
| `page_number` / `chunk_index` | Página e posição do trecho no documento |
| `content` | Texto indexado no chunk |
| `sha256` / `url_pdf` | Rastreabilidade do arquivo e da fonte |
| `dense` / `sparse` | Representações vetoriais consultáveis |

A coleção contém **1.290 pontos**, sendo **1.289 chunks** e **um ponto de controle**. O campo `document_count=0` desse ponto de controle ficou desatualizado; os relatórios de auditoria confirmaram **120 documentos distintos**.

## 3. Da semântica dos chunks à descoberta de clusters

A indexação é feita por *chunk*, mas a análise temática utiliza o **PDF como unidade de observação**.

```text
1.289 vetores densos dos chunks
                │
                ▼
Agrupar os chunks por document_id
                │
                ▼
Média dos vetores de cada PDF + normalização L2
                │
                ▼
120 vetores documentais de 1.536 dimensões
                │
        ┌───────┴────────┐
        ▼                ▼
 PCA / UMAP / t-SNE    K-Means (k = 2...8)
 visualização 2D       vetores originais 1536D
        │                │
        └────────┬───────┘
                 ▼
Interpretar os resultados e comparar,
SOMENTE DEPOIS, com os temas de coleta
                 │
                 ▼
Criar coleções Qdrant para cada cluster
```

A **média dos vetores dos chunks** é uma representação inicial (*baseline*) de cada PDF. Ela permite comparar os 120 documentos, mas pode ser influenciada por trechos repetidos e pela linguagem jurídica padronizada.

**Os temas de coleta não foram usados como entrada do PCA, UMAP, t-SNE ou K-Means.** O K-Means também **não foi aplicado às coordenadas em 2D**: foi ajustado nos vetores documentais originais.

### Visualizações exploratórias

| Técnica | Objetivo da visualização | Resultado / cautela |
|---|---|---|
| **PCA** | Examinar as maiores direções de variação linear | As duas primeiras componentes explicam **18,57%** da variância |
| **UMAP** | Observar vizinhanças e regiões de maior concentração | Distâncias e separações em 2D não provam a existência de clusters |
| **t-SNE** | Inspecionar relações locais por outra projeção | Usou perplexidade 30 e seed fixa; a aparência depende dos parâmetros |

**Abrir as figuras:** [PCA sem temas](curadoria/analise_embeddings/pca_documentos.png) · [UMAP sem temas](curadoria/analise_embeddings/umap_documentos.png) · [UMAP colorido pelos clusters](curadoria/analise_embeddings/clusterizacao_exploratoria/umap_clusters.png) · [t-SNE sem categorias](curadoria/analise_embeddings/tsne_exploratorio/tsne_documentos.png) · [t-SNE por clusters](curadoria/analise_embeddings/tsne_exploratorio/tsne_clusters.png).

### K-Means: seleção do número de grupos

Foram testados valores de `k` entre 2 e 8, com `random_state=20261018` e `n_init=20`. O ajuste utilizou a geometria euclidiana dos vetores normalizados; a comparação dos resultados utilizou **silhouette cosseno**.

| k | Silhouette cosseno |
|---:|---:|
| 2 | 0,1316 |
| 3 | 0,1645 |
| **4** | **0,1918** |
| 5 | 0,1722 |
| 6 | 0,1648 |
| 7 | 0,1643 |
| 8 | 0,1518 |

**`k=4` foi escolhido porque apresentou a maior silhouette no intervalo testado**, produzindo quatro grupos de tamanhos próximos. A silhouette de **0,1918** é modesta: indica uma organização exploratória, **não fronteiras semânticas perfeitamente separadas**.

**Evidências:** [script do K-Means](scripts/clusterizar_documentos.py) · [métricas por k](curadoria/analise_embeddings/clusterizacao_exploratoria/metricas_k2_k8.csv) · [atribuições dos documentos](curadoria/analise_embeddings/clusterizacao_exploratoria/atribuicoes_documentos.csv) · [relatório de clusterização](curadoria/analise_embeddings/clusterizacao_exploratoria/relatorio.md).

## 4. Coleções temáticas derivadas no Qdrant

O K-Means atribuiu **um cluster a cada PDF**. Depois do agrupamento, os chunks de cada documento foram copiados para a coleção correspondente, **preservando textos, IDs, metadados e vetores densos/esparsos**. A coleção original permanece intacta e não houve novas chamadas de embeddings.

### Demonstração 2 — comparar as coleções

No dashboard → **Collections**, abra as quatro coleções:

| Coleção | PDFs | Pontos/chunks | Tema predominante interpretado |
|---|---:|---:|---|
| `pln_cluster_0_saude` | 32 | 308 | Saúde |
| `pln_cluster_1_seguranca` | 30 | 308 | Segurança Pública |
| `pln_cluster_2_meio_ambiente` | 29 | 401 | Meio Ambiente |
| `pln_cluster_3_educacao` | 29 | 272 | Educação |
| **Total das derivadas** | **120** | **1.289** | Cada PDF pertence a um cluster |

Os nomes são **interpretações posteriores**, e não rótulos utilizados pelo algoritmo. As coleções derivadas contêm cópias dos chunks da coleção original; portanto, somar seus pontos aos da original **não representa novos documentos**.

[Relatório de materialização e validação das coleções](curadoria/analise_embeddings/clusterizacao_exploratoria/relatorio_colecoes_qdrant.md)

## 5. Filtros: demonstrando temas de coleta e grupos descobertos

O Qdrant permite filtrar pontos por **metadados**. Isso é diferente de uma busca por similaridade vetorial: um filtro seleciona pontos cuja informação no payload atende a uma condição.

Os exemplos abaixo mostram o método REST `POST /collections/.../points/scroll` e seu corpo JSON, para uso na área **Console** do Qdrant ou em um cliente REST. O formato de entrada pode variar conforme a interface; os campos e valores `tema_coleta` aparecem nos payloads da coleção.

### Demonstração 3 — selecionar chunks de Educação na coleção original

```http
POST /collections/pln_legislacao_corpus/points/scroll
Content-Type: application/json

{
  "filter": {
    "must": [
      {"key": "tema_coleta", "match": {"value": "educacao"}}
    ]
  },
  "limit": 3,
  "with_payload": true,
  "with_vector": false
}
```

**Resultado esperado:** até três chunks de PLs que entraram no corpus pela categoria Educação. O filtro consulta o tema **conhecido na coleta**, sem usar os clusters.

### Demonstração 4 — Educação na coleta, Meio Ambiente no cluster

```http
POST /collections/pln_cluster_2_meio_ambiente/points/scroll
Content-Type: application/json

{
  "filter": {
    "must": [
      {"key": "tema_coleta", "match": {"value": "educacao"}}
    ]
  },
  "limit": 5,
  "with_payload": true,
  "with_vector": false
}
```

**Caso esperado: PL 2949/2021.** O projeto propõe atividades escolares sobre descarte correto de lixo, especialmente eletrônico. Foi selecionado na área de **Educação**, mas atribuído ao cluster interpretado como **Meio Ambiente**. Seus temas oficiais incluem ambas as áreas.

O resultado mostra uma **interseção temática plausível**, não um erro automático do K-Means. A localização na coleção prova a **atribuição armazenada**; a ementa e os trechos do PDF sustentam a **interpretação**.

### Demonstração 5 — Saúde na coleta, Educação no cluster

```http
POST /collections/pln_cluster_3_educacao/points/scroll
Content-Type: application/json

{
  "filter": {
    "must": [
      {"key": "tema_coleta", "match": {"value": "saude"}}
    ]
  },
  "limit": 5,
  "with_payload": true,
  "with_vector": false
}
```

**Caso esperado: PL 3998/2025.** Trata de despesas com serviços relacionados à saúde visual, neurodivergência e acessibilidade de alunos da educação básica. Foi coletado em **Saúde**, mas ficou no cluster de **Educação**; a classificação oficial também reconhece as duas áreas.

**Fonte das atribuições:** [CSV com cluster por PDF](curadoria/analise_embeddings/clusterizacao_exploratoria/atribuicoes_documentos.csv). **Fonte do conteúdo:** [manifesto](curadoria/manifesto_corpus.csv) e [evidências textuais](curadoria/analise_embeddings/relacoes_semanticas/evidencias_pares.md).

## 6. Comparação com os temas conhecidos: o que os resultados significam?

Somente **depois** da clusterização, cada grupo foi comparado com o tema de coleta predominante.

| Cluster | PDFs no grupo | Tema predominante | PDFs do tema predominante |
|---:|---:|---|---:|
| 0 | 32 | Saúde | 29 |
| 1 | 30 | Segurança | 27 |
| 2 | 29 | Meio Ambiente | 28 |
| 3 | 29 | Educação | 27 |
| **Total** | **120** | — | **111 (92,5%)** |

- **111 documentos** ficaram em clusters cujo tema predominante coincide com o seu tema de coleta.
- **9 documentos** foram atribuídos a clusters de outra área predominante; **6 desses 9** também possuem, entre seus temas oficiais, a área do cluster de destino.
- A concordância é **descritiva** e não é acurácia de um classificador nem validação independente: o corpus foi selecionado previamente com quatro grandes áreas.

Outros exemplos úteis para compreender limites da representação:

| Par de PLs | Similaridade cosseno | Leitura dos assuntos |
|---|---:|---|
| PL 4780/2024 × PL 142/2025 | **0,9188** | Ambos tratam de adaptações do Enem para estudantes com TEA |
| PL 476/2021 × PL 4454/2021 | **0,7913** | Assuntos centrais distintos; a proximidade pode refletir linguagem jurídica ou termos compartilhados |

**Similaridade elevada não significa equivalência entre propostas.** A análise de vizinhos ajuda a verificar quando o espaço vetorial aproxima documentos substantivamente relacionados e quando a redação legislativa pode interferir.

[Relatório dos vizinhos documentais](curadoria/analise_embeddings/relacoes_semanticas/relatorio_relacoes_semanticas.md) · [Ementas e trechos de 12 pares](curadoria/analise_embeddings/relacoes_semanticas/evidencias_pares.md) · [Representantes de cada cluster](curadoria/analise_embeddings/clusterizacao_exploratoria/representantes_clusters.csv).

## 7. GLiNER: extração de entidades e busca esparsa

Além da análise por embeddings densos, foi demonstrado um fluxo de **reconhecimento de entidades nomeadas (NER)** seguido de recuperação lexical no Qdrant:

```text
Chunk real do corpus
        ↓
GLiNER identifica uma entidade
        ↓
Entidade usada como texto de consulta
        ↓
Codificador esparso lexical da indexação
        ↓
Busca no Qdrant → chunks recuperados com score
```

**Demonstração reproduzível:**

```bash
docker compose --profile gliner up -d --no-deps gliner-bert
.venv/bin/python scripts/demo_gliner_busca_esparsa.py
```

| Entidade identificada pelo GLiNER | Primeiro resultado registrado | Score esparso |
|---|---|---:|
| Programa Nacional de Imunizações | PL 5980/2023 | 22,5997 |
| Programa Pé de Meia | PL 163/2025 | 16,4690 |

Os vetores esparsos armazenados foram gerados a partir do **texto integral dos chunks**, e o GLiNER apenas forneceu termos para as consultas desse teste. A busca é **lexical**, podendo recuperar textos sobre outras entidades com palavras em comum. Os scores **não são porcentagens nem métricas de acerto do NER**.

Nos pilotos, o BERTimbau também apresentou fragmentações em nomes e siglas. Há um conjunto de avaliação NER preparado com 24 chunks de desenvolvimento e 24 reservados para avaliação final, ainda sem anotação humana.

[Relatório da demonstração GLiNER + busca](curadoria/relatorio_demo_gliner_busca_esparsa.md) · [Script da demonstração](scripts/demo_gliner_busca_esparsa.py) · [Guia de anotação NER](curadoria/guia_anotacao_ner.md).

## 8. Resultados, limites e próximos passos

### Resultados já reproduzidos

- Corpus curado de 120 PDFs com rastreabilidade para a fonte.
- Ingestão auditada de 1.289 chunks no Qdrant, com representações densas e esparsas.
- PCA, UMAP, t-SNE e estudo de vizinhos usando 120 vetores documentais.
- K-Means exploratório com quatro grupos e coleções Qdrant correspondentes, sem novos embeddings.
- Demonstração pontual de entidades identificadas pelo GLiNER e consulta esparsa lexical.
- Avaliação do chat RAG com golden set de 15 perguntas, 3 por coleção ([relatório](curadoria/golden_set_rag/relatorio_golden_set.pdf)): 10/15 certas. A busca acha o PL certo (MRR por documento 1,00), mas nem sempre o trecho com a resposta (Recall@3 por trecho 0,70; MRR por trecho 0,66).
- Golden set ampliado para 45 perguntas (9 por coleção) para comparar as buscas densa, léxica e híbrida. A léxica foi melhor com números de lei (MRR por documento 0,92 contra 0,62), e a densa e a híbrida foram melhores com paráfrases (1,00 contra 0,76). A híbrida foi a mais equilibrada por documento (MRR 0,96) e superou a densa por trecho (0,70 contra 0,62).

### Limitações e continuidade

- A seleção prévia de quatro temas pode favorecer a correspondência dos clusters com as áreas conhecidas.
- A silhouette cosseno (**0,1918**) indica separação geométrica limitada.
- A média de chunks pode ser influenciada por trechos repetidos e linguagem legislativa comum.
- Visualizações em duas dimensões **não comprovam**, sozinhas, a existência de grupos naturais.
- A avaliação humana dos 12 pares está em andamento (um par preliminar). O Golden Set de NER foi selecionado e tem uma [pré-anotação declarada por LLM](curadoria/preanotacao_ner_llm/README.md), que ainda precisa de revisão humana.
- O NER não foi validado em todo o corpus. As coleções derivadas não têm o ponto de controle ID `0`; para a busca densa funcionar nelas, o backend agora deduz o modelo pela dimensão do vetor.
- As respostas do chat RAG foram avaliadas em 15 perguntas, e a busca em 45, dentro da faixa de 30 a 50 consultas que a aula recomenda para começar. Com 6 a 12 perguntas por categoria, as diferenças por categoria são indicativas. O LLM usa temperatura 0,7, então as respostas variam entre rodadas.

**Síntese:** o projeto evidencia um processo reproduzível de **curadoria → indexação → representação semântica → agrupamento → análise crítica dos resultados**. A forte associação com os temas de coleta é um achado exploratório; os casos divergentes e as avaliações humanas pendentes orientam o aprofundamento da análise.
