#!/usr/bin/env node
/*
 * Tira os prints do golden set e gera o PDF do relatório.
 *
 * Pré-requisitos: app rodando em http://127.0.0.1:5000 (para os prints da
 * tela de busca), Playwright com Chromium e os HTML gerados por
 * scripts/gerar_relatorio_golden_set.py.
 *
 * Uso: node scripts/prints_golden_set.js
 *   APP_URL=...        muda o endereço do app
 *   PRINTS_ROUTES=...  módulo opcional que serve localmente os CDNs da UI
 *                      (para máquinas sem acesso a esses CDNs)
 *   SO_PDF=1           só gera o PDF, reaproveitando os prints já salvos
 */
const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright');

const ROOT = path.resolve(__dirname, '..');
const DIR = path.join(ROOT, 'curadoria/golden_set_rag');
const OUT = path.join(DIR, 'prints');
const APP = process.env.APP_URL || 'http://127.0.0.1:5000';
const golden = JSON.parse(fs.readFileSync(path.join(DIR, 'golden_set_perguntas.json'), 'utf8'));

async function newPage(browser, width = 1440) {
  const page = await browser.newPage({ viewport: { width, height: 900 }, deviceScaleFactor: 2 });
  if (process.env.PRINTS_ROUTES) await require(path.resolve(process.env.PRINTS_ROUTES))(page);
  return page;
}

// Print da tela "Busca Semântica" do RAG-Demo: collection, pergunta e trechos.
async function printBusca(browser, q) {
  const page = await newPage(browser);
  await page.setViewportSize({ width: 1440, height: 3000 }); // resultados inteiros, sem corte
  await page.goto(APP, { waitUntil: 'networkidle' });
  await page.click('#chat-nav');
  await page.selectOption('#chat-collection-select', q.collection);
  await page.fill('#chat-input', q.pergunta);
  // Recortes: bloco da collection e linha da pergunta (antes de enviar, pois o
  // app limpa o campo) e, depois do envio, a lista de resultados.
  const parts = [];
  const select = await (await page.$('#chat-collection-select')).evaluateHandle(e => e.parentElement);
  const input = await (await page.$('#chat-input')).evaluateHandle(e => e.closest('.mt-4'));
  parts.push((await select.asElement().screenshot()).toString('base64'));
  parts.push((await input.asElement().screenshot()).toString('base64'));
  await page.click('#send-message-btn');
  await page.waitForSelector('#chat-messages >> text=Resultados da Busca', { timeout: 60000 });
  await page.waitForTimeout(500);
  parts.push((await (await page.$('#chat-messages')).screenshot()).toString('base64'));
  await page.close();
  // Junta os três recortes da mesma tela, em ordem, numa só imagem.
  const sheet = await browser.newPage({ viewport: { width: 1200, height: 600 }, deviceScaleFactor: 1 });
  await sheet.setContent(`<body style="margin:0;padding:12px;background:#f3f4f6;font-family:system-ui">
    <div style="font-size:13px;color:#4b5563;margin:0 0 8px">RAG-Demo · Busca Semântica (densa) · ${q.id}</div>
    ${parts.map(p => `<img src="data:image/png;base64,${p}" style="display:block;width:100%;margin:0 0 8px;border:1px solid #d1d5db;border-radius:6px;background:#fff">`).join('')}
  </body>`);
  await sheet.screenshot({ path: path.join(OUT, `busca_${q.id}.png`), fullPage: true });
  await sheet.close();
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch();

  if (!process.env.SO_PDF) {
    // Prints das respostas (cartões do painel gerado a partir de resultados.json).
    const painel = await newPage(browser, 1040);
    await painel.goto('file://' + path.join(DIR, 'painel_respostas.html'));
    for (const q of golden.perguntas) {
      await (await painel.$(`#card-${q.id}`)).screenshot({ path: path.join(OUT, `resposta_${q.id}.png`) });
    }
    await painel.close();

    // Prints da tela de busca do app, com a mesma pergunta.
    for (const q of golden.perguntas) {
      await printBusca(browser, q);
      console.log('print', q.id);
    }
  }

  // PDF do relatório.
  const rel = await browser.newPage();
  await rel.goto('file://' + path.join(DIR, 'relatorio_golden_set.html'), { waitUntil: 'load' });
  await rel.pdf({
    path: path.join(DIR, 'relatorio_golden_set.pdf'),
    format: 'A4',
    printBackground: true,
    margin: { top: '16mm', bottom: '16mm', left: '14mm', right: '14mm' },
    displayHeaderFooter: true,
    headerTemplate: '<span></span>',
    footerTemplate: '<div style="font-size:8px;width:100%;text-align:center;color:#6b7280">Golden set · RAG legislativo · página <span class="pageNumber"></span> de <span class="totalPages"></span></div>',
  });
  await browser.close();
  console.log('PDF gerado em', path.relative(ROOT, path.join(DIR, 'relatorio_golden_set.pdf')));
})();
