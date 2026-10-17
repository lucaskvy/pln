# Preparação da ingestão vetorial

## Ambiente e escopo

- `Dockerfile`, `requirements.txt` e `env.example` foram inspecionados e mantidos sem alterações. O `docker-compose.yml` recebeu apenas os bindings locais das portas 6333 e 6334 do Qdrant. O repositório não fornece `.env.example`; o arquivo de exemplo chama-se `env.example`.
- A regra que ignorava `.dockerignore` foi removida de `.gitignore`, para que o filtro de contexto possa ser versionado junto com o projeto.
- Docker 29.9.1, Compose v5.6.0 e daemon Docker 29.9.1 responderam. A imagem local `pln-rag-ingestao:local` foi construída a partir do Dockerfile da aplicação. O `.dockerignore` novo deixou o contexto de build em cerca de 1,22 MB na primeira construção e exclui `.env`, ambientes virtuais, `data/`, `curadoria/`, `uploads/`, `volumes/`, PDFs e arquivos sensíveis.
- O `.env` foi preparado localmente pelo usuário; `docker compose config --quiet` passou. Apenas o serviço `qdrant` foi iniciado. Não foram instaladas dependências adicionais na `.venv` auxiliar.
- A imagem construída emitiu avisos de compatibilidade do `requests` com versões resolvidas de `urllib3`/`chardet` e um aviso de depreciação criptográfica do `pypdf`. O dry-run concluiu; esses avisos pertencem às dependências atuais do template e merecem revisão antes da operação contínua, sem exigir alteração do template nesta etapa.

## Processamento

`scripts/ingerir_corpus.py` lê apenas `manifesto_corpus.csv` como índice de documentos. Antes de processar qualquer PDF, valida todas as 120 linhas: ID, caminho relativo dentro do repositório, presença do arquivo, assinatura e fim de PDF, tamanho, SHA-256, ano/data e temas oficiais. Uma divergência interrompe a execução.

O `DocumentProcessor` do template usa `RecursiveCharacterTextSplitter` com `CHUNK_SIZE`, `CHUNK_OVERLAP` e separadores definidos em `src/config.py` e `src/document_processor.py`. Seu caminho usual junta páginas e aplica normalizações/fallbacks ASCII. O script auxiliar usa **o mesmo splitter e os mesmos parâmetros**, mas extrai cada página com `pypdf` e divide o texto dessa página separadamente. Isso mantém `page` (base zero), `page_number` (base um), acentos e conteúdo original dos chunks. A codificação UTF-8 é validada estritamente; não há substituição silenciosa de caracteres nem chamada ao LLM (`enhance=False`). A separação por página pode produzir mais chunks do que a rotina de upload, uma diferença intencional para preservar a origem de cada trecho.

O payload mantém os nomes `content`, `file_name_safe`, `chunk_index` e `chunk_id` usados pela busca e pelo estudo de entidades do template, além de ID da proposição, nome e caminho relativo, URL, ementa, tema de seleção, todos os temas oficiais, ano, primeiro autor, SHA-256, página e versão de processamento. O ID do ponto é UUIDv5 derivado de collection, ID da proposição e índice global do chunk; nunca é `0`. A versão de processamento incorpora versões de `pypdf` e `langchain-text-splitters`, parâmetros de chunking e versão do esquema do payload.

Para a ingestão real, o script usa `QdrantVectorStore` para conexão, criação da collection e composição dos vetores nomeados `dense` e `sparse`. Usa o modelo configurado pelo `EmbeddingManager` (`text-embedding-3-small`, 1536 dimensões), mas chama diretamente `model.embed_query()` porque `get_embedding()` contém fallback ASCII. Embeddings ausentes, zerados, não numéricos, não finitos ou com dimensão divergente interrompem a inserção. A mesma validação é aplicada aos pontos já presentes, e o vetor esparso também precisa ter índices e valores válidos. Sem `OPENAI_API_KEY`, o script encerra antes de criar a collection. A collection esperada é `pln_legislacao_corpus`; o template cria seu ponto de metadados ID `0`, e os chunks recebem somente UUIDs sem sobrescrevê-lo.

Antes do primeiro embedding de cada documento, o script consulta todos os seus pontos pelo `document_id`. Só considera a proposição completa se **todos** os IDs esperados estiverem presentes com payload integral, SHA-256, versão, página e vetores denso/esparso válidos. Se apenas parte existe, gera embeddings somente para os chunks ausentes e confere o conjunto novamente após cada documento. Pontos extras, metadados divergentes ou versão antiga interrompem a execução para revisão, sem sobrescrita automática. O manifesto não é modificado.

## Dry-run executado

O dry-run foi executado na imagem da aplicação com rede desativada, `data/` montado somente para leitura e `curadoria/` montado para gravar apenas o relatório:

```bash
docker build -t pln-rag-ingestao:local .
docker run --rm --network none --user "$(id -u):$(id -g)" \
  --mount "type=bind,source=$PWD/data,target=/app/data,readonly" \
  --mount "type=bind,source=$PWD/curadoria,target=/app/curadoria" \
  --entrypoint python pln-rag-ingestao:local \
  scripts/ingerir_corpus.py --simulate-qdrant
```

O resultado completo, com IDs, arquivos, páginas, chunks, estimativa de tokens e exemplo de payload, está em `dry_run_ingestao.md`. A simulação utilizou uma collection **em memória** chamada `pln_legislacao_corpus_dryrun_local` e vetores sintéticos. Ela testou a detecção de ingestão parcial, a retomada dos chunks ausentes e a recuperação integral de 13 payloads. Não houve chamada à OpenAI nem escrita em Qdrant persistente.

## Antes da primeira ingestão real de dois PDFs

1. O `.env` local já existe e o Compose foi validado. Qdrant está saudável; `/readyz` retornou 200, a API de collections retornou 401 sem chave e 200 com a chave. A chave configurada não é igual à de `env.example`. O diretório `./volumes/qdrant` está montado em `/qdrant/storage` com escrita; a sobrevivência a um reinício não foi testada. A collection real ainda não existe; o schema do template foi validado em Qdrant em memória: vetor `dense` com 1536 dimensões, vetor `sparse` e metadados no ponto ID `0`.
2. As portas 6333 e 6334 foram vinculadas a `127.0.0.1` no `docker-compose.yml`. Apenas Qdrant foi recriado com `--no-deps --force-recreate`; o mesmo diretório `./volumes/qdrant` permaneceu montado. O healthcheck concluiu como `healthy`.
3. `OPENAI_API_KEY` está configurada no `.env` local, sem exibição do valor. O `.env` é ignorado pelo Git e não está dentro da imagem `pln-rag-ingestao:local`. O checksum do script na imagem corresponde ao arquivo local. O dry-run com rede desativada validou os dois PDFs e 13 chunks com o ambiente atual.
4. Executar **explicitamente** os IDs `2296044` e `2312624` em modo real. Um exemplo em Linux, usando a porta local publicada pelo Compose, é:

```bash
docker run --rm --network host --env-file .env \
  -e QDRANT_HOST=127.0.0.1 \
  --mount "type=bind,source=$PWD/data,target=/app/data,readonly" \
  --mount "type=bind,source=$PWD/curadoria,target=/app/curadoria,readonly" \
  --entrypoint python pln-rag-ingestao:local \
  scripts/ingerir_corpus.py --ingest --ids 2296044 2312624
```

5. Reexecutar o mesmo comando para confirmar que nenhum embedding adicional é gerado quando os 13 chunks estão completos. Conferir busca e estudo de entidades na aplicação antes de ampliar a ingestão.

A execução real acima **não** foi realizada nesta etapa.
