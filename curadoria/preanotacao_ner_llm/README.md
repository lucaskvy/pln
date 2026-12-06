# Pré-anotação do golden set de NER por LLM (declarada)

> **Isto não é anotação humana nem referência (gold).** As menções destes arquivos foram
> propostas por um LLM (Claude) e **ainda não foram revisadas por uma pessoa**. Não use
> estes arquivos para calcular Precision, Recall ou F1 antes da revisão e adjudicação
> humanas descritas em [`guia_anotacao_ner.md`](../guia_anotacao_ner.md).

| Arquivo | Chunks | Menções propostas | `em_anotacao` | `revisao_necessaria` |
| --- | ---: | ---: | ---: | ---: |
| `ner_gold_desenvolvimento_preanotado_llm.json` | 24 | 87 | 9 | 15 |
| `ner_gold_avaliacao_final_preanotado_llm.json` | 24 | 94 | 10 | 14 |

## Como foi feito

- O LLM leu o texto inteiro de cada um dos 48 chunks e propôs as menções com base na
  taxonomia e nas regras do guia. Nenhum modelo de NER (BERTimbau, GLiNER, spaCy) foi
  executado e nenhuma predição de modelo foi consultada.
- Os offsets não foram digitados à mão. O script
  [`scripts/gerar_preanotacao_ner_llm.py`](../../scripts/gerar_preanotacao_ner_llm.py) guarda
  a lista de menções de cada chunk e procura cada uma no payload, na ordem em que aparece.
  Depois confere `text[start:end]`. Espaços da menção casam com qualquer espaço ou quebra
  de linha do payload, que fica intacto.
- Os arquivos congelados `curadoria/ner_gold_<divisão>.json` **não foram alterados**. Só
  `entities`, `annotation_status` e `notes` diferem, os mesmos campos que a interface de
  anotação edita.
- Os dois arquivos passam em `scripts/validar_anotacoes_ner.py`. O validador confere
  texto, hashes, metadados, offsets, tipos, zonas e sobreposição.
- **Nenhum chunk está como `concluido`.** Os chunks com dúvida registrada estão como
  `revisao_necessaria`; os demais estão como `em_anotacao`. Todo campo `notes` começa com
  a declaração de proveniência ("PRÉ-ANOTAÇÃO POR LLM (Claude), NÃO REVISADA POR HUMANO").
  Quando há dúvida, a nota diz o que adjudicar.
- O LLM também leu a divisão de avaliação final. Nenhum modelo foi ajustado com ela, mas
  quem revisar deve saber que as decisões abaixo valem para as duas divisões.

## Decisões aplicadas em todos os chunks (para a revisão humana confirmar ou mudar)

1. **Zonas:**
   - A linha de autoria `(Do Sr. ...)` e o topo `CÂMARA DOS DEPUTADOS / Gabinete ...` são
     `cabecalho`.
   - `Assinado eletronicamente pelo(a) Dep. ...`, o bloco `Deputado X / PARTIDO/UF` e a
     lista de signatários são `assinatura`.
   - O carimbo `PL n.X/AAAA Apresentação ...`, o endereço do gabinete e as notas de
     rodapé são `rodape`.
   - Ementa e articulado são `corpo`.
2. **Nome parlamentar com prefixo:** `Delegada Ione`, `Policial Katia Sastre`,
   `Dr. Allan Garcês`, `Sargento Alexandre` e `Delegado Caveira` foram anotados com o
   prefixo, por ser o nome parlamentar registrado. `Dep.`, `Deputado(a)`, `Sr.` e `Sra.`
   ficaram fora. Esses chunks estão como `revisao_necessaria`.
3. **Sigla e nome por extenso** (`... (FUNDEB)`, `Organização Mundial da Saúde (OMS)`)
   viram duas menções separadas, sem sobreposição. O mesmo vale para número da lei e
   apelido entre parênteses (`Lei nº 8.072 ... (Lei dos Crimes Hediondos)`).
4. **Partido e UF** em `NOVO/SP`, `PT/GO` e `União Brasil/SP` viram `ORGANIZACAO` +
   `LOCALIDADE`. `PL` em `PL/SP` é partido. Em `PL n.268/2023` é proposição.
5. **Organismos internacionais** (OMS, ONU) foram propostos como `ORGANIZACAO`, porque a
   taxonomia não tem tipo próprio para eles. Ficam marcados para adjudicação.
6. **Políticas nacionais nomeadas** (PNCPB, Política Nacional do Meio Ambiente no art. 14-A)
   foram propostas como `PROGRAMA_PUBLICO`. Quando aparecem como apelido de uma lei entre
   parênteses, viram `NORMA_JURIDICA`. Ficam marcadas.
7. **Não anotados:**
   - O carimbo `Mesa`, o editor `LexEdit` e os códigos `*CD...*`.
   - URLs e e-mails.
   - Partes de endereço sem nome próprio relevante (`Anexo IV`, `Gabinete 226`, CEP).
   - `PROJETO DE LEI Nº , DE 2021` sem número (regra 2).
   - Classes genéricas (regra 5).
   - Referentes institucionais vagos (`União`, `Estado`, `República`, `Poder Executivo`,
     `Poder Legislativo`). A regra 7 manda registrar a dúvida, e o chunk fica como
     `revisao_necessaria`.
8. **Nomes cortados no limite do chunk:**
   - `Aproveitamentos Hidrelétricos` (DEV-20) não foi anotado, porque não identifica o
     empreendimento.
   - O nome da CITES (FINAL-20) foi anotado só até onde o chunk vai. Fica marcado.

## Como revisar (humano)

1. Abra `curadoria/anotar_ner.html` no navegador e carregue um dos arquivos desta pasta.
2. Em cada chunk, leia o texto inteiro, confira cada menção proposta e procure as que
   faltam. Resolva as dúvidas descritas em **Observações**.
3. Ao concluir um chunk, troque a nota de proveniência por uma nota de revisão humana,
   indicando quem revisou e quando. Só então mude o estado para `concluido`.
4. Baixe o JSON e confira com
   `.venv/bin/python scripts/validar_anotacoes_ner.py CAMINHO/arquivo.json`.

Para recriar estes arquivos: `.venv/bin/python scripts/gerar_preanotacao_ner_llm.py`.
