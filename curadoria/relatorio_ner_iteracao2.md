# Segunda iteração do piloto de entidades nomeadas

**Data:** 17/10/2026  
**Amostra:** os mesmos 12 PDFs, 47 páginas e 114 chunks da primeira extração.  
**Decisão:** a correção de tokenização melhora substancialmente os nomes próprios, mas ainda não há qualidade suficiente para processar os 1.289 chunks como um catálogo de entidades confiável.

## Reprodutibilidade e isolamento

Os chunks foram relidos da collection `pln_legislacao_corpus` por `document_id`, sem vetores e sem operações de escrita, e exportados para `chunks_ner_piloto.jsonl`. O Qdrant informou **1.290 pontos** nessa leitura. O SHA-256 do manifesto canônico permaneceu `df2c7fec8a3b50985902894bda378cf0d8af33eb802218630acb1efb7e9fff8a`. Os arquivos originais `entidades_piloto.csv` e `avaliacao_manual_ner_piloto.csv` mantiveram, respectivamente, os SHA-256 `6f84cc85f4c06b86b1ea5f18ecdaa7300f353b8284863c34a3a133b91b052e69` e `8210a12894506bf419e13c198301edb8287640eb76a009c78e19dfa4803c8c9d`.

A inferência comparativa rodou em containers descartáveis derivados da imagem GLiNER do Compose, com cache local dos modelos e **sem rede**, chamadas à OpenAI, treino, embeddings ou acesso de escrita ao Qdrant. O backend do professor não foi modificado. O computador foi reiniciado entre inferência e avaliação; os dois arquivos de saída de modelo continham **114 registros JSON válidos cada**, então a inferência não precisou ser repetida. O Qdrant permaneceu parado após o reinício; a contagem acima é da última leitura antes dele, não de uma consulta posterior ao reboot.

Arquivos auxiliares: `scripts/exportar_chunks_ner_piloto.py`, `scripts/inferir_componentes_ner.py`, `scripts/inferir_bert_first_ner.py`, `scripts/avaliar_ner_iteracao2.py` e `scripts/medir_cobertura_ner_iteracao2.py`. As saídas novas ficam em `curadoria/` com prefixo `ner_iteracao2_`; nenhuma exportação do primeiro piloto foi sobrescrita.

## Causa da fragmentação

O serviço do template usa `transformers.pipeline("ner", aggregation_strategy="simple")` para o BERTimbau e depois extrai o texto pelos offsets. A inspeção dos tokens com `aggregation_strategy="none"` demonstrou que o modelo rotulou **cada subtoken WordPiece como início `B-ORGANIZACAO`**:

| Texto no chunk | Tokens com rótulo B | Saída `simple` | Saída `first` |
| --- | --- | --- | --- |
| `Serasa` | `Ser`, `##asa` | `Ser` + `asa` | `Serasa` |
| `FUNDEB` | `F`, `##UN`, `##DE`, `##B` | quatro fragmentos | `FUNDEB` |
| `Ibama` | `Ib`, `##ama` | `Ib` + `ama` | `Ibama` |
| `ICMBio` | `IC`, `##MB`, `##io` | três fragmentos | `ICMBio` |

Os offsets dos subtokens eram contíguos e correspondiam ao texto original. O problema está na combinação da sequência BIO emitida pelo modelo com a política de agregação `simple`: ela respeita cada novo `B` e não recompõe a palavra. As estratégias `first`, `average` e `max` recompuseram os quatro exemplos sem mudar pesos nem texto. A iteração adotou **`first` apenas no script auxiliar**, preservando a configuração do serviço do professor. Filtrar palavras curtas isoladamente não corrigiria `Serasa`, `FUNDEB` nem nomes de autores.

## Modelos e fusão

Os mesmos textos foram processados separadamente por BERTimbau e GLiNER. O conjunto original de rótulos do GLiNER foi `pessoa`, `organização`, `local`, `norma`, `instituição`, `material` e `processo`. O conjunto refinado substituiu os dois rótulos mais genéricos e explicitou o domínio: `pessoa`, `organização`, `órgão público`, `local`, `instituição`, `programa governamental`, `norma jurídica` e `proposição legislativa`. O limiar permaneceu **0,4**. A fonte, rótulo original, confiança e offsets foram preservados.

| Modo | Menções brutas nos 114 chunks |
| --- | ---: |
| BERTimbau com `simple` | 1.323 |
| BERTimbau com `first` | 869 |
| GLiNER com rótulos originais, antes da fusão | 556 |
| GLiNER com rótulos refinados, antes da fusão | 680 |
| Híbrido original do template | 1.599 |
| Híbrido do template com rótulos refinados | 1.715 |
| Candidato com `first`, rótulos refinados e decisões auditáveis | **444** |

O híbrido original reproduziu **exatamente as 1.599 menções** do primeiro piloto, inclusive offsets, tipos e fonte. A redução de 1.323 para 869 no BERTimbau reflete principalmente a recomposição de subtokens; não significa que 454 falsos positivos tenham sido eliminados.

Em `services/gliner_bert/span_merge.py`, spans clássicos `PER`, `ORG` e `LOC` do BERTimbau entram primeiro e **bloqueiam qualquer span GLiNER sobreposto**. Spans BERTimbau de outros tipos são preservados, podendo coexistir com um span GLiNER idêntico. No conjunto original, 556 saídas independentes do GLiNER viraram apenas 276 no híbrido: **280 foram suprimidas** por sobreposição. Com os rótulos refinados, **288 de 680** saídas GLiNER foram suprimidas. A prioridade explica por que o híbrido original mantém `Ser`/`asa` e impede que uma entidade GLiNER mais completa substitua esses fragmentos. O primeiro piloto também continha 15 pares com mesmo ponto, tipo e offsets emitidos pelos dois modelos.

O candidato auxiliar primeiro aplica `first` ao BERTimbau; depois considera os spans do GLiNER refinado. Quando há sobreposição, prioriza tipo específico e, para pessoas com nome composto, o limite de palavra do BERTimbau. Cada exclusão ou transformação está em `ner_iteracao2_decisoes.csv`. As regras retiram ruído estrutural, referências sem identificador, termos claramente genéricos e trechos de e-mail; **siglas válidas não são excluídas apenas por comprimento**. `PL n.4202/2021Apresentação`, por exemplo, é cortado no campo `Apresentação` e classificado como `PROPOSICAO`, mantendo o texto bruto no registro de decisão. Os rótulos `MISC`, `MATERIAL` e `PROCESSO` permanecem na saída bruta e saem somente da vista de entidades nomeadas. As regras são experimentais e não foram incorporadas ao backend.

## Precisão, cobertura e casos concretos

Reavaliamos os **40 registros manuais anteriores** por documento, ponto e offsets. Quatro acertos permaneceram corretos; seis fragmentos ou tipos foram corrigidos; 27 registros incorretos ou estruturais foram removidos; dois exigem revisão; um erro de tipo permanece. Exemplos: `a Ventura` virou `Adriana Ventura` (`PER`), `P` virou `PL n.4202/2021` (`PROPOSICAO`), e `Programa Nacional de Saúde e Bem-Estar da Atleta Mulher` passou de `INSTITUICAO` para `PROGRAMA`. O `Exame Nacional do Ensino Médio` continua indevidamente como `PROGRAMA`. `Florestas Nacionais de Itaituba I,` e a rede `CEFFAs` exigem decisão sobre limites e ontologia.

Para verificar **omissões**, construímos 31 alvos positivos diretamente nos chunks: 12 nomes de primeiros autores e 19 expressões específicas do domínio. O quadro abaixo mostra quantos alvos estavam inteiramente cobertos por algum span; a coluna de tipo exige também o rótulo esperado. São alvos escolhidos para diagnóstico, **não uma estimativa de recall do corpus**.

| Modo | Superfície coberta / 31 | Superfície e tipo / 31 | Limites e tipo exatos / 31 |
| --- | ---: | ---: | ---: |
| BERTimbau `simple` | 16 | 14 | 14 |
| BERTimbau `first` | 27 | 22 | 22 |
| GLiNER original | 24 | 17 | 12 |
| GLiNER refinado | 26 | 23 | 16 |
| Híbrido original | 18 | 14 | 14 |
| Híbrido candidato auditado | **29** | **25** | **23** |

O candidato cobriu os 12 primeiros autores, mas apenas **17/19** alvos de domínio e acertou o tipo de **13/19**. `Serasa` passou a ser `ORG` inteiro; `FUNDEB` foi recuperado como superfície, mas rotulado `PROGRAMA` em vez de fundo público; `Ibama` e `ICMBio` foram recuperados inteiros como `ORG`, sem a especificidade de órgão público. O programa de saúde da atleta no chunk 9 de 2482384 e o selo `Portas Fechadas para a Violência Sexual` em 2548441 não foram encontrados naquele trecho. Um teste adicional do GLiNER na janela final do chunk 9 também não recuperou o programa; não é possível atribuir essa omissão somente a truncamento. Houve avisos de truncamento interno de entradas com 423 e 403 tokens para 384 durante a execução, mas os avisos não identificam os chunks atingidos.

Uma **nova amostra manual estratificada de 40 saídas do candidato** (cinco por rótulo, seed `20261018`) teve 24 entidades específicas corretas, duas entidades reais mas genéricas para o corpus, três casos para revisão e **11 erros**. Exemplos remanescentes: `Ferrogrão` como `INSTITUICAO` embora seja projeto ferroviário; `SUS` e `União` como `ORGAO_PUBLICO`; `organizações da sociedade civil`, `casas de shows` e `cooperativas` como `ORG`; e `Valorização dos Profissionais da Educação` como `PROGRAMA` embora seja fragmento do nome do FUNDEB. A amostra é igual por rótulo e não estima precisão global; demonstra que o candidato ainda não está pronto para publicação ou contagens automáticas sem revisão.

## Frequência e interpretação

As **444 menções** do candidato se agrupam em **243 combinações de tipo e forma normalizada**. A tabela `ner_iteracao2_frequencias.csv` informa para cada combinação a contagem total de menções, a **frequência documental** (número de PDFs distintos) e a contagem em cada documento. Prefixos honoríficos de pessoas são removidos apenas da forma de agregação; o texto original permanece na tabela de menções. Só quatro formas aparecem em dois ou mais PDFs. `Brasil` ocorre 19 vezes em dez PDFs, enquanto `José Medeiros` ocorre 16 vezes **em um único PDF**. Nenhum desses números, isoladamente, demonstra relevância temática: o primeiro é contexto geográfico geral e o segundo é repetição de autoria/assinatura. Também não há vinculação completa entre variantes legais ou siglas e nomes extensos; as 243 formas **não são 243 entidades reais confirmadas**.

## Próximo passo recomendado

**Não avançar ainda para os 1.289 chunks.** A correção `first` deve ser considerada para inferência de BERTimbau em uma implementação futura, mediante revisão do backend em etapa autorizada; o híbrido atual continua favorecendo os spans BERTimbau clássicos mesmo quando são parciais. Antes da escala completa, é necessário testar rótulos próprios para **fundo público, sistema público, exame público, iniciativa/selo e projeto de infraestrutura**, além de revisar a fusão por sobreposição com um conjunto manual maior e proporcional por tema/fonte. O estudo de tópicos pode manter `material` e `processo` em trilha separada das entidades nomeadas. Também é preciso medir quantos chunks o GLiNER trunca internamente e manter os filtros como decisões reversíveis, com exemplos positivos e negativos.

O resultado atual é útil como **rascunho auditável** para anotação humana. A collection, os 120 PDFs, o manifesto, os embeddings e as exportações do primeiro piloto permanecem inalterados.
