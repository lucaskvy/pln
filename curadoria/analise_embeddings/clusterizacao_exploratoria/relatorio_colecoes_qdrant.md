# Materialização dos clusters no Qdrant

Coleção de origem: `pln_legislacao_corpus`, lida sem operações de escrita. As quatro coleções abaixo foram criadas ou conferidas a partir dos chunks já armazenados; nenhum embedding foi gerado. O ponto de controle ID `0` foi excluído.

| Collection | PDFs | Pontos/chunks |
|---|---:|---:|
| `pln_cluster_0_saude` | 32 | 308 |
| `pln_cluster_1_seguranca` | 30 | 308 |
| `pln_cluster_2_meio_ambiente` | 29 | 401 |
| `pln_cluster_3_educacao` | 29 | 272 |
| **Total** | **120** | **1289** |

## Procedimento e validação

A atribuição por `document_id` veio de `atribuicoes_documentos.csv` (K-Means exploratório, `k=4`, seed `20261018`, `n_init=20`). Todos os 120 IDs coincidiram com a ordem dos vetores documentais e o manifesto; todos os 1.289 chunks da origem foram atribuídos uma só vez. A configuração vetorial foi copiada do esquema real da origem: `{"sparse_vectors": {"sparse": {"modifier": "idf"}}, "vectors": {"dense": {"distance": "Cosine", "size": 1536}}}`. Após a escrita, cada ponto foi relido: IDs, textos e payloads originais coincidiram exatamente; vetores densos/esparsos coincidiram dentro de `rtol=1e-6, atol=1e-7` (o Qdrant pode renormalizar vetores cosseno). A origem manteve 1.290 pontos e fingerprint SHA-256 `788db15205cfd74fbfc615e1da3e25645d327641ceb7e85ce33d504ad7ae3273` antes/depois.

Os campos adicionais `cluster_id`, `cluster_metodo` e `cluster_tema_interpretado` são **resultados analíticos exploratórios**. Eles não substituem `tema_coleta`, `tema_oficial` nem `temas_oficiais`. Os nomes temáticos das collections são interpretações para apresentação, não categorias validadas.

## Compatibilidade e limite

O Qdrant permite consultar diretamente as novas collections. A busca densa do backend do template consulta o ponto de metadados ID `0` para identificar o modelo; por exigência desta etapa, esse ponto não foi copiado. Assim, não se presume que a busca densa do backend funcione nelas sem adaptação futura. A collection original permanece disponível para os fluxos existentes.

Reprodução: `.venv/bin/python scripts/materializar_clusters_qdrant.py --dry-run` e, após inspeção, `.venv/bin/python scripts/materializar_clusters_qdrant.py --apply`. A prévia verifica conflitos nas collections existentes; a execução só acrescenta pontos ausentes quando todos os pontos já existentes coincidem com o esperado.

