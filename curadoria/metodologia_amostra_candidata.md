# Metodologia da amostra candidata

- Seed de ordenação: `pln-legislativo-diverso-v1`; meta: 5 PDFs por tema.
- Anos: 2021, 2022, 2023, 2024, 2025. Em cada ano/tema, páginas 1, central e final do resultado por ID decrescente; IDs dessas páginas ordenados por SHA-256 da seed, tema, ano e ID.
- Primeira passagem: um PDF por ano/tema e preferência por primeiro autor ainda não representado; segunda passagem completa lacunas sob teto de três PDFs por autor; excesso só no último recurso e fica marcado.
- A classificação oficial filtra candidatos. A ementa precisa conter sinais distintos de domínio e ação; concorrência entre temas ou contexto insuficiente recebe `revisao_necessaria`.
- PDFs exigem cabeçalho coerente, leitura estrita, texto extraível, indicador de português, tamanho e páginas dentro dos limites. IDs e SHA-256 são únicos também em relação à amostra histórica.
- A triagem por ementa é conservadora e não substitui revisão humana integral. A API pode mudar; o manifesto fixa IDs, página de origem, seed, URLs e hashes, enquanto este relatório registra todas as páginas consultadas.

## Páginas consultadas

- educacao/2021: 1, 2, 4
- saude/2021: 1, 5, 10
- meio_ambiente/2021: 1, 2, 3
- seguranca/2021: 1, 2, 3
- educacao/2022: 1, 2, 3
- saude/2022: 1, 3, 5
- meio_ambiente/2022: 1, 2
- seguranca/2022: 1, 2, 3
- educacao/2023: 1, 4, 7
- saude/2023: 1, 5, 9
- meio_ambiente/2023: 1, 3, 5
- seguranca/2023: 1, 4, 7
- educacao/2024: 1, 3, 5
- saude/2024: 1, 4, 8
- meio_ambiente/2024: 1, 3, 5
- seguranca/2024: 1, 3, 5
- educacao/2025: 1, 4, 7
- saude/2025: 1, 7, 14
- meio_ambiente/2025: 1, 4, 7
- seguranca/2025: 1, 6, 11

## Resultado

- Total: 20 PDFs.
- Distribuição: {'educacao': 5, 'saude': 5, 'meio_ambiente': 5, 'seguranca': 5}.
- Primeiros autores distintos: 20; maior concentração: 1.
- Triagem de ementas: {'metadados_inconsistentes': 213, 'revisao_necessaria': 1787, 'fora_do_escopo': 2087, 'aprovada': 852}.
- Casos de revisão: consultar `triagem_candidatos.csv` (status `revisao_necessaria`).

## Documentos selecionados

- educacao: PL 2949/2021 (2021), Alexandre Frota; Domínio: ensino; ação: conscientizacao
- saude: PL 4454/2021 (2021), José Guimarães; Domínio: saude, doencas, sanitaria; ação: vigilancia, implementacao
- meio_ambiente: PL 1574/2021 (2021), Darci de Matos; Domínio: ambiental; ação: licenciamento
- seguranca: PL 2791/2021 (2021), Rose Modesto; Domínio: crimes, violencia; ação: denuncias, pena
- educacao: PL 2713/2022 (2022), Kim Kataguiri; Domínio: educacao; ação: avaliacao
- saude: PL 2715/2022 (2022), Célio Silveira; Domínio: saude; ação: diagnostico
- meio_ambiente: PL 2322/2022 (2022), Sargento Alexandre; Domínio: ambiental; ação: protecao, politica
- seguranca: PL 668/2022 (2022), Capitão Fábio Abreu; Domínio: trafico; ação: combate, repressivo
- educacao: PL 268/2023 (2023), Amom Mandel; Domínio: educacao; ação: curriculos
- saude: PL 5980/2023 (2023), Dr. Allan Garcês; Domínio: imunizacoes; ação: vacina, inclusao, implementacao
- meio_ambiente: PL 5031/2023 (2023), José Medeiros; Domínio: conservacao; ação: protecao
- seguranca: PL 2792/2023 (2023), Dani Cunha; Domínio: violencia; ação: prevencao
- educacao: PL 4580/2024 (2024), Marco Brasil; Domínio: educacao, estudante; ação: aulas, avaliacoes, acesso
- saude: PL 313/2024 (2024), Leo Prates; Domínio: saude; ação: tratamento
- meio_ambiente: PL 4386/2024 (2024), Fernando Mineiro; Domínio: ambiental, emissao; ação: licenciamento
- seguranca: PL 58/2024 (2024), Alberto Fraga; Domínio: criminal, crimes; ação: investigacao, fiscalizacao
- educacao: PL 142/2025 (2025), Giovani Cherini; Domínio: ensino, estudantes; ação: adaptacao
- saude: PL 6853/2025 (2025), Duda Ramos; Domínio: saude; ação: atendimento, assistencia
- meio_ambiente: PL 3293/2025 (2025), Raimundo Costa; Domínio: ambiental; ação: licenciamento
- seguranca: PL 6566/2025 (2025), André Fernandes; Domínio: crime; ação: pena
