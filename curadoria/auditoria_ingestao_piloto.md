# Auditoria da ingestão piloto no Qdrant

Data: 17/10/2026. Collection: `pln_legislacao_corpus`.

## Método

A auditoria consultou o Qdrant local com autenticação, sem usar a API da OpenAI. O manifesto canônico foi validado, os dois PDFs foram extraídos novamente com o mesmo chunking do coletor e cada payload planejado foi comparado integralmente com o ponto armazenado. Também foram examinados os vetores, o esquema, a contagem exata de pontos e uma busca com vetor já armazenado.

## Resultado dos dois documentos

| ID | Tema de seleção | PDF | Páginas | Chunks | SHA-256 do PDF |
| --- | --- | --- | ---: | ---: | --- |
| 2296044 | Educação | `data/corpus_legislativo_candidato/educacao/PL_2949_2021_2296044.pdf` | 2 | 6 | `2b02c25ea8d13ee1cc0ad6a37cb98b94f892a67e9e6d2eedca4cfd255f5268d0` |
| 2312624 | Saúde | `data/corpus_legislativo_candidato/saude/PL_4454_2021_2312624.pdf` | 3 | 7 | `958f305215c2cc20efc1d2910ee28329c7b8db31785e82dba2f026a6984c1680` |

- Estado da collection: `GREEN`; contagem exata: **14 pontos**. O ID inteiro `0` é o ponto de metadados do template, e os outros **13 pontos** são chunks com IDs UUIDv5. Não há pontos adicionais.
- Os 13 chunks têm vetores `dense` de **1536 dimensões**, com componentes numéricos finitos e norma não nula. As normas retornadas pelo Qdrant ficaram em `1,0` (collection com distância cosseno). Seus vetores `sparse` têm índices e valores válidos. O vetor denso zerado do ID `0` é o marcador de metadados criado pelo template; ele não representa um documento.
- Os 13 payloads coincidem integralmente com os reconstruídos dos PDFs e do manifesto: `document_id`, nome e caminho relativo, URL, tema de seleção, todos os temas oficiais, ano, autor, SHA-256 do PDF, página, índice e texto do chunk, `content_sha256` e versão de processamento. As páginas de cada PDF estão cobertas e os 13 hashes de conteúdo são distintos.
- O ponto ID `0` registra `embedding_model=openai` e `model_config.model=text-embedding-3-small`, com 1536 dimensões. Todos os chunks registram `processing_version=pln-pdf-page-chunks-v1:6f8a8fed4c12cab8`.
- Uma busca densa usando o primeiro vetor já armazenado de cada PDF retornou o próprio chunk em primeiro lugar, com score `1,0`. Esse teste confirma a recuperação por vetor existente; não mede a relevância semântica de novas perguntas.

## Idempotência

O fluxo `--ingest --ids 2296044 2312624` foi executado novamente com travas de teste que abortariam qualquer inicialização de `EmbeddingManager`, criação de collection ou `upsert`. Ambos os documentos foram reconhecidos como completos: **6 e 7 chunks já conferidos**. As contagens das três operações bloqueadas foram `0`, portanto esta execução não solicitou novos embeddings nem gravou pontos.

Antes e depois, a collection tinha 14 pontos e o SHA-256 da serialização ordenada de todos os pontos, incluindo vetores e payloads, permaneceu `8053d9d2b5f580db5ee853b507ffcc01a5801115849110376accbf1ec7494d95`.

## Pré-validação local do corpus completo

Sem rede e sem escrita no Qdrant, o mesmo processamento leu os **120 PDFs**, validou o manifesto e produziu **503 páginas** e **1.289 chunks**, sem erro de extração ou aviso de chunking. Todos os chunks passaram na geração e validação do vetor esparso local. A distribuição foi de **30 PDFs por tema** e **24 por ano de 2021 a 2025**. A estimativa simples de volume é de **266.930 tokens** (caracteres/4 por chunk); não é contagem de tokens nem custo de faturamento da OpenAI.

Dois conteúdos de chunk se repetem dentro dos próprios documentos `2449728` e `2541313`: são trechos de assinatura ou rodapé repetidos em páginas consecutivas. Não foram observados conteúdos de chunk idênticos entre documentos distintos nessa verificação. Esses trechos preservam a página de origem e não indicam proposições duplicadas.

## Avaliação e limites

**A ingestão completa está tecnicamente preparada**, com validação dos PDFs, vetores e payloads e retomada comprovada no piloto. Após os 13 chunks existentes, restam até **1.276 novos chunks** para embedding; o script atual consulta a OpenAI por chunk, portanto duração, limites de taxa e cobrança ainda dependerão da execução real. Em caso de interrupção, a retomada deve conferir os pontos existentes antes de solicitar os chunks faltantes.

O cliente Qdrant emitiu aviso de HTTP sem TLS; a porta está vinculada apenas a `127.0.0.1` e a API exige chave. As dependências atuais também emitiram avisos de compatibilidade `requests`/`urllib3` e de depreciação do `pypdf`, sem falha nos testes. Não foi feita chamada à OpenAI nesta auditoria, nem ingestão dos demais PDFs.
