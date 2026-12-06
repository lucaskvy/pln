#!/usr/bin/env python3
"""Gera o painel de respostas e o relatório HTML do golden set de perguntas.

Lê golden_set_perguntas.json, resultados.json e analise_manual.json e escreve:
- curadoria/golden_set_rag/painel_respostas.html: um cartão por pergunta
  (base dos prints das respostas);
- curadoria/golden_set_rag/relatorio_golden_set.html: relatório completo, que
  scripts/prints_golden_set.js converte em PDF.

Uso: .venv/bin/python scripts/gerar_relatorio_golden_set.py
"""

from __future__ import annotations

import csv
import html
import json
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "curadoria/golden_set_rag"
MANIFEST = ROOT / "curadoria/manifesto_corpus.csv"

COLLECTIONS = {
    "pln_legislacao_corpus": ("Coleção original", "120 PDFs · 1.289 chunks"),
    "pln_cluster_0_saude": ("Cluster 0 · Saúde", "32 PDFs · 308 chunks"),
    "pln_cluster_1_seguranca": ("Cluster 1 · Segurança", "30 PDFs · 308 chunks"),
    "pln_cluster_2_meio_ambiente": ("Cluster 2 · Meio Ambiente", "29 PDFs · 401 chunks"),
    "pln_cluster_3_educacao": ("Cluster 3 · Educação", "29 PDFs · 272 chunks"),
}

CSS = """
:root { --ink:#1f2328; --muted:#59636e; --line:#d1d9e0; --soft:#f6f8fa;
        --ok:#1a7f37; --ok-bg:#dafbe1; --bad:#cf222e; --bad-bg:#ffebe9; --warn:#9a6700; --warn-bg:#fff8c5; }
* { box-sizing: border-box; }
body { font-family: "Inter", "Segoe UI", system-ui, -apple-system, sans-serif; color: var(--ink);
       margin: 0; line-height: 1.5; font-size: 13.5px; }
h1 { font-size: 26px; margin: 0 0 6px; }
h2 { font-size: 19px; margin: 28px 0 10px; padding-bottom: 6px; border-bottom: 1px solid var(--line); }
h3 { font-size: 15px; margin: 18px 0 6px; }
p { margin: 6px 0; }
code { font-family: "JetBrains Mono", ui-monospace, monospace; font-size: 12px; background: var(--soft);
       padding: 1px 4px; border-radius: 4px; }
table { border-collapse: collapse; width: 100%; margin: 8px 0 12px; font-size: 12.5px; }
th, td { border: 1px solid var(--line); padding: 5px 7px; vertical-align: top; text-align: left; }
th { background: var(--soft); font-weight: 600; }
td.num { text-align: right; font-variant-numeric: tabular-nums; }
.pill { display: inline-block; padding: 1px 9px; border-radius: 999px; font-weight: 600; font-size: 12px; }
.ok { color: var(--ok); background: var(--ok-bg); }
.bad { color: var(--bad); background: var(--bad-bg); }
.warn { color: var(--warn); background: var(--warn-bg); }
.card { border: 1px solid var(--line); border-radius: 10px; padding: 16px 18px; margin: 0 0 16px;
        background: #fff; break-inside: avoid; }
.card-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 8px; }
.card-id { font-weight: 700; font-size: 14px; }
.chip { border: 1px solid var(--line); border-radius: 6px; padding: 1px 7px; font-size: 12px; color: var(--muted); }
.card-head .pill { margin-left: auto; }
.question { font-size: 15px; font-weight: 600; margin: 4px 0 10px; }
.label { font-size: 11px; text-transform: uppercase; letter-spacing: .04em; color: var(--muted);
         font-weight: 600; margin: 10px 0 4px; }
.answer { background: var(--soft); border-left: 3px solid #8c959f; border-radius: 6px; padding: 8px 12px; }
.answer p, .answer li { margin: 3px 0; }
.answer ul, .answer ol { margin: 4px 0; padding-left: 20px; }
.answer h1, .answer h2, .answer h3 { font-size: 13.5px; border: 0; margin: 6px 0 2px; padding: 0; }
.ref { border-left: 3px solid var(--ok); padding: 4px 12px; color: #24292f; }
.why { border-left: 3px solid var(--bad); background: var(--bad-bg); padding: 6px 12px; border-radius: 6px; }
.why.warn { border-left-color: var(--warn); background: var(--warn-bg); }
.facts span { display: inline-block; margin: 2px 6px 2px 0; }
.src td { font-size: 12px; }
.mark-ok { color: var(--ok); font-weight: 700; }
.mark-bad { color: var(--bad); font-weight: 700; }
.figure { margin: 10px 0 18px; break-inside: avoid; }
.figure img { width: 100%; border: 1px solid var(--line); border-radius: 6px; }
.caption { color: var(--muted); font-size: 12px; margin-top: 4px; }
.cover { padding: 60px 0 30px; border-bottom: 2px solid var(--ink); margin-bottom: 20px; }
.cover .sub { font-size: 15px; color: var(--muted); }
.kpis { display: flex; gap: 12px; margin: 14px 0; }
.kpi { flex: 1; border: 1px solid var(--line); border-radius: 8px; padding: 10px 12px; }
.kpi b { display: block; font-size: 22px; }
.kpi span { color: var(--muted); font-size: 12px; }
.page-break { break-before: page; }
table.fixed { table-layout: fixed; }
table.fixed code { word-break: break-all; font-size: 11px; }
"""


def esc(text: str) -> str:
    return html.escape(str(text), quote=True)


def load():
    golden = json.loads((DIR / "golden_set_perguntas.json").read_text(encoding="utf-8"))
    results = json.loads((DIR / "resultados.json").read_text(encoding="utf-8"))
    notes = json.loads((DIR / "analise_manual.json").read_text(encoding="utf-8"))["notas"]
    with MANIFEST.open(newline="", encoding="utf-8") as handle:
        props = {row["id"]: row["proposicao"] for row in csv.DictReader(handle)}
    return golden, results, notes, props


def verdict_pill(result: dict, note: dict | None) -> str:
    if result["resultado"] == "acerto":
        if note and "ressalva" in note.get("veredito_manual", ""):
            return '<span class="pill warn">DEU CERTO (com ressalva)</span>'
        return '<span class="pill ok">DEU CERTO</span>'
    return '<span class="pill bad">DEU ERRADO</span>'


def card(result: dict, note: dict | None, props: dict) -> str:
    expected = set(result["posicao_pl_esperado"])
    rows = []
    for src in result["trechos_recuperados"][:3]:
        hit = src["document_id"] in expected
        mark = '<span class="mark-ok">✓ esperado</span>' if hit else '<span class="mark-bad">outro PL</span>'
        rows.append(
            f"<tr><td class='num'>{src['rank']}</td><td>{esc(props.get(src['document_id'], src['document_id']))}</td>"
            f"<td class='num'>{src['chunk_index']}</td><td class='num'>{src['score'] * 100:.1f}%</td><td>{mark}</td>"
            f"<td>{esc(src['trecho'][:150])}…</td></tr>"
        )
    facts = "".join(
        f"<span class='{'mark-ok' if ok else 'mark-bad'}'>{'✓' if ok else '✗'} {esc(f.split('|')[0])}</span>"
        for f, ok in result["fatos_chave"].items()
    )
    why = ""
    if note and note.get("explicacao") and (result["resultado"] == "erro" or "ressalva" in note.get("veredito_manual", "")):
        cls = "why" if result["resultado"] == "erro" else "why warn"
        title = "Por que deu errado" if result["resultado"] == "erro" else "Ressalva"
        why = f"<div class='label'>{title}: {esc(note['causa'])}</div><div class='{cls}'>{esc(note['explicacao'])}</div>"
    name, _ = COLLECTIONS[result["collection"]]
    answer_html = markdown.markdown(result["resposta_gerada"])
    return f"""
<div class="card" id="card-{esc(result['id'])}">
  <div class="card-head">
    <span class="card-id">{esc(result['id'])}</span>
    <span class="chip">collection: <code>{esc(result['collection'])}</code></span>
    <span class="chip">{esc(name)}</span>
    <span class="chip">tipo: {esc(result['tipo'])}</span>
    {verdict_pill(result, note)}
  </div>
  <div class="question">❓ {esc(result['pergunta'])}</div>
  <div class="label">Resposta do chat RAG (POST /api/chat · gpt-4o-mini · processed_by={esc(result['processed_by'])})</div>
  <div class="answer">{answer_html}</div>
  <div class="label">Trechos enviados ao LLM (top 3 da busca densa)</div>
  <table class="src"><tr><th>#</th><th>PL</th><th>chunk</th><th>cosseno</th><th>PL esperado?</th><th>início do trecho</th></tr>{''.join(rows)}</table>
  <div class="label">Fatos-chave na resposta</div>
  <div class="facts">{facts}</div>
  <div class="label">Resposta de referência (golden set) · {esc(', '.join(result['proposicoes_esperadas']))}</div>
  <div class="ref">{esc(result['resposta_referencia'])}</div>
  {why}
</div>"""


def page(title: str, body: str, width: int | None = None) -> str:
    style = CSS + (f"body {{ width: {width}px; padding: 16px; background: #fff; }}" if width else "")
    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>{esc(title)}</title>
<style>{style}</style></head><body>{body}</body></html>
"""


def report(golden: dict, results: dict, notes: dict, props: dict) -> str:
    res = results["resultados"]
    meta = results["meta"]
    by_id = {r["id"]: r for r in res}
    ok = [r for r in res if r["resultado"] == "acerto"]
    bad = [r for r in res if r["resultado"] == "erro"]
    rec = sum(r["recuperacao_ok"] for r in res)
    ev = sum(all(r["evidencia_no_contexto"].values()) for r in res)

    # Recall@K e MRR (seção 29 da aula), calculados por scripts/metricas_golden_set_rag.py.
    met = json.loads((DIR / "metricas_recuperacao.json").read_text(encoding="utf-8"))
    g = met["geral"]

    def n(x: float) -> str:
        return f"{x:.2f}".replace(".", ",")

    def metric_cells(s: dict, level: str) -> str:
        return "".join(f"<td class='num'>{n(s[f'{level}_{m}'])}</td>" for m in ("recall@1", "recall@3", "recall@5", "mrr"))

    metric_overall = (f"<tr><td>Documento (PL)</td>{metric_cells(g, 'doc')}</tr>"
                      f"<tr><td>Trecho (chunk com a evidência)</td>{metric_cells(g, 'trecho')}</tr>")
    metric_coll = "".join(
        f"<tr><td><code>{esc(c)}</code></td>{metric_cells(s, 'doc')}{metric_cells(s, 'trecho')}</tr>"
        for c, s in met["por_collection"].items()
    )
    # Golden set ampliado (só busca): scripts/avaliar_busca_golden_set_ampliado.py
    amp_golden = json.loads((DIR / "ampliado/golden_set_ampliado.json").read_text(encoding="utf-8"))
    amp = json.loads((DIR / "ampliado/resultados_busca.json").read_text(encoding="utf-8"))
    modes = {"densa": "Densa", "lexica": "Léxica (esparsa)", "hibrida": "Híbrida (RRF)"}
    cats = {"semantica": "Semântica (paráfrase)", "lexical": "Lexical", "codigo": "Número de lei/artigo",
            "sigla": "Sigla", "linguagem_natural": "Linguagem natural", "dificil": "Difícil/ambígua"}
    ag = amp["geral"]
    amp_overall = "".join(
        f"<tr><td>{label}</td>" + "".join(f"<td class='num'>{n(ag[m][k])}</td>" for k in (
            "doc_recall@1", "doc_recall@3", "doc_recall@10", "doc_mrr",
            "trecho_recall@1", "trecho_recall@3", "trecho_recall@10", "trecho_mrr")) + "</tr>"
        for m, label in modes.items())
    amp_cat = "".join(
        f"<tr><td>{cats[c]}</td><td class='num'>{v['densa']['perguntas']}</td>"
        + "".join(f"<td class='num'>{n(v[m]['doc_mrr'])}</td>" for m in modes)
        + "".join(f"<td class='num'>{n(v[m]['trecho_mrr'])}</td>" for m in modes) + "</tr>"
        for c, v in amp["por_categoria"].items())
    amp_coll = "".join(
        f"<tr><td><code>{esc(c)}</code></td>"
        + "".join(f"<td class='num'>{n(v[m]['doc_mrr'])}</td>" for m in modes)
        + "".join(f"<td class='num'>{n(v[m]['trecho_mrr'])}</td>" for m in modes) + "</tr>"
        for c, v in amp["por_collection"].items())
    novas = [q for q in amp_golden["perguntas"] if q["origem"] == "ampliacao"]
    amp_questions = "".join(
        f"<tr><td>{esc(q['id'])}</td><td>{esc(cats[q['categoria']])}</td><td>{esc(q['pergunta'])}</td>"
        f"<td>{esc(', '.join(q['proposicoes_esperadas']))}</td></tr>" for q in novas)
    oficiais_ranking = json.loads((DIR / "resultados.json").read_text(encoding="utf-8"))["resultados"]
    same_rank = sum(
        [f"{t['document_id']}#{t['chunk_index']}" for t in r["trechos_recuperados"]]
        == next(p["ranking"][:5] for p in amp["por_pergunta"] if p["id"] == r["id"] and p["modo"] == "densa")
        for r in oficiais_ranking)
    pc = amp["por_categoria"]

    # Trechos com evidência que ficaram fora dos 3 do contexto: são vizinhos de algum dos 3?
    missing = neighbor = 0
    for q in met["por_pergunta"]:
        top3 = [tuple(x.split("#")) for x in q["trechos_recuperados"][:3]]
        near = {(d, str(int(c) + o)) for d, c in top3 for o in (-1, 1)}
        for chunk in q["trechos_relevantes"]:
            key = tuple(chunk.split("#"))
            if key not in top3 and q["trecho_recall@3"] < 1:
                missing += 1
                neighbor += key in near

    golden_rows = "".join(
        f"<tr><td>{esc(q['id'])}</td><td><code>{esc(q['collection'])}</code></td><td>{esc(q['pergunta'])}</td>"
        f"<td>{esc(', '.join(q['proposicoes_esperadas']))}</td><td>{esc(q['resposta_referencia'])}</td></tr>"
        for q in golden["perguntas"]
    )
    coll_rows = []
    for coll, (name, size) in COLLECTIONS.items():
        rs = [r for r in res if r["collection"] == coll]
        coll_rows.append(
            f"<tr><td><code>{coll}</code></td><td>{esc(name)}</td><td>{esc(size)}</td>"
            f"<td class='num'>{sum(r['recuperacao_ok'] for r in rs)}/{len(rs)}</td>"
            f"<td class='num'>{sum(r['resultado'] == 'acerto' for r in rs)}/{len(rs)}</td></tr>"
        )
    result_rows = "".join(
        f"<tr><td>{esc(r['id'])}</td><td>{verdict_pill(r, notes.get(r['id']))}</td>"
        f"<td>{'✓' if r['recuperacao_ok'] else '✗'} (posição {', '.join(str(v) for v in r['posicao_pl_esperado'].values())})</td>"
        f"<td>{'✓' if all(r['evidencia_no_contexto'].values()) else '✗'}</td>"
        f"<td>{sum(r['fatos_chave'].values())}/{len(r['fatos_chave'])}</td>"
        f"<td>{esc(notes.get(r['id'], {}).get('causa', '')) or '—'}</td></tr>"
        for r in res
    )

    def figures(ids: list[str], kind: str) -> str:
        out = []
        for qid in ids:
            r = by_id[qid]
            if kind == "resposta":
                out.append(f"<div class='figure'><img src='prints/resposta_{qid}.png'><div class='caption'>"
                           f"Print {qid}: resposta do chat e trechos usados como contexto.</div></div>")
            else:
                out.append(f"<div class='figure'><img src='prints/busca_{qid}.png'><div class='caption'>"
                           f"Print {qid}: tela Busca Semântica do RAG-Demo, collection <code>{esc(r['collection'])}</code>, "
                           f"com a mesma pergunta. Mostra os trechos recuperados, em ordem. O rótulo “unknown” aparece "
                           f"porque as collections de cluster não têm o ponto de metadados ID 0. O número com # é o índice do chunk; "
                           f"no chunk 0 a tela mostra a posição na lista, porque o template usa <code>chunk_index || (index + 1)</code>.</div></div>")
        return "".join(out)

    body = f"""
<div class="cover">
  <h1>Golden set e avaliação de perguntas do RAG legislativo</h1>
  <div class="sub">Processamento de Linguagem Natural · Entrega final · Lucas de Souza</div>
  <p>Corpus: 120 Projetos de Lei da Câmara dos Deputados (2021–2025) indexados no Qdrant, na coleção original e em 4 collections por cluster.
  Rodada oficial executada em {esc(meta['executado_em'][:10])}. A seção 4 amplia o golden set para {amp['meta']['perguntas']} perguntas
  e compara as buscas densa, léxica e híbrida.</p>
  <div class="kpis">
    <div class="kpi"><b>{meta['acertos']}/{meta['total']}</b><span>perguntas deram certo</span></div>
    <div class="kpi"><b>{rec}/{len(res)}</b><span>PL esperado entre os 3 trechos do contexto</span></div>
    <div class="kpi"><b>{ev}/{len(res)}</b><span>trecho com a evidência entre os 3 do contexto</span></div>
    <div class="kpi"><b>{n(g['doc_mrr'])} / {n(g['trecho_mrr'])}</b><span>MRR por documento / por trecho</span></div>
    <div class="kpi"><b>5 × 3</b><span>collections × perguntas</span></div>
  </div>
</div>

<h2>1. O que foi avaliado</h2>
<p>O sistema é o RAG-Demo da disciplina, aplicado ao corpus legislativo do projeto. Cada PDF foi dividido em chunks de 1.000 caracteres com 200 de sobreposição, página a página. Os chunks foram transformados em vetores com o <code>text-embedding-3-small</code> (1.536 dimensões) e gravados no Qdrant. A pergunta passa pelo mesmo modelo, a busca densa por cosseno devolve 5 trechos, e o chat envia os 3 primeiros ao <code>gpt-4o-mini</code>, que escreve a resposta.</p>
<p>O golden set tem <b>3 perguntas para cada uma das 5 collections</b>. Cada pergunta foi escrita a partir do texto de um PDF e tem o PL esperado, uma resposta de referência, os trechos literais que comprovam a resposta e os fatos-chave que a resposta precisa conter. As perguntas variam entre diretas, de detalhe (um número, um prazo, uma pena) e uma multi-documento, que exige juntar dois PLs.</p>

<h3>Collections</h3>
<table><tr><th>Collection</th><th>Interpretação</th><th>Tamanho</th><th>PL certo no contexto</th><th>Deram certo</th></tr>{''.join(coll_rows)}</table>
<p>As collections de cluster vêm do K-Means exploratório (k=4) sobre os vetores dos documentos. Os nomes dos temas são interpretação, não classificação oficial.</p>

<h3>Critérios</h3>
<table>
<tr><th>Critério</th><th>Quando conta como acerto</th></tr>
<tr><td>Recuperação</td><td>O PL esperado aparece entre os 3 primeiros trechos, que são os enviados ao LLM. Na pergunta multi-documento, os dois PLs precisam aparecer.</td></tr>
<tr><td>Resposta</td><td>A resposta gerada contém todos os fatos-chave da pergunta, sem diferenciar acento ou maiúsculas.</td></tr>
<tr><td><b>Pergunta deu certo</b></td><td>Recuperação e resposta corretas.</td></tr>
<tr><td>Diagnóstico (fora do veredito)</td><td>O trecho literal com a evidência está entre os 3 enviados ao LLM.</td></tr>
<tr><td>Recall@K e MRR</td><td>Métricas da seção 29 da aula, calculadas sobre os 5 trechos que a busca devolveu, por documento e por trecho (seção 3).</td></tr>
</table>
<p>Todas as respostas foram revisadas à mão contra os PDFs. A revisão manteve os vereditos automáticos e registrou a causa de cada erro.</p>

<h2>2. Golden set</h2>
<table class="fixed"><colgroup><col style="width:9%"><col style="width:15%"><col style="width:30%"><col style="width:10%"><col style="width:36%"></colgroup>
<tr><th>ID</th><th>Collection</th><th>Pergunta</th><th>PL esperado</th><th>Resposta de referência</th></tr>{golden_rows}</table>

<h2 class="page-break">3. Resultados</h2>
<table><tr><th>ID</th><th>Resultado</th><th>PL no contexto</th><th>Evidência no contexto</th><th>Fatos-chave</th><th>Causa do erro / ressalva</th></tr>{result_rows}</table>

<h3>Recall@K e MRR</h3>
<p>Seguem a seção 29 da aula. <b>Recall@K</b> é a fração dos itens relevantes que aparece entre os K primeiros resultados. <b>MRR</b> é a média de 1/posição do primeiro resultado relevante. Os valores saem da mesma rodada, sem novas buscas.</p>
<ul>
<li><b>Por documento</b> (seções 29.24 e 29.25): relevante é o PL esperado. Os <code>document_id</code> dos trechos são deduplicados mantendo a ordem.</li>
<li><b>Por trecho</b>: relevante é o chunk do PL esperado que contém a evidência literal da pergunta. Recall@K é a fração das evidências presentes em algum dos K primeiros trechos.</li>
</ul>
<p>K=3 corresponde aos trechos que o chat envia ao LLM. K=5 é tudo o que a busca devolveu.</p>
<table><tr><th>Nível</th><th>Recall@1</th><th>Recall@3</th><th>Recall@5</th><th>MRR</th></tr>{metric_overall}</table>
<table><tr><th rowspan="2">Collection</th><th colspan="4">Documento</th><th colspan="4">Trecho</th></tr>
<tr><th>R@1</th><th>R@3</th><th>R@5</th><th>MRR</th><th>R@1</th><th>R@3</th><th>R@5</th><th>MRR</th></tr>{metric_coll}</table>
<p>Os valores por pergunta estão em <code>metricas_recuperacao.csv</code>. Por documento, o Recall@1 só fica abaixo de 1 na pergunta com dois PLs, porque nela um único resultado não pode cobrir os dois.</p>

<h3>O que os resultados mostram</h3>
<p><b>A busca acha o documento certo, mas nem sempre o trecho certo.</b> O MRR por documento é {n(g['doc_mrr'])}, e o por trecho cai para {n(g['trecho_mrr'])}. Em todas as 15 perguntas o PL esperado veio em 1º ou 2º lugar. Ainda assim, em 5 delas o trecho com a evidência literal ficou fora dos 3 enviados ao LLM. Três dessas erraram (ORIG-03, AMB-03, EDU-02). As outras duas acertaram porque a mesma informação veio de outro trecho: a justificação no EDU-01 e a sobreposição entre chunks no SEG-03. O LLM só responde com o que recebe.</p>
<p><b>O chunking corta artigos e listas.</b> No AMB-03 (quebra de página) e no EDU-03 (limite de 1.000 caracteres), os incisos de um mesmo artigo ficaram em chunks diferentes, e o LLM recebeu só o começo da lista. No EDU-03 o primeiro inciso estava no contexto, mas os outros cinco não.</p>
<p><b>Os PDFs não trazem o número do PL no cabeçalho.</b> Eles dizem "Projeto de Lei nº , de 2021" e o número só aparece no rodapé da assinatura eletrônica. Por isso o ORIG-01 e o ORIG-03 não identificam o PL, mesmo com o conteúdo certo. O payload tem o campo <code>proposicao</code>, mas o chat não o envia ao LLM.</p>
<p><b>Com dois documentos, o modelo misturou as fontes.</b> No ORIG-03, uma regra do PL 3589/2021 foi atribuída ao PL 6566/2025.</p>

<h3>Melhorias sugeridas</h3>
<ul>
<li>Enviar ao LLM a proposição e a página de cada trecho (campos que já estão no payload).</li>
<li>Enviar também os chunks vizinhos (anterior e seguinte) dos trechos recuperados. Em {neighbor} dos {missing} casos em que a evidência ficou fora do contexto, ela estava no chunk ao lado de um dos 3 enviados. Só aumentar de 3 para 5 trechos não resolveria estas perguntas, porque o Recall@5 por trecho ({n(g['trecho_recall@5'])}) é igual ao Recall@3 ({n(g['trecho_recall@3'])}).</li>
<li>Dividir os chunks por artigo, em vez de por página, para não separar incisos.</li>
<li>Usar no chat a busca híbrida, que o backend já oferece. No golden set ampliado (seção 4), ela subiu o MRR por trecho de {n(ag['densa']['trecho_mrr'])} (densa) para {n(ag['hibrida']['trecho_mrr'])} e o Recall@3 por trecho de {n(ag['densa']['trecho_recall@3'])} para {n(ag['hibrida']['trecho_recall@3'])}.</li>
</ul>

<h2 class="page-break">4. Golden set ampliado: busca densa, léxica e híbrida</h2>
<p>Para ter uma amostra maior, como a seção 29.30 da aula recomenda, o golden set foi ampliado para <b>{amp['meta']['perguntas']} perguntas, 9 por collection</b>: as 15 oficiais e 30 novas.</p>
<ul>
<li><b>Categorias:</b> as perguntas novas cobrem, em cada collection, as categorias da seção 29.29: semântica (paráfrase), lexical, número de lei ou artigo, sigla, linguagem natural e difícil/ambígua.</li>
<li><b>Relevância:</b> cada pergunta tem o PL esperado e uma evidência literal. O script confere no texto indexado quais chunks contêm essa evidência; esses são os trechos relevantes.</li>
<li><b>Escopo:</b> esta parte avalia só a recuperação, sem gerar respostas.</li>
</ul>
<p>Cada pergunta passou pelos três modos de busca do backend (<code>search_by_mode</code>), com top 10:</p>
<ul>
<li><b>Densa:</b> cosseno sobre o vetor <code>dense</code>.</li>
<li><b>Léxica:</b> vetor <code>sparse</code>, com IDF calculado pelo Qdrant.</li>
<li><b>Híbrida:</b> fusão das duas por RRF.</li>
</ul>
<p>Para conferir a avaliação, a busca densa deste script foi comparada com a rodada oficial do chat. Ela reproduziu exatamente o ranking em {same_rank} das 15 perguntas oficiais.</p>
<table><tr><th rowspan="2">Modo</th><th colspan="4">Documento</th><th colspan="4">Trecho</th></tr>
<tr><th>R@1</th><th>R@3</th><th>R@10</th><th>MRR</th><th>R@1</th><th>R@3</th><th>R@10</th><th>MRR</th></tr>{amp_overall}</table>
<table><tr><th rowspan="2">Categoria</th><th rowspan="2">Perguntas</th><th colspan="3">MRR por documento</th><th colspan="3">MRR por trecho</th></tr>
<tr><th>Densa</th><th>Léxica</th><th>Híbrida</th><th>Densa</th><th>Léxica</th><th>Híbrida</th></tr>{amp_cat}</table>
<table><tr><th rowspan="2">Collection</th><th colspan="3">MRR por documento</th><th colspan="3">MRR por trecho</th></tr>
<tr><th>Densa</th><th>Léxica</th><th>Híbrida</th><th>Densa</th><th>Léxica</th><th>Híbrida</th></tr>{amp_coll}</table>

<h3>O que a comparação mostra</h3>
<p><b>O documento quase sempre vem em primeiro; o trecho, não.</b> Nos três modos, o MRR por documento fica entre {n(min(ag[m]['doc_mrr'] for m in modes))} e {n(max(ag[m]['doc_mrr'] for m in modes))}, e o MRR por trecho fica entre {n(min(ag[m]['trecho_mrr'] for m in modes))} e {n(max(ag[m]['trecho_mrr'] for m in modes))}. O Recall@10 por trecho (até {n(max(ag[m]['trecho_recall@10'] for m in modes))}) é bem maior que o Recall@3. A evidência costuma estar entre os 10 primeiros trechos, mas não entre os 3 que o chat envia ao LLM.</p>
<p><b>Número de lei e de artigo favorece a busca léxica.</b> Nessas perguntas, o MRR por documento foi {n(pc['codigo']['densa']['doc_mrr'])} na densa e {n(pc['codigo']['lexica']['doc_mrr'])} na léxica. No ORIG-06 ("art. 2º-A à Lei nº 13.895"), a densa e a híbrida nem trazem o PL entre os 10 primeiros, e a léxica o põe em 1º. Números como "13.895" quase não pesam no embedding, mas são termos raros para o IDF.</p>
<p><b>Paráfrase favorece a busca densa.</b> Nas perguntas semânticas, a léxica caiu para MRR por documento de {n(pc['semantica']['lexica']['doc_mrr'])}, enquanto a densa e a híbrida ficaram em {n(pc['semantica']['densa']['doc_mrr'])}. No AMB-07 ("catástrofes causadas pelo clima" para "desastres climáticos"), a léxica não encontrou o PL entre os 10 primeiros.</p>
<p><b>A híbrida é a mais equilibrada, mas não vence sempre.</b> Ela teve o melhor resultado por documento (R@1 {n(ag['hibrida']['doc_recall@1'])}, MRR {n(ag['hibrida']['doc_mrr'])}) e o maior Recall@10 por trecho ({n(ag['hibrida']['trecho_recall@10'])}). Por trecho, porém, a léxica teve MRR maior ({n(ag['lexica']['trecho_mrr'])} contra {n(ag['hibrida']['trecho_mrr'])}). Nos números de lei, a fusão RRF diluiu o acerto da léxica com o erro da densa.</p>
<p><b>Ressalvas.</b></p>
<ul>
<li>São {amp['meta']['perguntas']} perguntas, de 6 a 12 por categoria. Uma pergunta muda a média de uma categoria em até 0,17, então as diferenças por categoria são indicativas.</li>
<li>As perguntas foram redigidas depois da leitura dos trechos, o que pode favorecer a busca léxica.</li>
<li>Aqui o MRR por trecho conta até a 10ª posição. Na seção 3, ele usa só os 5 trechos que o chat devolveu, por isso os valores das perguntas oficiais diferem um pouco.</li>
</ul>

<h3>Perguntas novas do golden set ampliado</h3>
<table class="fixed"><colgroup><col style="width:10%"><col style="width:18%"><col style="width:58%"><col style="width:14%"></colgroup>
<tr><th>ID</th><th>Categoria</th><th>Pergunta</th><th>PL esperado</th></tr>{amp_questions}</table>
<p>O golden set completo, com as evidências, está em <code>ampliado/golden_set_ampliado.json</code>. O resultado por pergunta e por modo está em <code>ampliado/resultados_busca.csv</code>.</p>

<h2 class="page-break">5. Prints — perguntas que deram certo</h2>
<p>Cada print mostra a pergunta, a resposta do chat, os 3 trechos enviados ao LLM e a comparação com a referência.</p>
{figures([r['id'] for r in ok], 'resposta')}

<h2 class="page-break">6. Prints — perguntas que deram errado</h2>
<p>Para cada erro, o primeiro print mostra a resposta e o motivo. O segundo é a tela de busca do RAG-Demo com a mesma pergunta e mostra quais trechos a busca trouxe.</p>
{''.join(figures([r['id']], 'resposta') + figures([r['id']], 'busca') for r in bad)}

<h2 class="page-break">7. Reprodução</h2>
<ol>
<li>Baixar os 120 PDFs do manifesto, conferindo o SHA-256: <code>python scripts/baixar_corpus_manifesto.py</code>.</li>
<li>Subir o Qdrant e indexar o corpus: <code>python scripts/ingerir_corpus.py --ingest --all</code>.</li>
<li>Criar as collections de cluster: <code>python scripts/materializar_clusters_qdrant.py --apply</code>.</li>
<li>Subir o app (<code>python app.py</code> ou <code>docker compose up -d rag-demo-app</code>).</li>
<li>Rodar o golden set: <code>python scripts/avaliar_golden_set_rag.py</code>. A saída vai para <code>curadoria/golden_set_rag/resultados.json</code> e <code>resultados.csv</code>.</li>
<li>Calcular Recall@K e MRR a partir da rodada gravada, com o Qdrant no ar: <code>python scripts/metricas_golden_set_rag.py</code>.</li>
<li>Rodar o golden set ampliado nos três modos de busca: <code>python scripts/avaliar_busca_golden_set_ampliado.py</code>.</li>
<li>Gerar o relatório: <code>python scripts/gerar_relatorio_golden_set.py</code> e <code>node scripts/prints_golden_set.js</code>.</li>
</ol>
<p>O LLM usa temperatura 0,7, então as respostas mudam um pouco a cada rodada. Este relatório usa a rodada oficial gravada em <code>resultados.json</code>; uma rodada anterior, feita só para testar o script, teve os mesmos vereditos. As collections de cluster não têm o ponto de metadados ID 0. Para a busca densa funcionar nelas, o backend agora deduz o modelo pela dimensão do vetor (1.536 corresponde ao modelo da OpenAI), com teste em <code>tests/test_infer_embedding_model.py</code>.</p>
"""
    return page("Golden set e avaliação de perguntas do RAG legislativo", body)


def main() -> int:
    golden, results, notes, props = load()
    cards = "".join(card(r, notes.get(r["id"]), props) for r in results["resultados"])
    (DIR / "painel_respostas.html").write_text(page("Painel de respostas do golden set", cards, width=1000), encoding="utf-8")
    (DIR / "relatorio_golden_set.html").write_text(report(golden, results, notes, props), encoding="utf-8")
    print("Gerados: painel_respostas.html e relatorio_golden_set.html em", DIR.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
