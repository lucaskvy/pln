# Protocolo de avaliação humana dos pares legislativos

## Finalidade e material

O arquivo [`avaliacao_humana_pares.csv`](avaliacao_humana_pares.csv) contém os 12 pares escolhidos para inspeção em [`pares_para_revisao.csv`](pares_para_revisao.csv). Eles foram selecionados para abranger vizinhos do mesmo tema de coleta, vizinhos de temas diferentes, casos visualmente atípicos no UMAP e três pares indicados pelo projeto. A seleção é **qualitativa e exploratória**, não uma amostra aleatória representativa nem um **Golden Set definitivo**. Não se deve calcular métricas de avaliação do modelo a partir desses 12 julgamentos sem um desenho de referência apropriado.

O cosseno, o tema de coleta e as classificações oficiais servem para localizar casos de interesse; não determinam nenhuma resposta. A avaliação deve se apoiar nas ementas, nos dispositivos dos PDFs e, quando necessário, nas justificações e no restante dos textos originais. [`evidencias_pares.md`](evidencias_pares.md) reúne ementas e trechos iniciais com fonte e página. Preserve os termos da ementa ao citá-la; não a reescreva como se fosse transcrição.

## Dimensões independentes

Preencha cada campo separadamente. Dois projetos podem tratar de assunto relacionado e ainda ter objetivos ou mecanismos diferentes.

| Campo | Valores aceitos | Critério |
|---|---|---|
| `assunto` | `relacionado`, `não relacionado`, `incerto` | **Relacionado** quando os textos tratam de um problema, público ou domínio de política pública com ligação substantiva identificável. Referências genéricas a “lei”, “direitos” ou “poder público” não bastam. **Não relacionado** quando os assuntos centrais são distintos e o vínculo aparente decorre só de linguagem comum. Use **incerto** se o material consultado não permite decidir. |
| `objetivo` | `semelhante`, `diferente`, `incerto` | Compare o resultado pretendido ou a mudança que os projetos querem produzir. **Semelhante** admite diferenças de foco ou público, desde que o fim principal seja comparável. **Diferente** quando os resultados pretendidos divergem. Um tema oficial compartilhado não prova objetivo semelhante. |
| `mecanismo` | `semelhante`, `diferente`, `incerto` | Compare o instrumento concreto: obrigação, campanha, alteração de lei, benefício, sanção, financiamento, fiscalização etc. **Semelhante** exige atuação ou dispositivo comparável; **diferente** indica instrumentos distintos, mesmo quando o objetivo se aproxima. Não marque semelhante apenas porque ambos são Projetos de Lei. |

Se houver mais de uma leitura plausível, use `incerto` e explique a dúvida na justificativa. Para resolver conflito entre ementa e dispositivo, examine o PDF integral e cite o trecho decisivo; não force uma categoria pela pontuação de similaridade.

## Registro da decisão

- `par`, `documento_a_id`, `documento_a`, `documento_b_id` e `documento_b` são identificadores copiados da tabela de pares e não devem ser editados durante a avaliação.
- `justificativa` deve explicar as três dimensões em linguagem própria, apontando semelhanças e diferenças concretas. Não substitua essa explicação por um número de cosseno ou por rótulos oficiais.
- `evidencia_consultada` deve indicar os materiais efetivamente lidos, com caminho do PDF e página ou artigo quando aplicável. Se a decisão usar apenas ementa e trecho inicial, declare isso. A existência de um link não significa que o documento integral foi lido.
- `status_revisao`: `pendente` para linha sem julgamento; `preliminar` para julgamento baseado em leitura parcial; `revisado` somente após leitura suficiente dos dois textos para sustentar a justificativa. O status descreve a profundidade da revisão, não a certeza do cosseno.

O **par 01** reproduz exclusivamente o julgamento fornecido pelo usuário: assunto `relacionado`, objetivo `semelhante` e mecanismo `diferente`. O registro é `preliminar`, baseado nas ementas e nos trechos da primeira página dos dois PDFs. Os outros **11 pares** permanecem com os três julgamentos, a justificativa e a evidência vazios, e status `pendente`.

## Limitações desta leitura

As ementas resumem a proposição, e os trechos extraídos dos PDFs podem terminar antes de condições, exceções, justificativas ou alterações posteriores. A extração de texto pode trazer erros de espaçamento e caracteres. Uma leitura parcial pode apoiar uma hipótese preliminar, mas não demonstra equivalência jurídica, impacto social ou intenção completa dos autores. Na revisão posterior, consulte os dispositivos relevantes dos dois PDFs e registre eventuais mudanças de julgamento com a nova evidência.
