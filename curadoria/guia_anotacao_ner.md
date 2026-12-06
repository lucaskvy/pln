# Terceira iteração de NER: preparação do conjunto de referência

**Estado:** seleção pronta; anotações humanas ainda vazias.  
**Data:** 17/10/2026.  
**Coleção lida:** `pln_legislacao_corpus`, somente payload textual, sem vetores e sem escritas.

## Motivo desta taxonomia

Os dois pilotos mostraram fragmentação de subtokens no BERTimbau (`Ser`/`asa`, `F`/`UN`/`DE`/`B`), prioridade do BERTimbau sobre spans completos do GLiNER no híbrido, confusão entre fundo e programa (`FUNDEB`), entre exame e programa (`Exame Nacional do Ensino Médio`), entre sistema e órgão (`SUS`), além de falsos positivos em fórmulas legislativas, assinaturas e classes genéricas. Os 40 exemplos do primeiro piloto e os 40 da segunda revisão são **diagnósticos de predições**; não constituem um conjunto de referência completo porque não anotam todas as menções e omissões de cada chunk.

| Tipo da referência | O que anotar | Exemplo de interpretação | BERTimbau do template | GLiNER do template |
| --- | --- | --- | --- | --- |
| `PESSOA` | Pessoa identificada por nome próprio | `Adriana Ventura` | `PER` | `pessoa` |
| `ORGANIZACAO` | Entidade privada, partido ou associação com nome próprio | `Serasa` | `ORG` | `organização` |
| `ORGAO_PUBLICO` | Órgão ou autarquia pública com identidade própria | `Ibama`, `Ministério da Saúde` | `ORG` amplo | `órgão público` testado na 2ª iteração |
| `LOCALIDADE` | Lugar, unidade federativa ou área protegida com nome próprio | `Parque Nacional do Jamanxim` | `LOC` | `local` |
| `PROGRAMA_PUBLICO` | Programa governamental nomeado | `Programa Pé-de-Meia` | Sem tipo específico | `programa governamental` testado |
| `FUNDO_PUBLICO` | Fundo de financiamento público nomeado | `FUNDEB` | Sem tipo específico; pode sair `ORG` | Rótulo aberto `fundo público`, ainda não testado |
| `NORMA_JURIDICA` | Lei, decreto, constituição ou outra norma identificável | `Lei nº 9.985` | Saída `NORMA`/legislação possível, sem distinção fina | `norma jurídica` testado |
| `PROPOSICAO_LEGISLATIVA` | Proposição com identificador explícito no texto | `PL n. 490/2022` | Sem tipo separado; pode sair `NORMA` | `proposição legislativa` testado |
| `SISTEMA_PUBLICO` | Sistema público institucionalizado e nomeado | `SUS` | Sem tipo específico | Rótulo aberto, ainda não testado |
| `EXAME_PUBLICO` | Exame ou avaliação pública com nome próprio | `Exame Nacional do Ensino Médio` | Sem tipo específico | Rótulo aberto, ainda não testado |
| `INICIATIVA_PUBLICA` | Selo, campanha ou iniciativa pública com nome próprio | `Portas Fechadas para a Violência Sexual`, se o contexto confirmar o nome do selo | Sem tipo específico | Rótulo aberto, ainda não testado |
| `PROJETO_INFRAESTRUTURA` | Projeto de obra ou infraestrutura com nome próprio | `Ferrogrão` | Sem tipo específico | Rótulo aberto, ainda não testado |

O BERTimbau LeNER-BR usado pelo serviço foi descrito no material como NER clássico `PER`/`ORG`/`LOC`; na extração também apareceram `NORMA` e `MISC` após normalização do template. **Capacidade de emitir um rótulo não significa acerto nessa classe.** O GLiNER aceita rótulos abertos como entrada, mas os quatro tipos assinalados como “ainda não testado” são hipóteses de prompt, sem desempenho demonstrado. No modo híbrido, o template prioriza `PER`/`ORG`/`LOC` do BERTimbau em sobreposições; por isso a cobertura de um rótulo GLiNER pode ser menor no híbrido. Não se deve mapear automaticamente `ORG` para `ORGAO_PUBLICO` nem `PROGRAMA_PUBLICO` para `FUNDO_PUBLICO` numa futura avaliação.

## Seleção reproduzível e sem vazamento

- Seed fixa: `20261017`; script: `scripts/preparar_golden_ner.py`; parâmetros e hashes em `ner_gold_selecao.json`.
- **Desenvolvimento:** 24 chunks dos 12 PDFs do piloto anterior; dois chunks por PDF, seis por tema. Os 12 primeiros registros contêm um chunk de cada PDF e formam a primeira rodada de anotação.
- **Avaliação final reservada:** 24 chunks de outros 12 PDFs, nunca usados nos pilotos de NER; três PDFs por tema, um de cada ano 2022, 2024 e 2025, com primeiros autores diferentes dos 12 PDFs de desenvolvimento e entre si. Dois chunks por PDF.
- Em cada PDF, o script sorteia um chunk da metade inicial e outro da metade final entre os chunks com **pelo menos 500 caracteres**, preferindo páginas diferentes. O sorteio usa apenas manifesto, metadados e texto; **não consulta saídas dos modelos**. Isto melhora o conteúdo textual da amostra, mas exclui chunks curtos: as métricas futuras representarão este recorte, não todos os 1.289 chunks.
- O script confere o SHA-256 de cada PDF com o manifesto, IDs e índices dos chunks, versão de processamento, hashes do conteúdo e, nos 12 PDFs antigos, igualdade exata com `chunks_ner_piloto.jsonl`. A collection tinha 1.290 pontos na seleção. O texto em JSON é exatamente o payload indexado; não foi normalizado nem corrigido.
- Os PDFs de desenvolvimento e avaliação final são disjuntos. Durante o ajuste de regras e parâmetros, use apenas `ner_gold_desenvolvimento.json`. Mantenha `ner_gold_avaliacao_final.json` reservado até congelar o protocolo de avaliação. A separação por PDF evita que chunks sobrepostos do mesmo documento apareçam dos dois lados.

Cada arquivo JSON contém uma lista de chunks com `document_id`, `page_number`, `chunk_index`, `point_id`, `text` e hashes. Os campos `entities`, `annotation_status` e `notes` começam, respectivamente, vazios, `pendente` e vazios. **Nenhuma anotação considerada correta foi produzida por BERTimbau, GLiNER ou LLM.** O script de seleção recusa sobrescrever arquivos existentes se qualquer conteúdo mudar, protegendo anotações futuras.

## Regra de anotação humana

1. Leia o **chunk inteiro**, sem abrir predições dos modelos. Anote toda menção explícita a uma entidade nomeada da taxonomia, mesmo que a entidade esteja em cabeçalho, rodapé ou assinatura. Use o campo `zone` para distinguir `corpo`, `cabecalho`, `rodape` e `assinatura`. Isso permite avaliar reconhecimento e, separadamente, relevância para a curadoria.
2. Marque exatamente os caracteres presentes no payload. `start` começa em **0**; `end` é **exclusivo**; `text[start:end]` deve ser igual ao texto da menção. Preserve acentos, caixa, quebras de linha, siglas e erros de extração do PDF. Não injete o número da proposição a partir do manifesto quando o chunk traz apenas `PROJETO DE LEI Nº , DE 2021`.
3. Escolha o menor span que identifique a entidade por completo. Inclua `Lei nº 9.985` e `PL n. 490/2022`; não inclua o artigo ou a data de publicação ao redor. Numa pessoa, inclua o nome e omita `Deputado`, `Sr.` ou `Dra.` quando forem apenas cargos/títulos. Se o título fizer parte do nome oficial de um órgão ou programa, inclua-o.
4. Registre cada ocorrência separada, inclusive repetição no mesmo chunk, com offsets próprios. Spans da referência são **planos e não sobrepostos**; se houver dois conceitos aninhados ou um limite de nome controverso, marque `revisao_necessaria` e explique em `notes` para adjudicação.
5. Não anote assuntos ou classes genéricas: `vacinação`, `licenciamento ambiental`, `educação do campo`, `escolas`, `organizações da sociedade civil`, `casas de shows`, `cooperativas`, `mulheres` e `portos`. Uma sigla curta pode ser válida (`SUS`, `SP`, `PL`) quando o contexto a desambigua; comprimento sozinho não decide.
6. `Art. 3º` isolado não é uma norma nomeada. `Esta Lei`, `projeto de lei` sem número e números soltos não são menções identificáveis. `Constituição Federal` pode ser anotada como `NORMA_JURIDICA` mesmo sem número, pois o título a identifica. `FUNDEB` é fundo; `Programa Pé-de-Meia` é programa; `Exame Nacional do Ensino Médio` é exame; `Ferrogrão` é projeto de infraestrutura.
7. Se `União`, `CEFFAs` ou outro termo não tiver referente ou limite suficientemente claro no chunk, registre a dúvida e marque o chunk para revisão. Não force uma classe. Chunks realmente sem entidades ficam com `entities: []` e `annotation_status: "concluido"` após a leitura completa.

## Primeira rodada: 12 chunks para anotar agora

| ID | Tema | Documento | Ano | Página | Chunk | Caracteres |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| DEV-01 | Educação | 2308179 | 2021 | 2 | 2 | 946 |
| DEV-02 | Educação | 2347068 | 2023 | 1 | 1 | 955 |
| DEV-03 | Educação | 2482580 | 2025 | 2 | 2 | 915 |
| DEV-04 | Saúde | 2309232 | 2021 | 1 | 0 | 984 |
| DEV-05 | Saúde | 2412553 | 2023 | 2 | 3 | 991 |
| DEV-06 | Saúde | 2482384 | 2025 | 1 | 2 | 851 |
| DEV-07 | Meio Ambiente | 2279544 | 2021 | 1 | 1 | 942 |
| DEV-08 | Meio Ambiente | 2396626 | 2023 | 2 | 3 | 941 |
| DEV-09 | Meio Ambiente | 2533214 | 2025 | 1 | 0 | 978 |
| DEV-10 | Segurança Pública | 2277798 | 2021 | 1 | 0 | 957 |
| DEV-11 | Segurança Pública | 2347288 | 2023 | 1 | 0 | 949 |
| DEV-12 | Segurança Pública | 2548441 | 2025 | 1 | 1 | 825 |

Abra `curadoria/anotar_ner.html` no navegador, carregue `curadoria/ner_gold_desenvolvimento.json` e anote **DEV-01 a DEV-12**. A seleção de texto preenche os offsets; confirme o tipo e a zona e clique em **Adicionar menção**. Ao concluir cada chunk, altere seu estado para `concluido`; se houver ambiguidade, use `revisao_necessaria` e descreva-a. Ao fim da sessão, clique em **Baixar JSON anotado**, guarde o download e volte a carregá-lo na sessão seguinte. A página funciona localmente, sem servidor, dependências ou envio de dados.

Para conferir um download sem rodar modelos: `.venv/bin/python scripts/validar_anotacoes_ner.py CAMINHO/ner_gold_desenvolvimento_anotado.json`. O validador confere texto, metadados, offsets, tipos e zonas; não calcula Precision, Recall ou F1.

## Pré-anotação por LLM (declarada)

A pasta [`preanotacao_ner_llm/`](preanotacao_ner_llm/README.md) tem uma **pré-anotação dos 48 chunks feita por LLM**, em arquivos separados. Os arquivos congelados acima continuam vazios. Ela serve só como ponto de partida para a revisão humana: nenhum chunk está como `concluido`, e cada observação declara a proveniência. Não é referência e não deve entrar em métricas antes da revisão e adjudicação humanas.

## Depois da anotação

Antes de qualquer Precision/Recall/F1, um humano deve revisar todos os 48 chunks, adjudicar os casos ambíguos e congelar os arquivos anotados. A avaliação futura precisará declarar se exige coincidência exata de span e tipo, como trata os rótulos que cada modelo não emite e se analisa todas as zonas ou somente o corpo. **Nenhuma métrica nem predição de modelo foi calculada nesta preparação.**
