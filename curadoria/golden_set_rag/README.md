# Golden set de perguntas do RAG

Entrega final: 3 perguntas para cada uma das 5 collections do Qdrant, feitas ao chat RAG do app.

| Arquivo | Conteúdo |
|---|---|
| [relatorio_golden_set.pdf](relatorio_golden_set.pdf) | Relatório: método, golden set, resultados, análise dos erros e prints |
| [golden_set_perguntas.json](golden_set_perguntas.json) | As 15 perguntas, com PL esperado, resposta de referência, evidências literais e fatos-chave |
| [resultados.json](resultados.json) / [resultados.csv](resultados.csv) | Rodada oficial: resposta gerada, trechos recuperados e veredito de cada pergunta |
| [metricas_recuperacao.json](metricas_recuperacao.json) / [metricas_recuperacao.csv](metricas_recuperacao.csv) | Recall@1/3/5 e MRR (seção 29 da aula), por documento e por trecho, por pergunta e por collection |
| [ampliado/golden_set_ampliado.json](ampliado/golden_set_ampliado.json) | Golden set ampliado, só de busca: 45 perguntas (as 15 oficiais + 30 novas), 9 por collection, com categoria, PL esperado e evidência literal |
| [ampliado/resultados_busca.json](ampliado/resultados_busca.json) / [ampliado/resultados_busca.csv](ampliado/resultados_busca.csv) | Busca densa, léxica e híbrida nas 45 perguntas: Recall@1/3/5/10 e MRR por documento e por trecho, por pergunta, categoria e collection |
| [analise_manual.json](analise_manual.json) | Revisão manual: causa de cada erro e ressalvas |
| [prints/](prints/) | `resposta_<ID>.png`: resposta e contexto; `busca_<ID>.png`: tela Busca Semântica do app |

**Resultado:** 10 de 15 perguntas deram certo. O PL esperado ficou entre os 3 trechos enviados ao LLM em todas as 15 (MRR por documento 1,00). Por trecho, o MRR cai para 0,66 e o Recall@3 é 0,70: a busca acha o PL certo, mas nem sempre o trecho com a resposta.

**Golden set ampliado (45 perguntas, só busca):** o PL certo vem quase sempre em 1º em qualquer modo (MRR por documento de 0,95 a 0,96). O trecho certo é mais difícil: o MRR por trecho foi 0,62 na densa, 0,74 na léxica e 0,70 na híbrida. Em perguntas com número de lei, a léxica foi melhor (MRR por documento 0,92 contra 0,62 da densa). Em paráfrases, a densa e a híbrida foram melhores (1,00 contra 0,76). Detalhes na seção 4 do relatório.

Para reproduzir a partir de um clone novo (a pasta `data/` não é versionada):

```bash
.venv/bin/python scripts/baixar_corpus_manifesto.py       # baixa os 120 PDFs e confere o SHA-256
.venv/bin/python scripts/ingerir_corpus.py --ingest --all  # indexa no Qdrant (precisa da OPENAI_API_KEY)
.venv/bin/python scripts/materializar_clusters_qdrant.py --apply  # cria as 4 collections de cluster
# suba o app (python app.py) e depois:
.venv/bin/python scripts/avaliar_golden_set_rag.py      # roda as perguntas no /api/chat
.venv/bin/python scripts/metricas_golden_set_rag.py     # Recall@K e MRR da rodada gravada (lê o Qdrant)
.venv/bin/python scripts/avaliar_busca_golden_set_ampliado.py  # 45 perguntas × busca densa, léxica e híbrida
.venv/bin/python scripts/gerar_relatorio_golden_set.py  # gera painel e relatório HTML
node scripts/prints_golden_set.js                       # tira os prints e gera o PDF (SO_PDF=1: só o PDF)
```
