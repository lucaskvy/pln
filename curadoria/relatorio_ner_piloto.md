# Extração piloto de entidades do corpus legislativo

**Data:** 17/10/2026  
**Collection lida:** `pln_legislacao_corpus`  
**Decisão:** manter a extração restrita à amostra até corrigir a seleção e a normalização das entidades. Os resultados brutos não têm qualidade suficiente para uma lista de entidades do corpus inteiro.

## Escopo e método

Foram escolhidos 12 PDFs do manifesto canônico `curadoria/manifesto_corpus.csv`: três por tema, um de cada ano 2021, 2023 e 2025 em cada tema, com 12 primeiros autores diferentes. A seleção fixa está em `scripts/extrair_entidades_piloto.py` e a relação de documentos está em `curadoria/amostra_ner_piloto.csv`. Os 12 caminhos são relativos ao repositório e os SHA-256 dos arquivos locais conferem com o manifesto. O SHA-256 do manifesto permaneceu `df2c7fec8a3b50985902894bda378cf0d8af33eb802218630acb1efb7e9fff8a`.

| Tema de seleção | IDs das proposições | PDFs | Páginas | Chunks | Menções brutas |
| --- | --- | ---: | ---: | ---: | ---: |
| Educação | 2308179, 2347068, 2482580 | 3 | 10 | 22 | 398 |
| Saúde | 2309232, 2412553, 2482384 | 3 | 9 | 25 | 276 |
| Meio Ambiente | 2279544, 2396626, 2533214 | 3 | 15 | 42 | 531 |
| Segurança Pública | 2277798, 2347288, 2548441 | 3 | 13 | 25 | 394 |
| **Total** | **12 IDs e 12 autores** | **12** | **47** | **114** | **1.599** |

O script consultou o Qdrant por `document_id`, somente com payload e sem vetores. Para cada documento, conferiu SHA-256 e caminho do payload contra o manifesto, texto não vazio, índices de chunk contínuos e `total_chunks`. Os 114 chunks tinham entre 232 e 995 caracteres, abaixo do limite de 8.000 caracteres aplicado pelo serviço NER; portanto, não houve truncamento por esse limite. Foram feitas 29 requisições de até quatro chunks ao endpoint `POST /extract`. Nenhum endpoint de treino foi usado. A collection permaneceu com **1.290 pontos** (1.289 chunks e um ponto de metadados).

O serviço `gliner-bert` do profile Compose carregou em CPU `pierreguillou/ner-bert-base-cased-pt-lenerbr` e `urchade/gliner_multi-v2.1`, sem checkpoint treinado. Os sete rótulos solicitados foram `pessoa`, `organização`, `local`, `norma`, `instituição`, `material` e `processo`, com limiar GLiNER padrão de 0,4. O BERTimbau também emitiu `MISC`. A confiança exportada é a pontuação informada por cada modelo; não é uma probabilidade calibrada e os valores entre modelos não são diretamente comparáveis.

O uso direto de `/extract` preservou `score`, `source`, início e fim do span, que o cliente Flask `src/gliner_bert_client.py` descarta ao converter a resposta. A exportação `curadoria/entidades_piloto.csv` contém uma linha por menção, com ID do documento, tema, ano, autor, caminho e URL do PDF, ID do ponto, índice do chunk, página, texto da entidade, tipo, modelo, confiança, offsets e contexto. `curadoria/frequencias_entidades_piloto.csv` agrega as 555 combinações de tipo e texto com caixa/espaços normalizados, mostrando frequência bruta, spans únicos e documentos de origem; ainda contém ruído e não é um catálogo validado. `curadoria/resumo_ner_piloto.json` registra os totais. Nenhum desses resultados foi inserido no Qdrant.

## Resultados quantitativos

| Tipo retornado | Menções brutas |
| --- | ---: |
| `MISC` | 384 |
| `NORMA` | 327 |
| `ORG` | 326 |
| `PER` | 260 |
| `LOC` | 202 |
| `INSTITUICAO` | 71 |
| `PROCESSO` | 18 |
| `MATERIAL` | 11 |

O BERTimbau produziu 1.323 menções e o GLiNER 276. Houve menções em 113 dos 114 chunks e nos 12 documentos. Os 1.599 spans têm pontuação presente e offsets consistentes com o texto do chunk. Isso confirma a integridade da exportação, mas não a correção semântica das entidades.

Os indicadores de ruído são altos: **724/1.323** menções do BERTimbau têm no máximo dois caracteres; **400/1.323** não contêm letra. Em `MISC`, **339/384** não contêm letra; são sobretudo algarismos, datas partidas e barras da ficha de apresentação. A mediana da pontuação do BERTimbau é **0,998**, apesar dos fragmentos, de modo que filtrar apenas por confiança não resolveria o problema. Existem **15 pares** com o mesmo documento, chunk, tipo e offsets emitidos pelos dois modelos. Depois de uniformizar caixa e espaços, **848/1.599** menções repetem uma mesma combinação de documento, tipo e texto; essa conta inclui repetições legítimas no texto, cabeçalhos e sobreposição entre chunks, e não representa 848 erros independentes.

Na avaliação manual reproduzível de **40 menções**, foram sorteadas cinco por tipo, usando `random.Random(20261017)` sobre a ordem do CSV bruto. As decisões por linha estão em `curadoria/avaliacao_manual_ner_piloto.csv`: 4 nomes corretos e relevantes, 2 entidades reais em cabeçalho/rodapé, 4 tipos inadequados, 12 fragmentos/ruídos, 14 termos genéricos e 4 datas/números fora do alvo do estudo. A amostra é estratificada por tipo, não proporcional à frequência de cada tipo; essas contagens **não são uma estimativa de precisão global**.

## Avaliação qualitativa

- **Acertos relevantes:** `Allan Garcês` (`PER`, proposição 2412553), `Parque Nacional do Jamanxim` (`LOC`, 2396626), `Lei nº 9.985` (`NORMA`, 2396626), `Ministério da Saúde` (`ORG`, 2412553/2482384) e `ICMBio` (`INSTITUICAO`, 2396626) são exemplos de entidades úteis para análise legislativa.
- **Fragmentação e falsos positivos:** `Leonardo Monteiro` aparece corretamente em 2308179, mas a versão em maiúsculas do mesmo cabeçalho também vira `L`, `E`, `ON`, `AR`, `DO MONTEIRO`, todos com pontuação próxima de 1. Em 2482580, `CÂMARA` gera `C`, `Â` e outros pedaços como `ORG`. Em 2412553, a letra `O` de `PROJETO DE LEI` foi marcada como `NORMA` com pontuação de aproximadamente 0,96. `SP` do cabeçalho partidário foi marcado como `ORG` em 2277798.
- **Entidades não identificadas integralmente:** `Serasa` está no texto do chunk 2 de 2347068, mas a saída registra `Ser` e `asa` separadamente como `ORG`. `FUNDEB` está no chunk 6 de 2308179 e foi dividido em `F`, `UN`, `DE`, `B`. `Ibama` e `ICMBio` também aparecem fragmentados como `ORG` no chunk 10 de 2396626; o GLiNER detecta `ICMBio` integralmente em outros trechos do documento. Essas falhas tornam perigoso contar entidades por frequência bruta.
- **Chunk sem resultado:** o chunk 9, página 3, de 2482384 contém no fim a expressão específica `Programa Nacional de Saúde e Bem-Estar da Atleta Mulher`, mas ambos os modelos retornaram zero spans para o trecho. A mesma expressão foi detectada em outros chunks desse PDF. Isso confirma uma omissão local, sem permitir concluir se houve falha interna do serviço ou decisão dos modelos.
- **Variações e repetições:** `Lei nº 9.985` ocorre seis vezes, inclusive no mesmo chunk e nos dois modelos. `Câmara dos Deputados` aparece 15 vezes em cinco documentos; é uma organização real, mas muitas ocorrências vêm de cabeçalho/rodapé. Variantes de espaços, quebras de linha, siglas e formas extensas (`Programa Nacional de Imunizações`/`Programa N acional de Imunização`) exigem normalização e revisão contextual antes de agregar documentos.
- **Assuntos versus entidades nomeadas:** `vacinação`, `licenciamento ambiental`, `cascalho`, `escolas` e `terminais de transporte` designam processos, materiais ou classes genéricas. São potencialmente úteis para estudo de tópicos, mas não devem ser confundidos com nomes próprios. `Programa Nacional de Saúde e Bem-Estar da Atleta Mulher` e `Exame Nacional do Ensino Médio` são nomes específicos, porém o tipo `INSTITUICAO` não descreve bem programa ou exame.
- **Páginas de origem:** o CSV preserva `page_number` do payload. Algumas menções repetem por causa da sobreposição do chunking e da repetição de páginas institucionais; contagens analíticas deverão deduplicar por entidade canônica e documento/página, preservando as menções brutas para auditoria.

## Compatibilidade com o template e limites

O README, `lessons/gliner_treino_uso.md` e `lessons/qdrant_manipulacao_analise_dados.md` descrevem a extração e o estudo de entidades. No backend, `src/vector_store.py::scroll_chunk_payloads` faz scroll sem vetores e ignora o ponto de metadados, mas não retorna `page_number`; `src/entity_study_service.py` combina NER, regex e TF-IDF para um rascunho de golden set. A rota Flask de estudo usa um limite de chunks e a ordem do scroll, sem selecionar estes 12 PDFs por documento. Por isso o auxiliar leu diretamente os payloads filtrados do Qdrant e chamou o mesmo serviço FastAPI. O backend do professor não foi modificado.

O serviço de inferência captura exceções internas de cada modelo e pode retornar uma lista vazia para um texto com erro, sem informar a causa. Portanto, `113/114` chunks com spans **não prova** que os dois modelos executaram com sucesso em todos os textos. A omissão identificada acima merece comparação em um novo piloto. O README e a lição remetem a `docs/gliner-bertimbau.md` e `docs/entidades-tfidf-ner.md`, que não estão presentes neste checkout.

Antes de carregar os modelos havia cerca de **7 GiB de RAM disponível** no host (15 GiB totais); a inferência ocupou cerca de **3,5 GiB** do limite de 4 GiB do container. O serviço deve ser executado sozinho com Qdrant neste computador; a extração de 114 chunks durou aproximadamente 2 min 25 s entre a primeira e a última resposta `/extract`, depois do carregamento dos modelos. O serviço foi parado ao final, pois o Compose publica a porta 8080 em todas as interfaces e o endpoint não exige autenticação. O cache dos modelos foi mantido. Recomenda-se restringir essa porta a `127.0.0.1` antes de deixar o serviço ligado para novas avaliações.

## Ajustes recomendados antes dos 1.289 chunks

1. Fazer um **segundo piloto nos mesmos 12 PDFs**, preservando a saída bruta, com um vocabulário de NER mais específico: pessoa, organização/órgão público, local nomeado, norma/proposição legislativa e programa público. Testar rótulos de programa e proposição separadamente; retirar `material` e `processo` do conjunto de entidades nomeadas e tratá-los como tópicos, caso sejam necessários.
2. Aplicar uma camada auditável de pós-processamento: remover spans de pontuação e números isolados, rejeitar fragmentos de uma ou duas letras salvo siglas verificadas, normalizar espaços/acentos/caixa sem destruir o original, deduplicar por offsets e por documento/página/forma canônica e sinalizar cabeçalhos, rodapés e assinaturas. Reavaliar manualmente as regras para não apagar siglas válidas (`SP`, `MP`, `DF`) quando tiverem contexto adequado.
3. Comparar extrações de `NORMA`, siglas e códigos com os padrões já existentes em `src/ner_backends.py`; usar a regex como fonte complementar identificada, não como substituição silenciosa do texto do modelo. Normalizar `Lei nº 9.985`, `Lei 9.985/2000` e variantes mediante um identificador jurídico somente quando a referência for inequívoca.
4. Tratar scores como apoio para revisão, não como prova de acerto. Avaliar uma amostra proporcional adicional por fonte e por tema, além da amostra estratificada por rótulo, e estabelecer critério explícito de qualidade antes de expandir. Se houver nova execução, registrar falhas internas dos modelos no serviço ou detectá-las com um teste de saúde por lote; isso exigiria uma alteração pontual a ser decidida à parte.

**Conclusão:** a infraestrutura e os metadados suportam a extração, mas a saída híbrida bruta tem fragmentação e confusão de tipos suficientes para inviabilizar contagens confiáveis no corpus inteiro neste momento. A collection e os PDFs permanecem íntegros; somente os resultados auxiliares acima foram produzidos.
