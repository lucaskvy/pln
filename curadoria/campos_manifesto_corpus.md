# Campos do manifesto principal

`manifesto_corpus.csv` contém uma linha por proposição selecionada e caminhos relativos à raiz do repositório. Os 20 primeiros registros apontam para a amostra aprovada; os demais apontam para os novos PDFs. Campos textuais são UTF-8; `temas_oficiais` contém JSON.

| Campo | Significado |
| --- | --- |
| `id` | Identificador único da proposição na API da Câmara; chave recomendada do payload. |
| `tema_coleta` | Categoria única usada para preencher as cotas do corpus (`educacao`, `saude`, `meio_ambiente`, `seguranca`). |
| `tema_oficial` | Nome oficial da categoria correspondente ao `tema_coleta` na Câmara. |
| `proposicao` | Identificação legível, como `PL 2924/2023`. |
| `ano` | Ano da proposição e faixa de amostragem. |
| `data_apresentacao` | Data e hora de apresentação retornadas pela Câmara. |
| `primeiro_autor` | Nome do primeiro autor segundo a ordem oficial de assinatura. Pode ser uma comissão. |
| `primeiro_autor_id` | ID extraído do URI oficial do primeiro autor, quando disponível. |
| `primeiro_autor_uri` | URI retornado pelo endpoint oficial de autores. |
| `ementa` | Ementa oficial consultada no detalhe da proposição. |
| `temas_oficiais` | Lista JSON completa de objetos `codTema`, `tema` e `relevancia` retornada pela Câmara. Uma proposição pode ter vários temas. |
| `status_tema` | Resultado da regra lexical para o tema de seleção; apenas `aprovada` integra o corpus. |
| `justificativa_tema` | Sinais de domínio e ação que justificam a triagem temática. |
| `url_pdf` | URL oficial do inteiro teor utilizada no download. |
| `paginas` | Número de páginas lidas pelo `pypdf`. |
| `caracteres` | Comprimento do texto extraído, com espaços normalizados. |
| `tamanho_bytes` | Tamanho do PDF baixado, em bytes. |
| `sha256` | Hash SHA-256 dos bytes do PDF local. |
| `arquivo` | Caminho POSIX relativo ao repositório. |
| `pagina_origem` | Página da consulta `/proposicoes` que apresentou o candidato. |
| `seed` | Seed textual da ordenação determinística. |
| `limite_autor_excedido` | `sim`/`nao`; no corpus definitivo todos os registros são `nao`. |

Na ingestão futura, `id`, `proposicao`, `ano`, `data_apresentacao`, `primeiro_autor`, `primeiro_autor_id`, `tema_coleta`, `tema_oficial`, `temas_oficiais`, `ementa`, `url_pdf`, `arquivo`, `paginas` e `sha256` podem ser copiados para o payload de cada chunk. `tema_coleta` serve para a distribuição desta amostra; **não substitui** `temas_oficiais` como descrição da classificação legislativa. Se os nomes dos temas forem usados como filtro no Qdrant, extraia-os do JSON completo. O `id` da proposição deve acompanhar cada chunk para evitar documentos duplicados entre categorias.
