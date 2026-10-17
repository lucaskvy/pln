# Dry-run da ingestão vetorial

- Manifesto: `curadoria/manifesto_corpus.csv` (todos os arquivos e hashes validados).
- Collection real planejada: `pln_legislacao_corpus`; modelo: `text-embedding-3-small`, 1536 dimensões.
- Versão de processamento: `pln-pdf-page-chunks-v1:6f8a8fed4c12cab8`; `enhance=False`.
- Tokens estimados: arredondamento de caracteres/4 por chunk; aproximação, não faturamento real.
- Nenhuma chamada à OpenAI nem escrita na collection real.

| ID | Tema | Arquivo | Páginas | Chunks | Tokens estimados |
| --- | --- | --- | ---: | ---: | ---: |
| 2296044 | educacao | `data/corpus_legislativo_candidato/educacao/PL_2949_2021_2296044.pdf` | 2 | 6 | 1112 |
| 2312624 | saude | `data/corpus_legislativo_candidato/saude/PL_4454_2021_2312624.pdf` | 3 | 7 | 1351 |
| **Total** | | | **5** | **13** | **2463** |

## Payload

Cada ponto tem ID UUIDv5 e os campos: `chunk_id`, `document_id`, `proposicao`, `ementa`, `source`, `file_name`, `file_name_safe`, `file_path`, `url_pdf`, `tema_coleta`, `tema_oficial`, `temas_oficiais`, `ano`, `data_apresentacao`, `primeiro_autor`, `primeiro_autor_id`, `sha256`, `page`, `page_number`, `chunk_index`, `total_chunks`, `chunk_size`, `content`, `content_sha256`, `processing_version`, `enhanced` e `minio_path`.

Exemplo do primeiro ponto (conteúdo abreviado apenas neste relatório):

```json
{
  "chunk_id": "7f1816d1-9cc4-5266-b21c-ba544ca8e708",
  "document_id": "2296044",
  "proposicao": "PL 2949/2021",
  "ementa": "As instituições de ensino médio e fundamental deverão estabelecer uma semana, anualmente, para a conscientização do descarte correto de lixo, fundamentalmente de lixo eletrônico.",
  "source": "PL_2949_2021_2296044.pdf",
  "file_name": "PL_2949_2021_2296044.pdf",
  "file_name_safe": "PL_2949_2021_2296044.pdf",
  "file_path": "data/corpus_legislativo_candidato/educacao/PL_2949_2021_2296044.pdf",
  "url_pdf": "https://www.camara.leg.br/proposicoesWeb/prop_mostrarintegra?codteor=2062819",
  "tema_coleta": "educacao",
  "tema_oficial": "Educação",
  "temas_oficiais": [
    {
      "codTema": 46,
      "relevancia": 0,
      "tema": "Educação"
    },
    {
      "codTema": 48,
      "relevancia": 0,
      "tema": "Meio Ambiente e Desenvolvimento Sustentável"
    }
  ],
  "ano": 2021,
  "data_apresentacao": "2021-08-24T15:27",
  "primeiro_autor": "Alexandre Frota",
  "primeiro_autor_id": "204544",
  "sha256": "2b02c25ea8d13ee1cc0ad6a37cb98b94f892a67e9e6d2eedca4cfd255f5268d0",
  "page": 0,
  "page_number": 1,
  "chunk_index": 0,
  "total_chunks": 6,
  "chunk_size": 925,
  "content": "CÂMARA DOS DEPUTADOS\nGabinete do Deputado Alexandre Frota – PSDB/SP\nPROJETO DE LEI N°                         DE 2021\n(Deputado Alexandre Frota)\nAs  instituições  de  ensino  médio…",
  "content_sha256": "a828b62cfd55d3515dbbb5bfe288a9ec3fbc845f32e398636cecee8cdaae608d",
  "processing_version": "pln-pdf-page-chunks-v1:6f8a8fed4c12cab8",
  "enhanced": false,
  "minio_path": ""
}
```

- Simulação Qdrant: 13 pontos com vetores sintéticos na collection em memória `pln_legislacao_corpus_dryrun_local`; retomada parcial, completude e payloads recuperados foram conferidos.

## Erros e incompatibilidades

Nenhum erro de manifesto, PDF, chunking, metadados ou simulação foi encontrado.
