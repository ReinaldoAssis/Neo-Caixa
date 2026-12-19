# Guia completo — Relatório de resultados (Neo Caixa)

Última revisão: 2026-12-19, sobre o commit `2db85c9`.
Este guia descreve o comportamento real do código em `app/modules/conciliador/relatorio/`
e da tela `app/frontend/src/modules/conciliador/Relatorio.svelte`.
Não confundir com "compras sem nota" do caixa restaurante nem com "conferência de notas"
do Gerenciador de Descontos — são funcionalidades diferentes.

---

## 1. Visão geral

A ferramenta fica em **Ferramentas → Relatório de resultados**.
Ela baixa dados do Cloudfy para um período (mês ou intervalo personalizado), persiste
um documento por período, calcula indicadores e gera um relatório A4 (HTML e PDF) de
duas páginas (resultado + vendas). A tela permite revisar ajustes e tomar decisões
sobre "compras sem nota".

Mapa de arquivos:

| Arquivo | Responsabilidade |
|---|---|
| `relatorio/api.py` | Rotas FastAPI do relatório (`/api/conciliador/relatorio/...`) |
| `relatorio/cloudfy.py` | Download do Cloudfy (API JSON + modais `com-report`) |
| `relatorio/parsers.py` | Leitura/normalização das planilhas e extração dos rótulos |
| `relatorio/metrics.py` | Cálculos puros: consumo, DRE×financeiro, vendas, compras, alertas |
| `relatorio/service.py` | Montagem do documento, análise, persistência, ações manuais |
| `relatorio/report_html.py` | HTML A4 (2 páginas) com CSS e assets embutidos |
| `relatorio/pdf.py` | HTML → PDF via Playwright/Chromium |
| `relatorio/formatting.py` | Formatação pt-BR (R$, números, %) |
| `frontend/.../Relatorio.svelte` | Tela, ajustes, sócios, revisão de compras, preview/PDF |
| `frontend/.../Ferramentas.svelte` | Entrada da ferramenta no menu |
| `config_posto.py` | Configuração global `relatorio_socios` (sócios) |
| `tests/test_relatorio.py` + `tests/fixtures/relatorio/` | Testes e planilhas de referência |
| `plans/relatorio-resultados.md`, `plans/spec-relatorio-lagoa-cafe.md` | Decisões e spec do protótipo (histórico) |

---

## 2. Fluxo de dados

1. Usuário escolhe período (mês `AAAA-MM` ou datas ISO `data_ini`/`data_fim`) e clica
   em **Puxar do Cloudfy**.
2. `POST /api/conciliador/relatorio/importar` resolve o período, pega credenciais
   Cloudfy de `load_settings` (`cloudfy_login`, `cloudfy_senha`, `cloudfy_debug`,
   `otimizar_automacao`) e chama `SESSAO.relatorios(...)` (sessão Playwright
   compartilhada do conciliador).
3. `cloudfy.baixar_relatorios` baixa as fontes e devolve objetos `TabularReport`.
4. `service.montar_documento` transforma as fontes em documento leve:
   financeiro/DRE extraídos, vendas calculadas, notas normalizadas, compras cruzadas,
   clientes guardados. Cria `ajustes` com defaults.
5. `service.salvar` grava na tabela TinyDB `relatorios`, com `key` do período.
   Se já existe documento da mesma `key`, ele é **substituído** (update com o documento
   novo) — inclusive `ajustes` e decisões de compras voltam ao estado inicial.
6. A resposta é a análise (`service.analisar(doc, socios)`), montada na hora.
7. Ajustes, ações de compra e sócios são gravados depois via endpoints próprios.

Período:
- Mesmo mês: `key = "YYYY-MM"`; rótulo vem do cabeçalho da planilha (ex.: `Novembro/2026`).
- Intervalo maior: `key = "YYYY-MM-DD_YYYY-MM-DD"`; rótulo `dd/mm/aaaa a dd/mm/aaaa`.
- A DRE e o demonstrativo somam as colunas mensais `fi030_vl_m01..mNN` em sequência
  (`_meses_no_periodo`); o rótulo do período é gerado por `cloudfy.rotulo_periodo`.

Se a importação de `financial` ou `dre` falhar, a API responde 502 e não salva.
As demais fontes obrigatórias na prática (`extrato`, `notas`) são baixadas em sequência
sem tratamento individual: uma exceção nelas aborta a importação inteira (500).
`sales` e `clients` são opcionais e toleradas individualmente; falham → `erros[kind]`
e a fonte fica ausente. `fontes` guarda `fileName` e número de linhas.

---

## 3. Fontes e queries do Cloudfy

Via API JSON `POST https://api.cloudfy.net.br/QueryApi` com `AutToken` retirado de
`localStorage["Token"]`. O corpo é `{"Parameters":{"Query":..., "QueryParameter":{...}}, "AutToken":...}`.

| Fonte | Query | Parâmetros principais |
|---|---|---|
| DRE | `site/H02SF0201O/PFI0201035_EXEC` | `ENT_IT_REGIME=30`, `ENT_IT_PERIOD=30`, `ENT_IT_CMV=1`, `ENT_IT_CUSTO=1`, `ENT_IT_TPREL=1` (DRE **Previsto**), `ENT_IT_SITUAC=10`, datas `AAAAMMDD` |
| Demonstrativo | `site/H02SF0201M/PFI0201029_EXEC` | `ENT_IT_REGIME=30`, `ENT_IT_PERIOD=30`, `ENT_IT_SITUAC=10`, datas |
| Extrato | `site/H02SF0201E/PFI0201004_EXEC` | `ENT_IT_TPDATA=10`, `ENT_IT_TPMOVTO=10`, `ENT_VC_GUID=<uuid>`, datas |
| Notas de entrada | `site/H02SF0130A/QueryGetCompras` | `DtIni`, `DtFim` (inteiro `AAAAMMDD`), `ENT_IT_TPCP="3"` |
| Vendas por produto | modal `com-report` `H02SF0104A` | datas em `scope.RS.ENT_DT_INI/FIM` como inteiro `AAAAMMDD`; clica no Excel(XLS) |
| Vendas por cliente | modal `com-report` `H02SF0104Y` | idem; Excel(XLS) |

Observações:
- Vendas e clientes usam menu "Relatório de vendas" e "Vendas por cliente" e clicam no
  primeiro botão Excel visível.
- DRE e demonstrativo vêm com 2 colunas efetivas (categoria + soma do período).
- O `ENT_IT_TPREL=1` da DRE fixa "Previsto" por instrução.

---

## 4. Parsers e extração

`parsers.py`:
- Lê a primeira aba do XLSX com openpyxl (`read_only`, `data_only`).
- `normalize`: remove prefixo de fórmula (`="`), aspas finais, acentos, espaços
  repetidos e coloca em maiúsculas.
- `numeric`: aceita número ou texto (R$, espaço, NBSP, parênteses negativos, vírgula
  decimal e ponto de milhar). Retorna `None` se não achar número.
- `cents`: arredonda em centavos com `ROUND_HALF_UP`.
- Layout invertido é detectado (DRE × financeiro) e gera `LayoutError`.
- Rótulos obrigatórios ausentes quebram a importação com mensagem.

### 4.1 Demonstrativo financeiro (`extract_financial`)

Contas lidas (todas obrigatórias) pelo rótulo normalizado:

| Campo | Rótulo |
|---|---|
| `available` | `01.01 DISPONIVEIS` |
| `cards` | `01.02 CARTOES` |
| `otherIncome` | `01.98 OUTRAS ENTRADAS` |
| `nonoperationalIncome` | `01.99 ENOP - ENTRADAS NAO OPERACIONAIS` |
| `openingBalance` | `Saldo inicial` |
| `reportedNet` | `Lucro/prejuízo` |
| `reportedClosing` | `Saldo final` |
| `health` | `02.99.07 Plano de Saude` |
| `investments` | `02.99.03 Aplicacoes Financeiras` |
| `loans` | `02.99.05 Devolucao Emprestimos Mutuo / Socios` |
| `dividends` | `02.99.06 Dividendos de Socios` |
| `otherNonoperational` | `02.99.99 Outras Saidas Nao Operacionais` |
| `taxes` | `02.02 IMPOSTOS S/ VENDAS` |
| `suppliers` | `02.03 CUSTOS C/ MERCADORIAS` |
| `personnel` | `02.04 DESPESAS C/ PESSOAL` |
| `occupancy` | `02.05 DESPESAS C/ OCUPACAO` |
| `administrative` | `02.06 DESPESAS ADMINISTRATIVAS` |
| `financial` | `02.07 DESPESAS FINANCEIRAS` |
| `operational` | `02.08 DESPESAS OPERACIONAIS` |
| `maintenance` | `02.11 DESPESAS C/ MANUTENCOES` |
| `replacements` | `02.12 REPOSICOES` |

Valores viram absolutos, exceto `openingBalance`, `reportedNet`, `reportedClosing`
(sinal preservado). Derivados:
- `sales = available + cards`
- `operatingExpenses = taxes + suppliers + personnel + occupancy + administrative + financial + operational + maintenance + replacements`
- `operatingResult = sales - operatingExpenses`
- `adjustedOperatingResult = operatingResult + otherIncome`

### 4.2 DRE (`extract_dre`)

| Campo | Rótulo |
|---|---|
| `revenue` | `(+) RECEITA BRUTA` (absoluto) |
| `cv` | `(-) CV` (absoluto) |
| `fees` | `(-) DESPESAS OPERACIONAIS - VENDAS` (absoluto) |
| `operatingResult` | `(=) LUCRO OU PREJUIZO LIQUIDO` (sinal original) |
| `finalResult` | `(=) RESULTADO OPERACIONAL` (sinal original) |

Atenção: os nomes `operatingResult` e `finalResult` vêm do protótipo e são invertidos
em relação ao rótulo contábil. `finalResult` é o "RESULTADO OPERACIONAL" da DRE.

### 4.3 Extrato

Registros com `DATA` (dd/mm/aaaa), `DESCRICAO`, `NR. DOC.`, `CATEGORIA`,
`CONTA BANCARIA`, `VALOR`, `SALDO`, `SITUACAO`.

### 4.4 Notas de entrada

Registros com `DATA DA COMPRA`, `FORNECEDOR`, `CNPJ/CPF`, `VALOR TOTAL`,
`DOCUMENTO`, `SITUACAO`.

### 4.5 Clientes

Registros com `COD`, `NOME DO CLIENTE`, `TOTAL DE VENDAS` (e demais colunas da
planilha).

### 4.6 Vendas

Colunas usadas: `PRODUTO`, `TOTAL`, `QTDE. TOTAL`, `DATA`, `GRUPOS DE PRODUTO`, `COD.`.

---

## 5. Persistência

Tabela TinyDB `relatorios`. Documento (campos principais):

```
key, data_ini, data_fim, period,
financial, dre, sales, salesRecords,
purchases, invoices, clients,
hasConsumptionSources, hasPurchaseSources,
supplierExtractTotal,
ajustes: {consumption, consumptionOverride, uninvoiced, uninvoicedOverride, deductHealth},
criado_em, fontes, erros
```

- `purchases` já guarda status, `suggestion`, `candidates`, `docAmbiguous`,
  `invoiceIndex`, etc.; decisões manuais são gravadas nesses registros.
- `invoices` guarda as notas normalizadas (inclusive `used` do momento da importação).
- `clients` guarda os registros agregados de vendas por cliente.
- `salvar`: procura por `key` e atualiza; senão insere.
- `carregar(key)`: sem key pega o documento mais recente por `criado_em`.
- **Reimportar o mesmo período substitui o documento inteiro**: perde `ajustes` e
  decisões de compras. Sócios não são perdidos porque ficam nas configurações.

Configuração de sócios (global, não por período): tabela `config_posto`, documento
`key="modulo_settings"`, campo `relatorio_socios` = lista `{codigo, nome}`.
Normalização: deduplica por código, nome padrão `Cliente <codigo>`.
`POST /relatorio/socios` aceita `{socios, key}` e devolve a análise do `key` informado
(ou do mais recente se não houver key); `GET /relatorio/socios` só lista.

---

## 6. Cálculos (`metrics.calculations`)

Entradas: `financial`, `dre`, ajustes efetivos.

Valores efetivos:
```
consumption_manual   = max(0, ajustes.consumption)
consumption          = auto_consumption se has_consumption_sources e não override
                       senão consumption_manual
uninvoiced_manual    = max(0, ajustes.uninvoiced)
uninvoiced           = auto_uninvoiced se has_purchase_sources e não override
                       senão uninvoiced_manual
health_deduction     = financial.health se deductHealth senão 0
```

Resultado:
```
companyResult        = adjustedOperatingResult - health_deduction
nonoperationalNet    = nonoperationalIncome - loans - otherNonoperational
                       - (0 se deductHealth senão health)
netMovement          = companyResult + nonoperationalNet - investments - dividends
closingBalance       = openingBalance + netMovement
revenueBase          = financial.sales + financial.otherIncome
margin               = companyResult / revenueBase * 100 (0 se base zero)
```

Diferenças (DRE × demonstrativo):
```
revenueDifference  = dre.revenue - financial.sales - financial.otherIncome
supplierDifference = financial.suppliers - dre.cv
finalDifference    = dre.finalResult - financial.reportedNet
```

Resíduos (o que as explicações não cobrem):
```
revenueResidual  = revenueDifference - consumption - dre.fees
supplierResidual = supplierDifference - uninvoiced
globalResidual   = finalDifference - consumption - uninvoiced
```

Pontos importantes:
- `consumption` e `uninvoiced` **não alteram** o `companyResult`. Eles são explicações
  usadas nos resíduos e no texto do relatório. O consumo interno já está dentro dos
  custos (`financial.suppliers`) do demonstrativo; a tela/relatório apenas destacam.
- `fees` (taxas de vendas da DRE) entram no resíduo de receita; não há conta
  equivalente no demonstrativo.
- Plano de saúde: com `deductHealth=true` sai do `companyResult`; com `false` sai no
  `nonoperationalNet` (continua afetando `netMovement`).
- Status da conciliação (`reconciliation_status`) usa `abs(globalResidual)`:
  - `< 0.01` → "Conciliado" (`ok`)
  - `< 500` → "Quase conciliado" (`warning`)
  - caso contrário → "Em revisão" (`danger`)
- A UI mostra diferenças/resíduos em módulo (`Math.abs`), mas o motor mantém o sinal.

---

## 7. Consumo interno dos sócios

- Fonte: relatório **Vendas por cliente**. Soma `TOTAL DE VENDAS` dos registros cujo
  `COD` (string, trim) está em `relatorio_socios`. Nome é só display.
- `hasConsumptionSources` = a fonte de clientes foi baixada.
- Consumo automático só é usado quando há fonte de clientes **e** lista de sócios não
  vazia e `consumptionOverride` é falso. Sem sócios ou sem clientes, usa o valor manual.
- A tela mostra o valor **efetivo** no campo (automático ou manual). Editar o campo
  marca `consumptionOverride=true`; "usar automático" limpa o override.
- `partnerConsumption` (automático) também é exposto na análise.
- Nov/2026 com códigos 73/75/76/77/81: R$ 5.412,48.
- Config fica nas configurações do módulo, por isso sobrevive a reimportação.

---

## 8. Compras sem nota

Objetivo: cruzar os lançamentos de fornecedores do extrato com as notas de entrada e
classificar o que não tem nota. Depois, o usuário confirma manualmente ("sem nota"),
ignora ou vincula.

## 8.1 Filtro dos lançamentos
Do extrato, entram apenas linhas com:
- `CATEGORIA` exatamente `02.03.01 Fornecedores` (após trim);
- `VALOR` numérico, não nulo e **< 0** (saídas; positivos ficam fora).

Campos: `id = índice original em transactions.records` (não é índice sequencial das
compras), `date`, `description`, `document`/`doc` (normalizado), `amount=abs(valor)`,
`account`.

## 8.2 Normalização de documento
`_normalizar_documento`: remove espaços, coloca em maiúsculas e remove sufixo de
parcelas `-\d+$` no fim. Não remove barras nem zeros à esquerda. Ex.:
`001/6442778-1` → `001/6442778`.

## 8.3 Notas
Cada nota: índice, data, fornecedor, valor absoluto, documento, `doc` normalizado e
`used=False`.

## 8.4 Classificação híbrida (em ordem)

1. **Documento** — para cada compra, notas livres (não usadas) cujo `doc` normalizado é
   igual ao da compra:
   - exatamente 1 → `matched`, marca a nota como `used`, guarda `invoiceIndex`;
   - mais de 1 → `docAmbiguous = true` (segue para o passo 2);
   - 0 → segue.
2. **Valor + data** — para compras ainda `pending`: candidatas = notas não usadas com
   `abs(nota.amount - compra.amount) < 0.005` e distância em dias `<= 45`.
   Datas aceitas: `dd/mm/aaaa`, `dd/mm/aa`, `aaaa-mm-dd`; data inválida → 9999 dias
   (nunca casa).
   - exatamente 1 → `suggested`, `suggestion = índice`, e marca a nota como `used`
     (reserva 1:1);
   - 2 ou mais → `pending`, guarda `candidates`;
   - 0 e `docAmbiguous` → `pending`;
   - 0 e sem documento ambíguo → `suggested_without`.
3. **Decisões manuais (estados)** — por cima da classificação:
   - `without` → `without`, limpa `invoiceIndex`;
   - `ignored` → `ignored`, limpa `invoiceIndex`;
   - `link` (só se existe `suggestion`) → `matched`, `invoiceIndex = suggestion`;
   - `restore` → volta a `suggested` se tem sugestão; `pending` se tem candidatos ou
     `docAmbiguous`; senão `suggested_without`.

Status possíveis: `matched`, `suggested`, `pending`, `suggested_without`, `without`,
`ignored`.

## 8.5 Totais
- `autoUninvoiced` = soma dos `amount` com status `without` (só confirmados). É o valor
  que efetivamente entra no ajuste `uninvoiced` quando não há override.
- `suggestedWithoutTotal` = soma de `suggested_without` (informativo; **não** entra nos
  cálculos).
- `supplierExtractTotal` = soma de todas as compras (qualquer status), usado no alerta
  contra `financial.suppliers`.
- `purchaseSummary` = contagem por status.
- `hasPurchaseSources` só é verdadeiro se **extrato e notas** foram baixados. Sem um dos
  dois, o valor efetivo de compras fica manual; ainda assim a lista pode aparecer.
- `sourceText` (usado no rodapé do A4): "valor revisado no extrato" quando há fonte de
  compras e não há override; caso contrário, "valor manual".

## 8.6 Ações na tela
- Filtros: Pendentes (`pending`), Sugeridas (`suggested`), Sugeridas sem nota
  (`suggested_without`), Sem nota (`without`), Ignoradas (`ignored`), Vinculadas
  (`matched`), Todas.
- Linha sugerida mostra a nota candidata (data, fornecedor, valor).
- Ações: Vincular (apenas `suggested`), Sem nota, Ignorar, Restaurar. A tabela mostra
  no máximo 80 linhas.
- Ações são gravadas direto no documento persistido; status é mutado, sem reexecutar o
  matching.

## 8.7 Limitações do matching
- Não há seletor de nota entre várias candidatas (`pending` só permite sem nota/ignorar).
- A reserva 1:1 é gulosa e segue a ordem das transações; quem vem primeiro fica com a
  nota. Uma sugestão não é recalculada depois de outro item ser ignorado/sem nota.
- Casamento por documento não compara valor; só exige que a nota seja a única livre com
  aquele documento.
- Notas usadas só são consideradas no momento da importação; vínculos manuais não
  liberam/consomem notas para os demais itens.

## 8.8 Números de referência (fixtures nov/2026)
- 173 compras de fornecedores; 153 notas; soma do extrato R$ 170.718,86.
- 72 `matched`, 2 `suggested`, 0 `pending`, 99 `suggested_without`
  (R$ 101.813,12), 0 `without`.
- Antes da mudança do critério, os 99 sem-nota apareciam como `pending`.

---

## 9. Vendas (página 2)

`sales_metrics(records, dre_revenue)`:
- `total` = soma de `TOTAL`.
- `quantity` = soma de `QTDE. TOTAL`.
- `dayCount` = quantidade de valores distintos de `DATA` (mínimo 1).
- `dailyAverage` = total / dayCount; `itemsPerDay` = quantity / dayCount.
- `groups`: agrupado por `clean_group(GRUPOS DE PRODUTO)`; `clean_group` remove prefixos
  tipo `(1.1) MV | `; cada grupo tem total, quantidade, `share` (% do total) e
  `dailyAverage`; ordenado por total desc.
- `products`: agrupado por `COD.|PRODUTO`; ordenado por total desc.
- `dreDifference` = total de vendas − `dre.revenue`.
- `groupCount`, `productCount`.

O PDF mostra todos os grupos e os **10 principais produtos**.
Se `sales` não foi baixado, o relatório tem só 1 página.

---

## 10. Alertas de qualidade (`quality_alerts`)

Gerados na análise e exibidos na tela:
- Se há vendas e `abs(vendas.total - dre.revenue) >= 0.01` →
  "Vendas × receita bruta da DRE".
- Se `supplierExtractTotal` != `financial.suppliers` (diferença ≥ 0.01) →
  "Fornecedores no extrato × demonstrativo".
- Se há compras e (`pending + suggested > 0` ou `suggested_without > 0`) →
  "Revisão de compras sem nota" com contagens e valores.
- Se não há compras nem vendas → alerta informativo "Sem fontes complementares".

---

## 11. Relatório HTML/PDF

`report_html.documento(analise)`:
- Página 1 (resultado): cabeçalho "Lagoa Café", resumo (receita operacional,
  resultado operacional ajustado, margem), receitas, despesas operacionais, destaque de
  consumo interno, despesa dos sócios (plano de saúde), resultado ajustado, não
  operacionais, investimentos/dividendos, reconciliação (movimentação líquida) e
  balanço (saldo inicial/movimentação/saldo final), rodapé com nota de conciliação e
  origem.
- Página 2 (vendas, só se existir): KPIs, comparativo com DRE, tabela por grupo e
  top 10 produtos, metodologia.
- CSS: página `210mm × 294mm` (não 297mm, para evitar página fantasma no Chromium),
  fontes Carlito/Caladea e logo embutidos como data URI base64.
- `pdf.html_para_pdf`: Playwright síncrono; tenta `channel="chrome"`, depois Chromium
  do Playwright; `set_content`, wait 400 ms, `page.pdf(prefer_css_page_size=True,
  print_background=True, margens zero)`.
- O PDF baixa via `GET /relatorio/documento.pdf?periodo=<key>` com nome
  `relatorio-<key>.pdf`. A tela mostra o HTML em iframe `documento.html`.

---

## 12. API e tela

Prefixo: `/api/conciliador/relatorio`.

| Rota | Uso |
|---|---|
| `GET ""` (`?periodo=key`) | Análise do período (ou do mais recente); `{"vazio": true, ...}` se não houver |
| `GET /periodos` | Lista de períodos importados |
| `POST /importar` | `{periodo:"AAAA-MM"}` ou `{data_ini, data_fim}` ISO; baixa e salva |
| `PATCH /ajustes` | `{key, consumption?, consumptionOverride?, uninvoiced?, uninvoicedOverride?, deductHealth?}` |
| `POST /compras/{purchase_id}` | `{key, action}`; ações `without`, `ignored`, `link`, `restore` |
| `GET /documento.html?periodo=key` | HTML A4 |
| `GET /documento.pdf?periodo=key` | PDF |
| `GET /socios` / `POST /socios` | Lê/salva lista; POST aceita `key` |

Semântica de `PATCH /ajustes` (`service.atualizar_ajustes`):
- Enviar `consumption` grava o valor (>=0) e liga `consumptionOverride`.
- Enviar `consumptionOverride: false` desliga o override (volta ao automático).
- O mesmo para `uninvoiced`/`uninvoicedOverride`.
- `deductHealth` booleano.
- Não enviar um campo não o altera.

Tela (`Relatorio.svelte`):
- Ao montar, pega o relatório atual (mais recente). Período padrão = mês anterior.
- "Puxar do Cloudfy" reimporta; cards de fontes mostram linhas ou falha.
- Painel de resíduo (`abs(globalResidual)`) e pill de status.
- Campos de ajuste exibem o valor efetivo com rótulo explicativo; editar gera override;
  link "usar automático".
- Tabela de pontos de conferência (Receita, Fornecedores/CV, Taxas de vendas,
  Resultado final) e alertas.
- Seção de sócios (código + nome; adicionar/remover posta a lista inteira).
- Lista de compras com filtros e ações; tabela de no máximo 80 linhas.
- Preview do A4 em iframe e botão Exportar PDF.
- **Não há seletor de períodos na tela**: após recarregar, ela mostra o último
  importado; para ver outro é preciso importar de novo ou usar a API com `?periodo=`.

---

## 13. Testes

`tests/test_relatorio.py` (fixtures em `tests/fixtures/relatorio/*.xlsx`):
- golden numbers do financeiro, DRE, vendas, compras e cálculos;
- consumo dos sócios e uso do automático;
- matching: reserva 1:1, exclusão de nota já vinculada, sugestão sem nota, janela de
  45 dias, ação manual;
- persistência de sócios;
- documento com 2 páginas (com vendas) e 1 página (sem vendas);
- helpers do Cloudfy (período, rótulos, colunas mensais).

Rodar: `.\.venv\Scripts\python.exe -m pytest tests/test_relatorio.py -q`
Suíte completa na última verificação: **158 passed**.

Golden numbers nov/2026:
- financeiro: sales 298.104,17; operatingExpenses 245.462,18; operatingResult
  52.641,99; adjustedOperatingResult 52.728,29; health 10.059,79; reportedNet
  95.062,29; closing 152.079,91.
- DRE: revenue 305.924,77; cv 148.088,79; fees 2.635,27; operatingResult 61.649,48;
  finalResult 103.983,48.
- vendas: total 305.950,75; quantidade 28.577; 30 dias; 20 grupos; 729 produtos;
  diferença vs DRE 25,98.
- compras: ver 8.8.
- cálculo do protótipo (consumption 5.412,00; uninvoiced 3.772,89): companyResult
  42.668,50; netMovement 95.062,29; closing 152.079,91; revenueDifference 7.734,30;
  supplierDifference 3.822,16; finalDifference 8.921,19; revenueResidual −312,97;
  supplierResidual 49,27; globalResidual −263,70; margem 14,3%.
- consumo automático 5.412,48 → revenueResidual −313,45.

---

## 14. Limitações e pontos de atenção

1. Reimportar período zera ajustes e decisões de compras (substituição do documento).
2. Sem seletor de período na UI; `/periodos` e `?periodo=` existem na API.
3. Compras: sem escolha entre múltiplas notas candidatas; reserva gulosa na ordem do
   extrato; ações manuais não recalculam os demais.
4. Casamento por documento não valida valor.
5. `consumption` e `uninvoiced` são explicativos (não mudam o resultado operacional).
6. `fees` só existe na DRE e entra no resíduo de receita.
7. `sales` opcional; sem vendas, relatório de 1 página.
8. PDF depende de Chrome instalado ou do Chromium do Playwright.
9. Extrato/notas não têm tratamento individual de falha: erro nelas aborta a importação.
10. Divergência conhecida de "Outras entradas": API 25,96 vs XLSX antigo 86,30; a
    ferramenta usa a fonte viva do Cloudfy (resultado 42.608,16 vs 42.668,50).
11. A DRE está fixada em Previsto (`ENT_IT_TPREL=1`) e demonstrativo em competência
    (`ENT_IT_REGIME=30`).
12. O legado de `lancamentos_avulsos` do caixa não tem relação com este relatório.
