# Relações semânticas entre os 120 Projetos de Lei — checkpoint qualitativo

## Escopo e rastreabilidade

Esta etapa usou os vetores documentais originais de **1536 dimensões** em `../vetores_documentos_l2.npy`, na ordem de `../ordem_documentos.csv`. A similaridade é o produto escalar entre vetores de norma L2 igual a 1, equivalente ao cosseno. As coordenadas PCA e UMAP **não** foram usadas para calcular vizinhos ou similaridades. O UMAP foi usado somente para selecionar dois casos visualmente afastados para leitura.

Foram conferidos: 120 linhas e 120 IDs únicos nos vetores, ordem, coordenadas, metadados e manifesto; índices de linha sequenciais; normas L2 e valores finitos; SHA-256 dos arquivos de vetores e manifesto contra os parâmetros da projeção; alinhamento de proposição, caminho, SHA-256 e temas entre metadados e manifesto. Os PDFs dos pares escolhidos foram lidos após comparação do SHA-256 com o manifesto. Nenhuma divergência foi encontrada. O Qdrant não foi consultado nem alterado nesta etapa.

O script reproduzível é `../../../scripts/analisar_relacoes_semanticas.py`. Os arquivos `cinco_vizinhos_por_documento.csv`, `pares_para_revisao.csv` e `resumo_quantitativo.json` contêm, respectivamente, os 600 vínculos, os 12 pares e as contagens. [Evidências textuais dos pares](evidencias_pares.md) contém as ementas **tal como registradas no manifesto** e trechos extraídos dos PDFs com página, caminho e URL de origem. Os trechos tiveram apenas espaços consolidados e corte com `[…]`; não foram reescritos por modelo.

## Observações numéricas

Há **120 documentos** e **7.140 pares não dirigidos possíveis**. Para cada documento, foram selecionados seus cinco vizinhos mais próximos, sem incluir o próprio documento: **600 vínculos dirigidos**. Pares recíprocos podem aparecer duas vezes nessa contagem; ela não representa 600 pares independentes. O cosseno entre todos os pares distintos variou de **0,4081** a **0,9188**, com mediana **0,6388**.

| Tema de coleta do documento de origem | PDFs | Vínculos do mesmo tema | Vínculos de outro tema | Proporção do mesmo tema |
|---|---:|---:|---:|---:|
| Educação | 30 | 122 | 28 | 81,3% |
| Meio Ambiente | 30 | 140 | 10 | 93,3% |
| Saúde | 30 | 126 | 24 | 84,0% |
| Segurança Pública | 30 | 133 | 17 | 88,7% |
| **Total** | **120** | **521** | **79** | **86,8%** |

Dos **79** vínculos entre temas de coleta diferentes, **56 (70,9%)** compartilham ao menos uma classificação temática oficial e **23 (29,1%)** não compartilham. No conjunto dos 600 vínculos, **577 (96,2%)** compartilham tema oficial. Como cada PDF foi escolhido inicialmente por uma classificação oficial, a interseção de temas e o tema de coleta não são avaliações semânticas independentes. Em **78** documentos, os cinco vizinhos são do mesmo tema de coleta; em **1**, nenhum é. A distribuição completa dos números de vizinhos do mesmo tema por documento é 0: 1, 1: 3, 2: 7, 3: 10, 4: 21 e 5: 78.

Como referência combinatória descritiva, numa escolha uniforme de cinco outros PDFs entre 119, um documento teria 29 candidatos do mesmo tema (24,4%). A diferença para os vizinhos observados sugere associação com a curadoria temática, mas não mede qualidade semântica por si só. A seleção do corpus, textos legislativos repetitivos e eventual sobreposição de temas podem contribuir para esse resultado.

## Seleção reproduzível para revisão

Os três pares indicados pelo projeto foram incluídos primeiro. Depois, foi escolhido o par de maior cosseno dentro de cada um dos quatro temas de coleta e o par de maior cosseno nas três combinações de temas ainda não cobertas. Para obter dois casos visualmente atípicos, mediu-se, nas coordenadas UMAP existentes (seed **20261018**), a distância de cada ponto ao seu quinto vizinho visual; foram escolhidos os dois documentos de maior distância que ainda não estavam nos dez pares e pertenciam a temas de coleta distintos. Seus parceiros são os vizinhos de maior **cosseno em 1536D**. Empates são resolvidos por ID crescente. Assim, há **12 pares distintos**; os temas só entram na **seleção para inspeção**, depois do cálculo dos vetores, PCA, UMAP e cossenos.

| Nº | Critério | Par | Cosseno 1536D | Rank recíproco¹ | Tema oficial comum |
|---:|---|---|---:|---:|---|
| 1 | Indicado | PL 2949/2021 × PL 64/2023 | 0,8012 | 1 / 5 | Educação; Meio Ambiente |
| 2 | Indicado | PL 4514/2024 × PL 867/2022 | 0,7277 | 19 / 2 | Defesa e Segurança |
| 3 | Indicado | PL 3998/2025 × PL 2385/2024 | 0,8283 | 1 / 4 | Direitos Humanos; Educação |
| 4 | Maior dentro de Educação | PL 4780/2024 × PL 142/2025 | 0,9188 | 1 / 1 | Direitos Humanos; Educação |
| 5 | Maior dentro de Meio Ambiente | PL 5239/2023 × PL 3313/2025 | 0,8899 | 1 / 1 | Estrutura Fundiária; Meio Ambiente |
| 6 | Maior dentro de Saúde | PL 1574/2022 × PL 2826/2022 | 0,8928 | 1 / 1 | Saúde |
| 7 | Maior dentro de Segurança | PL 2792/2023 × PL 3863/2025 | 0,8942 | 1 / 1 | Defesa e Segurança; Educação |
| 8 | Meio Ambiente × Saúde | PL 4453/2021 × PL 4353/2025 | 0,7865 | 5 / 4 | Finanças Públicas e Orçamento |
| 9 | Meio Ambiente × Segurança | PL 3313/2025 × PL 6566/2025 | 0,8052 | 8 / 2 | Estrutura Fundiária |
| 10 | Saúde × Segurança | PL 476/2021 × PL 4454/2021 | 0,7913 | 1 / 2 | Nenhum |
| 11 | Afastado no UMAP | PL 180/2025 × PL 256/2023 | 0,7767 | 1 / 19 | Direitos Humanos e Minorias |
| 12 | Afastado no UMAP | PL 764/2022 × PL 163/2025 | 0,7742 | 1 / 18 | Educação |

¹ A posição do segundo documento entre os vizinhos do primeiro, seguida da posição do primeiro entre os vizinhos do segundo. O rank é assimétrico mesmo com cosseno simétrico. Nomes dos temas oficiais estão abreviados nesta tabela; a lista integral de cada proposição está em `pares_para_revisao.csv` e em [evidencias_pares.md](evidencias_pares.md).

As distâncias ao quinto vizinho no UMAP dos documentos que motivaram os pares **11** e **12** foram, respectivamente, **0,8326** e **0,7594**; a mediana dos 120 documentos foi **0,4419**. Essas distâncias são somente uma regra de amostragem visual, não um grau de isolamento no espaço original.

## Evidências textuais e hipóteses para conferir

As evidências verificáveis, incluindo ementa completa e artigo extraído do PDF de cada lado, estão organizadas por número em [evidencias_pares.md](evidencias_pares.md). As frases a seguir são **hipóteses de interpretação**, não conclusões confirmadas:

- **Pares 1 e 3:** os PDFs do par 1 tratam de educação para descarte de lixo eletrônico e de campanha de preservação ambiental; os do par 3 tratam de atendimento a alunos neurodivergentes e de adaptação de exames a estudantes com TEA. As classificações oficiais cruzadas correspondem a elementos legíveis nos textos, mas a ação legislativa específica difere em cada par.
- **Par 2:** a ronda escolar para pessoas com deficiência e a prevenção do suicídio policial envolvem segurança pública, porém têm público e intervenção diferentes. O rank **19 / 2** indica uma vizinhança assimétrica; este caso não deve ser apresentado como par mutuamente mais próximo.
- **Pares 4 a 7:** há semelhanças textuais concretas nas ementas e artigos: adaptação do Enem para TEA; embargo e sanções ambientais; cobertura de planos de saúde e Lei nº 9.656/1998; prevenção da violência escolar. Esses são bons candidatos a relação substantiva, mas requerem leitura das propostas integrais para distinguir mesmo objetivo, complementação e possível divergência de redação ou efeito.
- **Par 8:** conservação urbana com incentivo tributário e vinculação de imposto seletivo ao Fundo Nacional de Saúde podem estar próximos por linguagem de tributação e financiamento público, embora as políticas finais sejam diferentes. A ementa e o artigo extraído não sustentam chamá-los de equivalentes.
- **Par 9:** embargo ambiental/fundiário e esbulho possessório parecem compartilhar dimensão fundiária e de propriedade, mas um trata de limites administrativos e outro de tipo penal. A classificação oficial compartilhada é ampla.
- **Par 10:** porte de arma para veterinários em fiscalização e vigilância sanitária de fronteiras não têm tema oficial em comum; termos sobre atuação estatal, fiscalização ou fronteira podem contribuir para o cosseno. É um caso prioritário para verificar se o embedding aproxima textos com assuntos centrais distintos.
- **Pares 11 e 12:** no par 11, proteção de menores é um elo amplo entre textos sobre procedimentos de saúde e propaganda contra abuso; no par 12, ambos falam de estudantes, mas um trata do ensino da norma padrão e outro de incentivo financeiro. O afastamento no UMAP não determina o significado dessas relações e o cosseno é mais informativo que a distância da figura para esta comparação.

## Limites e próxima revisão humana

O cosseno dos vetores médios pode refletir cabeçalhos, fórmulas legislativas, leis citadas e trechos repetidos, além do assunto principal. A média dá peso igual a todos os chunks; um PDF já auditado possui dois chunks exatamente repetidos. Os trechos aqui exibidos são curtos e servem como orientação de leitura, não como substitutos do documento integral. As ementas são registros do manifesto, e a classificação oficial e o tema de coleta são descritores administrativos, não verdade semântica absoluta.

Na revisão manual, vale marcar para cada par: (a) assunto central comum; (b) mecanismo jurídico comum; (c) apenas vocabulário/estrutura comum; (d) relação incerta; e anotar o artigo ou passagem que justifica a decisão. Os pares **2, 8, 10, 11 e 12** são especialmente úteis para testar limites da similaridade. Não foi realizada clusterização, reindexação ou nova geração de embeddings.
