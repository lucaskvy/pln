# Demonstração local: GLiNER e busca esparsa

**Executado em 18/10/2026.** Dois chunks reais da collection `pln_legislacao_corpus`; consultas somente leitura. Nenhuma inferência sobre o corpus inteiro, escrita no Qdrant ou chamada à OpenAI.

## O que já funciona

- O serviço `gliner-bert` do Compose iniciou saudável em CPU e carregou `urchade/gliner_multi-v2.1` e `pierreguillou/ner-bert-base-cased-pt-lenerbr`. `POST /extract` devolve spans com texto, tipo, fonte, confiança e offsets. O serviço faz fusão: spans `PER`/`ORG`/`LOC` do BERTimbau têm prioridade sobre spans GLiNER sobrepostos.
- Os pilotos anteriores estão em [relatorio_ner_piloto.md](relatorio_ner_piloto.md) e [relatorio_ner_iteracao2.md](relatorio_ner_iteracao2.md), com exportações `entidades_piloto.csv` e `ner_iteracao2_*`. A segunda iteração corrigiu fragmentos em script auxiliar, mas essa correção **não** foi incorporada ao serviço de demonstração. O Golden Set humano ainda está em preparação; não há avaliação final de precisão/recall nem extração validada dos 1.289 chunks.
- A ingestão calculou cada vetor `sparse` do **texto integral do chunk**, usando `src/sparse_encoder.py`: tokens minúsculos, stopwords, frequência de termo e índice MD5 estável; o Qdrant aplica `idf`. Não são vetores de entidades GLiNER. Um vetor recuperado coincidiu exatamente com o resultado desse codificador. A collection original segue `GREEN`, com **1.290 pontos** (1.289 chunks e ponto de controle), vetor `dense` 1536D e `sparse` com `idf`. As quatro coleções de clusters também seguem `GREEN`, com 308, 308, 401 e 272 pontos e o mesmo esquema esparso.
- O backend tem busca lexical (`/api/search`, modo `lexical`), mas `src/vector_store.py::search_lexical` chama verificações e uma rotina de preenchimento de vetores que **podem escrever** no Qdrant. A demonstração usa diretamente a API de consulta do Qdrant e reutiliza a tokenização/hash existentes, sem chamar esse método. Não existe um fluxo implementado que use automaticamente as entidades GLiNER como índice ou consulta esparsa.

## Textos, entidades e resultados reais

Os textos de entrada completos, todos os spans e os resultados estão disponíveis na saída JSON do [script da demonstração](../scripts/demo_gliner_busca_esparsa.py). Trechos literais dos textos usados:

1. **PL 5980/2023**, `document_id=2412553`, página 2, chunk 2: “O Sistema Único de Saúde –SUS promoverá os meios necessários para o acesso gratuito do imunizante [...] O Ministério da Saúde deverá promover [...] a inclusão da vacina contra o vírus do Herpes Zoster no Programa Nacional de Imunizações”. GLiNER: `Programa Nacional de \nImunizações` (`PROGRAMA_GOVERNAMENTAL`, confiança **0,883**). BERTimbau: `Sistema Único de Saúde` e `Ministério da Saúde` (`ORG`), mas também fragmentou `SUS` em `S`/`US`.
2. **PL 163/2025**, `document_id=2482580`, página 2, chunk 2: “O Programa Pé de Meia, instituído pela Lei nº 14.818, de 16 de janeiro de 2024, é uma importante iniciativa que visa combater a evasão no ensino médio”. GLiNER: `Programa Pé de Meia` (`PROGRAMA_GOVERNAMENTAL`, confiança **0,791**). BERTimbau: `Lei nº 14.818` (`NORMA`), mas fragmentou `CÂMARA DOS DEPUTADOS` e `ADRIANA VENTURA`.

Cada entidade GLiNER acima foi passada, sem reescrita, ao mesmo codificador lexical usado na ingestão. Top 5 do Qdrant (`using=sparse`, pontuações do índice; valores não são probabilidades nem similaridade cosseno):

| Consulta | Posição | Documento | Chunk / página | Pontuação |
| --- | ---: | --- | --- | ---: |
| Programa Nacional de Imunizações | 1 | PL 5980/2023 (`2412553`) | 0 / 1 | 22,5997 |
| | 2 | PL 4453/2021 (`2312623`) | 0 / 1 | 13,8388 |
| | 3 | PL 4514/2024 (`2471756`) | 0 / 1 | 13,8388 |
| | 4 | PL 5980/2023 (`2412553`) | 3 / 2 | 13,2299 |
| | 5 | PL 4453/2021 (`2312623`) | 15 / 8 | 12,9867 |
| Programa Pé de Meia | 1 | PL 163/2025 (`2482580`) | 2 / 2 | 16,4690 |
| | 2 | PL 163/2025 (`2482580`) | 4 / 2 | 14,3132 |
| | 3 | PL 4514/2024 (`2471756`) | 0 / 1 | 8,6235 |
| | 4 | PL 97/2025 (`2482384`) | 6 / 2 | 8,6235 |
| | 5 | PL 4514/2024 (`2471756`) | 13 / 5 | 8,6235 |

**Interpretação limitada:** as primeiras posições incluem trechos pertinentes do PDF de origem. Há correspondências espúrias: `Programa Nacional de Imunizações` também alcançou textos sobre o “Programa Nacional de Conservação da Natureza em Áreas Urbanas” e “Programa Nacional de Ronda Escolar”; `Programa Pé de Meia` alcançou outros textos com a palavra “programa”. O índice combina termos, não exige a expressão completa nem reconhece sua identidade como entidade. A pontuação alta tampouco valida a extração. Esta é uma demonstração de consulta lexical *a partir* de uma entidade extraída, não uma busca esparsa treinada ou indexada por entidades.

## Reprodução no computador

Na raiz do repositório, com `.env` já configurado e Qdrant persistido:

```bash
docker compose up -d qdrant
docker compose --profile gliner up -d --no-deps gliner-bert
docker compose --profile gliner ps qdrant gliner-bert
.venv/bin/python scripts/demo_gliner_busca_esparsa.py
```

O script confere o esquema `sparse`/`idf`, a correspondência do vetor armazenado com o texto dos dois chunks, a saúde dos modelos, os offsets NER e devolve JSON com textos integrais, entidades, consultas, documentos recuperados e pontuações. Requer apenas as dependências já presentes na `.venv`; a chave do Qdrant é lida do `.env` sem ser impressa. Para demonstrar uma coleção derivada, use `--collection pln_cluster_0_saude` ou outra coleção existente; os textos de entrada continuam vindo da collection original. Para encerrar só o serviço NER: `docker compose --profile gliner stop gliner-bert`.

**Pendências:** revisar a fragmentação do BERTimbau, a política de sobreposição e as correspondências lexicais espúrias antes de usar entidades e rankings como evidência científica. O serviço NER publica a porta 8080 em todas as interfaces pelo Compose atual e não exige autenticação; mantenha-o ligado apenas durante a demonstração em rede confiável.
