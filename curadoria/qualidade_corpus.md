# Qualidade do corpus — 120 PDFs

## Resultado

- PDFs: 120; proposições únicas: 120; hashes únicos: 120.
- Páginas: 503; caracteres extraíveis: 909650; bytes: 27883862.
- Primeiros autores distintos: 120; maior concentração: 1; sem ID de autor: 0.
- PDFs com mais de um tema oficial: 97; com seção de justificação detectada: 118.
- Duplicatas de ID, SHA-256 ou ementa: 0, 0, 0.
- Maior similaridade de conjuntos de cinco palavras: 0.070, entre IDs 2475830 e 2408689; limiar de exclusão: 0.55.
- Pares com similaridade ≥ 0,25: 0.

## Distribuição

| Tema de seleção | 2021 | 2022 | 2023 | 2024 | 2025 | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| educacao | 6 | 6 | 6 | 6 | 6 | 30 |
| saude | 6 | 6 | 6 | 6 | 6 | 30 |
| meio_ambiente | 6 | 6 | 6 | 6 | 6 | 30 |
| seguranca | 6 | 6 | 6 | 6 | 6 | 30 |
| Total | 24 | 24 | 24 | 24 | 24 | 120 |

## Triagem e rejeições

- Registros consultados: 4939; status temático: {'metadados_inconsistentes': 213, 'revisao_necessaria': 1787, 'fora_do_escopo': 2087, 'aprovada': 852}.
- Resultado da coleta: {'nao_consultado': 4799, 'selecionado_no_corpus': 135, 'erro': 4, 'revisao_manual_sem_dispositivo_substantivo': 1}.
- Linhas de triagem selecionadas: 135; IDs únicos nessas linhas: 120. Um ID pode aparecer em mais de um tema oficial consultado.
- Motivos por candidato: `triagem_corpus_30_por_tema.csv`. Páginas e parâmetros: `paginas_corpus_30_por_tema.json`.
- A classificação de ementa é uma triagem conservadora. Os casos `revisao_necessaria` ficam fora do corpus até revisão humana.

## Verificações

- Cada PDF foi reaberto em modo estrito e conferido quanto a cabeçalho, ano, páginas, texto em português, Art. 1º, tamanho e SHA-256.
- Os 20 registros aprovados foram comparados integralmente com o manifesto da amostra; a amostra histórica foi mantida separada.
- Erros: 0.

## Inspeção temática de casos limítrofes

A leitura das ementas dos 100 documentos adicionados e de PDFs selecionados para inspeção confirmou dispositivos ligados aos temas de coleta. O PL 4514/2024 (ID 2471756) combina educação inclusiva e segurança escolar; foi mantido em Educação porque estabelece medidas para o ambiente escolar e a Câmara inclui Educação entre os temas oficiais. O PL 3998/2025 (ID 2545792) trata do financiamento de ações de saúde visual, auditiva e terapêutica para alunos; foi mantido em Saúde, preservando também a classificação oficial de Educação. O PL 366/2023 (ID 2347288) estabelece protocolo de prevenção e atendimento à violência sexual; foi mantido em Segurança Pública. O substituto ambiental, PL 2924/2023 (ID 2367101), modifica a fiscalização ambiental e o enquadramento de transporte de cargas perigosas.

O PL 2658/2023 (ID 2363262) passou nas verificações técnicas, mas apenas institui uma data comemorativa na parte normativa. Foi retirado do corpus, preservado para revisão e substituído. Dois PDFs do corpus não apresentam uma seção de justificação detectável pelo texto extraído (IDs 2296044 e 2311272); ambos têm dispositivo `Art. 1º`, texto extraível e mais de 1.500 caracteres. A inspeção manual descrita aqui é pontual; a validação técnica e a triagem de ementa cobrem todos os 120 documentos.
