# Metodologia do corpus legislativo

## Escopo e origem

O corpus principal reúne 120 projetos de lei (PL) em português, apresentados à Câmara dos Deputados entre 2021 e 2025. Foram selecionados 30 documentos para cada tema de coleta: Educação (`educacao`), Saúde (`saude`), Meio Ambiente (`meio_ambiente`) e Segurança Pública (`seguranca`). A origem dos metadados e dos PDFs é a [API de Dados Abertos da Câmara](https://dadosabertos.camara.leg.br/swagger/api.html?tab=api). O manifesto principal é `manifesto_corpus.csv`.

Os primeiros 20 registros do manifesto são exatamente os da amostra aprovada em `manifesto_candidato.csv`; seus caminhos originais em `data/corpus_legislativo_candidato/` foram preservados. Os 100 PDFs adicionais ficam em `data/corpus_legislativo_definitivo/`. A amostra histórica anterior (`manifesto.csv` e `data/corpus_legislativo/`) permanece separada e não integra os 120.

O manifesto congelado da validação intermediária está em `manifesto_60.csv`; seus 60 registros são o prefixo intacto do manifesto principal. O arquivo de 60 serve apenas como evidência da etapa, enquanto `manifesto_corpus.csv` é a referência única para a ingestão futura.

## Busca e seleção

1. A consulta usa `/referencias/proposicoes/codTema` para resolver os códigos oficiais. Para cada combinação de tema e ano, consulta `/proposicoes` com `siglaTipo=PL`, `ano`, `codTema`, `itens=100`, `ordem=DESC` e `ordenarPor=id` nas páginas inicial, central e final. A lista consultada, páginas e parâmetros de cada rodada ficam em `triagem_corpus_15_por_tema.csv`, `triagem_corpus_30_por_tema.csv` e nos respectivos arquivos `paginas_corpus_*.json`.
2. A classificação temática oficial é o filtro inicial. A ementa deve ter pelo menos dez palavras e apresentar sinal de domínio **e** de ação específica. Ementas ambíguas entre os quatro temas, curtas ou sem ação suficiente são marcadas `revisao_necessaria`, não selecionadas. As regras transparentes estão em `scripts/curadoria_diversa.py`. O detalhe da proposição é consultado de novo antes de aceitar a ementa.
3. Os candidatos aprovados de cada faixa são ordenados por SHA-256 da string `pln-legislativo-diverso-v1|tema|ano|id`. Em rodadas, cada faixa recebe uma vaga até chegar a três documentos por ano/tema (60) e depois seis (120). Consideram-se até 30 candidatos aprovados por faixa. A ordem, seed e limites ficam gravados nos JSON de parâmetros.
4. A API `/proposicoes/{id}/autores` fornece o primeiro autor segundo `ordemAssinatura`. Na primeira tentativa de cada vaga há preferência por autor ainda ausente; se necessário, aceita-se autor já presente até o teto de três documentos. O corpus final não exigiu ultrapassar esse teto. O ID oficial do autor, quando disponível, fica no manifesto.
5. O detalhe `/proposicoes/{id}` confirma tipo, ano, data, ementa e URL do inteiro teor. `/proposicoes/{id}/temas` confirma o tema de seleção e fornece **todos** os temas oficiais da proposição. Um ID só pode entrar uma vez, mesmo que apareça em mais de uma busca temática. IDs e hashes da amostra histórica são excluídos.
6. Cada PDF precisa ter assinatura `%PDF-`, marcador `%%EOF`, leitura estrita sem criptografia, 2 a 15 páginas, pelo menos 1.500 caracteres extraíveis, cabeçalho de projeto de lei com ano coerente, indício lexical de português e `Art. 1º`. O SHA-256 e o tamanho são registrados. Ementa idêntica ou similaridade de conjuntos de cinco palavras consecutivas ≥ 0,55 contra qualquer PDF já escolhido causa rejeição. A amostragem e a validação não usam LLMs.
7. Uma revisão de conteúdo identificou o PL 2658/2023 (ID 2363262), cujo dispositivo apenas institui uma data comemorativa. O PDF foi preservado em `data/corpus_legislativo_revisao/`, com motivo e hash em `exclusoes_corpus.csv`, e substituído por outro PL ambiental de 2023. A exclusão explícita no seletor impede nova inclusão.

Os descartes por metadados, ementa, autoria, duplicata, erro de download/PDF e revisão manual estão registrados por consulta em `triagem_corpus_*.csv`. `nao_consultado` significa que a ementa foi triada, mas o candidato não precisou ser aberto para preencher a cota. Os registros de triagem são por **consulta tema/ano**; um mesmo ID pode aparecer em mais de uma linha, diferentemente do manifesto principal.

## Retomada e validação

O coletor valida novamente o manifesto principal e seus PDFs antes de buscar novos candidatos. Cada seleção é acrescentada por gravação atômica do CSV; por isso uma execução interrompida pode ser retomada com o mesmo alvo `--por-tema`. A coleta inicial e a expansão usaram:

```bash
.venv/bin/python scripts/coletar_pls.py --corpus-definitivo --por-tema 15
.venv/bin/python scripts/validar_corpus.py --meta 60
.venv/bin/python scripts/coletar_pls.py --corpus-definitivo --por-tema 30
.venv/bin/python scripts/validar_corpus.py --meta 120
```

Uma segunda execução com meta 30, sem alterar o manifesto ou os PDFs, comprova a idempotência. As quantidades, integridade, distribuição, autoria e semelhança da etapa intermediária e da final estão em `qualidade_60.md` e `qualidade_corpus.md`.
