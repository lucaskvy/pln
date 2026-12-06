# Golden set de perguntas do RAG

Entrega final: 3 perguntas para cada uma das 5 collections do Qdrant, feitas ao chat RAG do app.

| Arquivo | Conteúdo |
|---|---|
| [relatorio_golden_set.pdf](relatorio_golden_set.pdf) | Relatório: método, golden set, resultados, análise dos erros e prints |
| [golden_set_perguntas.json](golden_set_perguntas.json) | As 15 perguntas, com PL esperado, resposta de referência, evidências literais e fatos-chave |
| [resultados.json](resultados.json) / [resultados.csv](resultados.csv) | Rodada oficial: resposta gerada, trechos recuperados e veredito de cada pergunta |
| [analise_manual.json](analise_manual.json) | Revisão manual: causa de cada erro e ressalvas |
| [prints/](prints/) | `resposta_<ID>.png`: resposta e contexto; `busca_<ID>.png`: tela Busca Semântica do app |

**Resultado:** 10 de 15 perguntas deram certo. O PL esperado ficou entre os 3 trechos enviados ao LLM em todas as 15.

Para reproduzir a partir de um clone novo (a pasta `data/` não é versionada):

```bash
.venv/bin/python scripts/baixar_corpus_manifesto.py       # baixa os 120 PDFs e confere o SHA-256
.venv/bin/python scripts/ingerir_corpus.py --ingest --all  # indexa no Qdrant (precisa da OPENAI_API_KEY)
.venv/bin/python scripts/materializar_clusters_qdrant.py --apply  # cria as 4 collections de cluster
# suba o app (python app.py) e depois:
.venv/bin/python scripts/avaliar_golden_set_rag.py      # roda as perguntas no /api/chat
.venv/bin/python scripts/gerar_relatorio_golden_set.py  # gera painel e relatório HTML
node scripts/prints_golden_set.js                       # tira os prints e gera o PDF
```
