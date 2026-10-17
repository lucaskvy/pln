# Relatório da ingestão completa do corpus legislativo

Data: 17/10/2026. Fonte única: `curadoria/manifesto_corpus.csv`. Collection: `pln_legislacao_corpus`.

## Execução

O pipeline `scripts/ingerir_corpus.py` foi usado em **12 lotes sequenciais de 10 PDFs**. O primeiro lote incluiu os dois documentos já indexados, reconhecidos como completos antes de qualquer nova chamada de embedding. Os outros 110 IDs foram distribuídos deterministicamente em lotes, alternando os quatro temas e preservando a ordem do manifesto dentro de cada tema. Cada lote só começou após o anterior terminar com sucesso e a contagem exata de pontos conferir. O registro por lote, com IDs, tempos e contagens, está em `curadoria/ingestao_lotes.jsonl`.

O script auxiliar ganhou no máximo **três tentativas por operação** para falhas transitórias de rede, timeout, HTTP 429 ou erro de servidor: uma chamada inicial e até duas repetições, com esperas de 2 e 5 segundos. Erros de manifesto, payload, vetor ou autenticação não são repetidos. A gravação usa os mesmos IDs UUIDv5 e `upsert` com confirmação; se uma resposta se perder após uma gravação, a repetição conserva a identidade dos pontos. Nenhuma dessas repetições foi necessária na execução real.

Os parâmetros permaneceram: `text-embedding-3-small`, vetor denso de **1536 dimensões**, `CHUNK_SIZE=1000`, `CHUNK_OVERLAP=200`, extração por página, `enhance=False` e `processing_version=pln-pdf-page-chunks-v1:6f8a8fed4c12cab8`. O backend do professor não foi modificado.

| Lote | PDFs | Chunks novos | Já completos | Pontos após lote | Duração (s) | Retries registrados |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 10 | 70 | 2 | 84 | 38,13 | 0 |
| 2 | 10 | 148 | 0 | 232 | 64,18 | 0 |
| 3 | 10 | 116 | 0 | 348 | 74,40 | 0 |
| 4 | 10 | 73 | 0 | 421 | 36,39 | 0 |
| 5 | 10 | 116 | 0 | 537 | 50,53 | 0 |
| 6 | 10 | 96 | 0 | 633 | 43,92 | 0 |
| 7 | 10 | 142 | 0 | 775 | 62,70 | 0 |
| 8 | 10 | 101 | 0 | 876 | 46,95 | 0 |
| 9 | 10 | 97 | 0 | 973 | 41,88 | 0 |
| 10 | 10 | 73 | 0 | 1046 | 42,32 | 0 |
| 11 | 10 | 120 | 0 | 1166 | 52,92 | 0 |
| 12 | 10 | 124 | 0 | 1290 | 59,53 | 0 |

**Tempo somado dos comandos de ingestão:** 613,85 segundos (10 min 13,85 s), excluindo auditorias e intervalos entre lotes. Foram gerados embeddings para **1.276 chunks novos**; os 13 chunks piloto permaneceram intactos. A estimativa local de 266.930 tokens para os 1.289 chunks é baseada em caracteres/4, não em uso faturado pela OpenAI. O pipeline não registrou tokens reais nem custo da API.

## Auditoria final

A collection está `GREEN` e tem exatamente **1.290 pontos**: **1 ponto de metadados ID 0** e **1.289 chunks** de **120 proposições únicas**. O manifesto manteve o SHA-256 `df2c7fec8a3b50985902894bda378cf0d8af33eb802218630acb1efb7e9fff8a`. Os 120 PDFs foram reabertos e seus chunks foram reconstruídos; todos os 1.289 IDs e payloads armazenados coincidiram integralmente com o planejado. Não há pontos extras, chunks ausentes nem IDs duplicados.

Os payloads conferidos preservam ID da proposição, nome e caminho relativo do PDF, URL de origem, tema de seleção, todos os temas oficiais, ano, autor, SHA-256 do PDF, página, índice do chunk, conteúdo textual, hash do conteúdo e versão de processamento. Todos os 1.289 vetores densos têm 1536 componentes finitos e norma não nula; os vetores esparsos têm índices e valores válidos. As normas retornadas pelo Qdrant ficaram entre 1,0 e 1,0. O vetor zerado do ID 0 é apenas o marcador de metadados do template e não representa um documento. O ponto ID 0 registra `embedding_model=openai` e `text-embedding-3-small` com 1536 dimensões.

| Tema de seleção | PDFs | Chunks |
| --- | ---: | ---: |
| Educação | 30 | 287 |
| Saúde | 30 | 292 |
| Meio Ambiente | 30 | 416 |
| Segurança Pública | 30 | 294 |
| **Total** | **120** | **1.289** |

| Ano | PDFs | Chunks |
| ---: | ---: | ---: |
| 2021 | 24 | 244 |
| 2022 | 24 | 275 |
| 2023 | 24 | 212 |
| 2024 | 24 | 271 |
| 2025 | 24 | 287 |

Há **1.287 hashes distintos de conteúdo** entre os 1.289 chunks. As duas ocorrências repetidas são trechos de assinatura ou rodapé em páginas consecutivas dentro das proposições `2449728` e `2541313`; permanecem em pontos distintos para preservar a origem da página. Não representam duplicação de documento. Uma consulta densa com vetor já armazenado de cada um dos quatro temas retornou o próprio ponto em primeiro lugar, com score 1,0 e sem chamada à OpenAI. Os 14 pontos do piloto conservaram a impressão digital anterior: `8053d9d2b5f580db5ee853b507ffcc01a5801115849110376accbf1ec7494d95`.

Uma reexecução de `--ingest --all` com travas que abortariam qualquer inicialização de `EmbeddingManager`, criação de collection ou `upsert` reconheceu **os 120 documentos como completos**. As três contagens ficaram em zero; essa verificação não fez novas chamadas de embeddings nem gravou pontos.

## Falhas e limites

**Falhas de lote: nenhuma. Tentativas adicionais registradas pelo wrapper: nenhuma. Inconsistências de dados: nenhuma.** Os testes offline das tentativas limitadas confirmaram repetição de erro transitório e interrupção imediata para erro permanente; o comportamento sob um rate limit real não foi exercitado nesta execução. Avisos das dependências sobre `requests`/`urllib3` e depreciação do `pypdf` não impediram a ingestão. A comunicação com Qdrant usa HTTP local com chave e portas vinculadas a `127.0.0.1`.

O corpus vetorial está completo e apto para as próximas etapas de busca e análise, sem alterar os PDFs ou o manifesto definitivo.
