# SPEC — "Lagoa Café · Conciliação de resultados" portado para o Neo-Caixa

**Fonte analisada:** `C:\Users\ESCRITORIO\Downloads\app-relatorio`
(`index.html` 156 linhas, `app.js` 519 linhas, `styles.css` 32 linhas minificadas, `assets/` com fontes, logo e `vendor/xlsx.full.min.js`).

**Stack do protótipo:** HTML/CSS/JS puro (IIFE, sem framework), SheetJS vendorizado para ler XLSX/XLS no navegador, relatório A4 gerado como string HTML e impresso pelo navegador (`window.print()`).

**Stack alvo:** FastAPI (Python) + Svelte, com os 5 arquivos de entrada baixados automaticamente do Cloudfy (sem upload).

**Regra de leitura deste spec:** todo trecho marcado `app.js:Lx-Ly` / `index.html:Lx` / `styles.css:Lx` foi copiado do protótipo. Números em "golden" foram calculados com um port fiel da lógica sobre os arquivos reais de novembro/2026 encontrados em `Downloads` (`DEMONSTRATIVO-FINANCEIRO`, `DRE`, `relatorio-vendas`, `extrato`, `notas-entrada`).

---

## 0. TL;DR para o implementador

1. São **2 entradas obrigatórias** (`financial`, `dre`) e **3 opcionais** (`sales`, `transactions`, `invoices`).
2. Os dois obrigatórios são relatórios **de 2 colunas por linha** (rótulo em A, valor em B, `Percentual(%)` em C ignorado). A "leitura" é por **igualdade exata de rótulo normalizado** — não por posição. Rótulo ausente = **erro em tempo de importação**.
3. Toda a matemática vive em 3 funções: `extractFinancial`, `extractDre`, `calculations()` (app.js:L139-L233).
4. A conciliação não "fecha" sozinha: o protótipo explica a diferença com **2 ajustes humanos** (consumo interno dos sócios, compras sem nota) + **taxas de vendas** (que só existem na DRE).
5. O relatório final são **2 páginas A4 fixas de 210×297 mm**, geradas por template string (`resultReportHtml`, `salesReportHtml`) e impressas com `@page { size:A4; margin:0 }`.
6. No Neo-Caixa o upload vira `POST /api/relatorio/importar` que baixa cada relatório do Cloudfy e persiste um **bundle JSON** com o mesmo schema (`lagoa-cafe.relatorios/v1`).
7. Ponto mais delicado do port: o Cloudfy não entrega hoje, comprovadamente, todos os 5 layouts — `sales`/`transactions`/`invoices` têm layout confirmado nos arquivos reais; `financial`/`dre` precisam de confirmação da tela/origem (ver §9.3).

---

## 1. Visão de conjunto

- Marca: **Lagoa Café**, produto "Conciliação de resultados".
- Fluxo em 3 etapas no header (`index.html:L19-L23`) + side panel com o mesmo fluxo (`L29-L37`):

```html
<button class="nav-step active" type="button" data-go="import" aria-current="step"><span>1</span>Importar</button>
<button class="nav-step" type="button" data-go="analysis" disabled><span>2</span>Conciliar</button>
<button class="nav-step" type="button" data-go="report" disabled><span>3</span>Relatório</button>
```

- Badge fixo "Processamento local" (`index.html:L24`), nota de privacidade "Seus dados não saem do navegador." (`L42`).
- Toda a UI é **uma página só**; as "telas" são `section.view` alternadas por `hidden` + `.active` (app.js:L310-L319).
- Estado global único (`app.js:L4-L9`), sem persistência.

No port, o estado sai do navegador e passa a viver no backend (por período), mas o **shape** do estado pode ser mantido (é o contrato do bundle e das respostas da API — §4).

---

## 2. Fluxo de telas

### 2.1 Etapa 1 — Importar (`index.html:L46-L82`)

**Cabeçalho**
- eyebrow: `Nova conciliação`
- h1: `Dois relatórios.<br>Um resultado confiável.`
- parágrafo: "Importe a DRE e o demonstrativo financeiro no mesmo regime de competência. O app identifica os valores, cruza as contas e prepara o relatório final."

**Dois cards obrigatórios** (`.upload-grid` 2 colunas, `index.html:L52-L69`):

| # | id | data-kind | eyebrow | Título | Descrição | Status inicial |
|---|---|---|---|---|---|---|
| 01 | `zone-financial` | `financial` | `01 · BASE DO RELATÓRIO` | Demonstrativo financeiro | Receitas por forma de pagamento, despesas, saldos e movimentações não operacionais. | `ou arraste o arquivo para esta área` |
| 02 | `zone-dre` | `dre` | `02 · BASE DE COMPARAÇÃO` | DRE gerencial | Receita bruta, custo variável, taxas de vendas e resultado operacional do período. | idem |

- `label.upload-zone` envolve um `input[type=file][data-kind]` invisível (`L54`, `L62`) e aceita drag&drop (`app.js:L485-L490`).
- Após carregar: `.loaded` (borda verde) + status `"{fileName} · {rows.length} categorias lidas"` (app.js:L255-L263).

**Bloco complementar** (`index.html:L70-L75`), 3 cards compactos:

| data-kind | eyebrow | Título | Descrição |
|---|---|---|---|
| `sales` | `INDICADORES` | Relatório de vendas | Produtos, grupos, quantidades e faturamento diário. |
| `transactions` | `COMPRAS` | Extrato financeiro | Lançamentos detalhados da categoria Fornecedores. |
| `invoices` | `DOCUMENTOS` | Notas de entrada | Documentos, fornecedores, datas e valores das compras. |

Texto do cabeçalho complementar: "Opcionais individualmente; a conciliação de notas exige extrato e notas de entrada." (`L70`)

**Pacote JSON** (`index.html:L76`):
> "Importar todos os relatórios em JSON — Use o pacote produzido pelo seu outro app. O schema está disponível em Configurações."

No port isso vira ferramenta de diagnóstico/importação manual (ou desaparece); o schema continua valendo como DTO interno (§4.3).

**Rodapé** (`L78-L81`):
- "**Formatos aceitos:** .xlsx, .xls ou pacote .json · primeira planilha dos arquivos Excel."
- Botão primário `Conferir discrepâncias →` — `disabled` até `financial && dre` (`app.js:L265-L268`).

**Validações e mensagens** (`app.js:L235-L253`):
- Extensão: `/\.xlsx?$/i` → senão `Selecione um arquivo Excel com extensão .xlsx ou .xls.`
- Sem planilha → `O arquivo não possui planilhas.`
- Erro de layout/tipo → mensagem da `parseMatrix` (§3.2) exibida em `#import-message` (`role="alert"`), status do card vira `Falha na leitura. Selecione o arquivo novamente.`, `.loaded` é removido e `state[kind] = null`.
- Toast de sucesso: `{Financeiro|DRE|Vendas|Extrato|Notas de entrada} importado com sucesso.` (`app.js:L245`, mapa em `L20`).

### 2.2 Etapa 2 — Conciliar (`index.html:L84-L138`)

**Cabeçalho**: eyebrow dinâmico `#analysis-period` = período do financeiro (`app.js:L325`), h1 "Revisão das divergências", texto "Os valores abaixo vêm dos arquivos importados. Informe os ajustes conhecidos para atualizar a conciliação e o relatório final."

**Faixa de status** (`L90-L93`): `Resíduo após ajustes` + valor absoluto grande + legenda + pill.
- Valor: `money(absolute(globalResidual))` (`app.js:L331`).
- Legenda: `Os dois relatórios estão conciliados` ou `Diferença restante entre os relatórios` (`L332`).
- Pill (`L333`): `Conciliado` se `|res| < 0.01`; `Quase conciliado` se `< 500`; senão `Em revisão`.

**Painel de ajustes** (`L95-L112`) — **únicos campos editáveis**:

| Campo | id | tipo | default | Efeito |
|---|---|---|---|---|
| Consumo interno dos sócios | `internal-consumption` | number min 0 step 0.01 | **5412.00** | entra no resíduo de receita e no resíduo global; aparece no relatório como destaque de custo |
| Compras sem nota identificadas | `uninvoiced-purchases` | number min 0 step 0.01 | **3772.89** | entra no resíduo de fornecedores e no global |
| Deduzir plano de saúde dos sócios | `health-company-cost` | checkbox | **checked** | deduz `f.health` do resultado; se desmarcado, plano entra em "Não operacionais" |

- Textos auxiliares: "Destacado no custo e usado para explicar a receita da DRE."; "Valor manual. Importe extrato e notas para calcular com revisão." (`L100`, `L105`).
- Botões: `Zerar ajustes` (`#reset-adjustments`), `Revisar lançamentos` (`#review-purchases`, só habilitado com extrato+notas), `Usar valor automático` (`#restore-auto-uninvoiced`, só habilitado se houve override).
- Handlers: input em `#internal-consumption` (`app.js:L497`), input em `#uninvoiced-purchases` marca `uninvoicedOverridden = true` (`L498`), toggle (`L499`), reset (`L500-L505`), restaurar automático (`L506`).

**Painel de resultado** (`L113-L120`): 3 `result-line` + bloco `result-main`:
- `Receita operacional` → `f.sales`
- `Resultado operacional ajustado` → `f.adjustedOperatingResult`
- `Plano de saúde deduzido` → `− R$ …` ou `Não deduzido`
- `Resultado ajustado da empresa` → `companyResult` + legenda `"{margem}% de margem ajustada da empresa"`
- Botão `Visualizar relatório final →` (só navega; sem validação).

**Tabela de divergências** (`L122-L136`), 5 colunas:

| Ponto de conferência | DRE | Financeiro | Diferença | Após explicações |
|---|---|---|---|---|
| **Receita** — "Receita bruta × vendas e outras entradas" | `d.revenue` | `revenueBase = f.sales + f.otherIncome` | `abs(revenueDifference)` | `abs(revenueResidual)` colorido |
| **Fornecedores / CV** — "Custo variável da DRE × fornecedores" | `d.cv` | `f.suppliers` | `abs(supplierDifference)` | `abs(supplierResidual)` colorido |
| **Taxas de vendas** — "Taxas detalhadas apenas na DRE" | `d.fees` | texto fixo `Não identificadas` | `abs(d.fees)` | texto fixo `Consideradas na receita` |
| **Resultado final** — "Resultado final da DRE × movimentação financeira" | `d.finalResult` | `f.reportedNet` | `abs(finalDifference)` | `abs(globalResidual)` colorido |

- As duas células fixas são HTML estático e **não** são atualizadas por JS (`index.html:L130`) — replicar como texto.
- Nota de rodapé (`L135`): "O consumo interno e as compras sem nota são aplicados à diferença do resultado final. As taxas de vendas participam da explicação da receita, sem nova dedução no resultado financeiro."
- Cores: `.residual-ok` (verde) se `< 0.01`, senão `.residual-warning` (âmbar) — `app.js:L321`.

**Painel de qualidade** (`L137`, render `app.js:L354-L365`): lista de alertas com marcador (verde/âmbar), título, texto e valor. Ver §5.7.

### 2.3 Etapa 3 — Relatório (`index.html:L140-L147`)

- Toolbar: eyebrow `Etapa final`, h1 `Relatório pronto para exportar`, texto "Confira a prévia e use a impressão do navegador para salvar em PDF."; botões `Voltar à conciliação` e `Imprimir ou salvar PDF` (`window.print()`, `app.js:L496`).
- Seletor de páginas (`fieldset.page-selector`):
  - `Resultado e conciliação` (sempre disponível, default marcado) — "Página 1 · Demonstrativo financeiro"
  - `Indicadores de vendas` (disabled sem `sales`) — "Página 2 · Relatório de vendas importado" / "Página 2 · Importe o relatório de vendas"
  - Contador: `{n} página(s) selecionada(s)` (`app.js:L447-L457`)
- Prévia montada em `#report-mount`; `renderReport` adiciona `.print-page-break` a partir da 2ª página (`app.js:L459-L466`).
- Importar `sales` liga a página 2 automaticamente (`app.js:L260`).

### 2.4 Diálogos

**Configurações / Schema** (`index.html:L150`): mostra o JSON Schema (Draft 2020-12) em `<pre>` + botão `Copiar schema` (`app.js:L474-L482`, fallback `document.execCommand('copy')`).

**Revisão de compras** (`index.html:L151`, render `app.js:L372-L389`):
- Summary 4 colunas: Lançamentos de fornecedores / Pendentes de revisão / Sem nota confirmado / Total do campo usado.
- Toolbar: filtro (`pending` "Pendentes e sugeridos", `without`, `matched`, `ignored`, `all`) + busca textual (descrição + documento).
- Linha: descrição, `data · Doc. … · conta`, pill de status, sugestão de nota, valor e 3 botões (`Sem nota`, `Ignorar`, `Restaurar`) + `Vincular nota` quando `suggested`.
- Rodapé: "A soma só usa itens marcados como 'sem nota'." + `Concluir revisão`.

### 2.5 Navegação e bloqueios

`goTo(view)` (`app.js:L310-L319`) bloqueia `analysis`/`report` sem `financial && dre`; navega por `hidden`; re-renderiza `renderAnalysis()`/`renderReport()`; scroll para o topo.
Estados desabilitados (`app.js:L265-L277`): botão "Conferir discrepâncias", nav steps 2/3, `#review-purchases` e `#restore-auto-uninvoiced` (exigem extrato+notas).

---

## 3. Mapa de arquivos de entrada

### 3.1 Pipeline genérico

```js
// app.js:L240-L243
const workbook = XLSX.read(await file.arrayBuffer(), { type: 'array', cellDates: false });
const sheetName = workbook.SheetNames[0];
const matrix = XLSX.utils.sheet_to_json(workbook.Sheets[sheetName], { header: 1, raw: true, defval: null });
```

- **Sempre a primeira planilha**, sempre matriz crua (`raw: true`), sem datas convertidas.
- `parseMatrix(matrix, fileName, expectedKind)` (`app.js:L104-L131`) produz o objeto de relatório.

### 3.2 Detecção de tipo, cabeçalho e linhas ignoradas

**Linhas do "relatório de 2 colunas" (financial/dre)** — `app.js:L108-L111`:

```js
const rows = matrix.slice(1).map((row, index) => ({
  label: String(row[0] ?? '').replace(/^=+\s*"/, '').replace(/"$/, '').trim(),
  norm: normalize(row[0]), value: numeric(row[1]), row: index + 2
})).filter((row) => row.norm);
```

- Coluna **A** = rótulo; coluna **B** = valor; **C (`Percentual(%)`) é ignorada**.
- Linhas com coluna A vazia são descartadas (`.filter(row => row.norm)`).
- O rótulo é limpo de artefato de fórmula do Excel: `=+"01 RECEITAS"` → `01 RECEITAS` (também em `normalize`, `app.js:L57-L60`).
- `get(label, occurrence=0)` busca **igualdade exata** do rótulo normalizado e **exige valor não nulo** (`app.js:L112-L115`).
- `required(report,label)` lança `Conta não encontrada em {fileName}: {label}` (`L133-L137`) — ou seja, **layout divergente quebra a importação**, não a análise.

**Detecção de tipo** (`app.js:L117-L123`):

```js
let type = expectedKind;
if (has('(+) RECEITA BRUTA') && has('(=) LUCRO OU PREJUIZO LIQUIDO')) type = 'dre';
if (has('01 RECEITAS') && has('02 DESPESAS') && has('Saldo inicial')) type = 'financial';
if (['financial','dre'].includes(expectedKind) && type !== expectedKind) {
  const found = type === 'financial' ? 'demonstrativo financeiro' : type === 'dre' ? 'DRE' : 'relatório não reconhecido';
  throw new Error(`Arquivo invertido ou inválido: ${fileName} contém ${found}.`);
}
```

**Validação de cabeçalho das fontes complementares** (`app.js:L124-L126`), via `matrix[0]` normalizada:

| kind | Cabeçalhos exigidos (normalizados) | Erro |
|---|---|---|
| `sales` | `PRODUTO`, `TOTAL`, `DATA` | `{fileName} não segue o layout do relatório de vendas.` |
| `transactions` | `DESCRICAO`, `CATEGORIA`, `VALOR` | `{fileName} não segue o layout do extrato financeiro.` |
| `invoices` | `DATA DA COMPRA`, `DOCUMENTO`, `VALOR TOTAL` | `{fileName} não segue o layout das notas de entrada.` |

**Matriz vazia** (`app.js:L105`): `O relatório {fileName} está vazio ou fora do formato tabular.`

**Período** (`app.js:L107`): `matrix[0][1]` bruto — nos arquivos reais é `Novembro/2026`. É o texto que aparece no header do relatório.

**Registros genéricos** (`recordsFromMatrix`, `L95-L102`): cabeçalho normalizado → chave; linhas 100% vazias descartadas; valores crus. Duas colunas com o mesmo nome normalizado colidem (a última vence) — risco §10.

### 3.3 `financial` — Demonstrativo financeiro

**Layout real** (`demonstrativo-financeiro-novembro.xlsx`, 51 linhas):

| Col | Conteúdo |
|---|---|
| A | `Categoria financeira` (hierarquia por indentação: `01 RECEITAS`, `    01.01 DISPONIVEIS`, `        01.01.01 Dinheiro`) |
| B | `Novembro/2026` (valor numérico) |
| C | `Percentual(%)` (ignorado) |

**Contas extraídas** — `app.js:L139-L159`:

| Campo | Rótulo exato (normalizado) | Regra |
|---|---|---|
| `available` | `01.01 DISPONIVEIS` | `absolute()` |
| `cards` | `01.02 CARTOES` | `absolute()` (rótulo real tem espaço final: `01.02 CARTOES `) |
| `otherIncome` | `01.98 OUTRAS ENTRADAS` | `absolute()` |
| `nonoperationalIncome` | `01.99 ENOP - ENTRADAS NAO OPERACIONAIS` | `absolute()` |
| `openingBalance` | `Saldo inicial` | sinal original |
| `reportedNet` | `Lucro/prejuízo` | sinal original |
| `reportedClosing` | `Saldo final` | sinal original |
| `health` | `02.99.07 Plano de Saude` | `absolute()` |
| `investments` | `02.99.03 Aplicacoes Financeiras` | `absolute()` |
| `loans` | `02.99.05 Devolucao Emprestimos Mutuo / Socios` | `absolute()` |
| `dividends` | `02.99.06 Dividendos de Socios` | `absolute()` |
| `otherNonoperational` | `02.99.99 Outras Saidas Nao Operacionais` | `absolute()` |
| `taxes` | `02.02 IMPOSTOS S/ VENDAS` | `absolute()` |
| `suppliers` | `02.03 CUSTOS C/ MERCADORIAS` | `absolute()` |
| `personnel` | `02.04 DESPESAS C/ PESSOAL` | `absolute()` |
| `occupancy` | `02.05 DESPESAS C/ OCUPACAO` | `absolute()` |
| `administrative` | `02.06 DESPESAS ADMINISTRATIVAS` | `absolute()` |
| `financial` | `02.07 DESPESAS FINANCEIRAS` | `absolute()` |
| `operational` | `02.08 DESPESAS OPERACIONAIS` | `absolute()` |
| `maintenance` | `02.11 DESPESAS C/ MANUTENCOES` | `absolute()` |
| `replacements` | `02.12 REPOSICOES` | `absolute()` |

Derivados (`L154-L157`):

```js
data.sales = cents(data.available + data.cards);
data.operatingExpenses = sum(Object.keys(labels).map((key) => data[key]));
data.operatingResult = cents(data.sales - data.operatingExpenses);
data.adjustedOperatingResult = cents(data.operatingResult + data.otherIncome);
```

> `02.99` (SNOP, plano de saúde, empréstimos, dividendos, aplicações) **não** entra em `operatingExpenses`.

### 3.4 `dre` — DRE gerencial

**Mesmo layout de 2 colunas** (DRE-NOV-2.xlsx, 23 linhas). Extração — `app.js:L161-L167`:

```js
function extractDre(report) {
  return {
    revenue: absolute(required(report, '(+) RECEITA BRUTA')), cv: absolute(required(report, '(-) CV')),
    fees: absolute(required(report, '(-) DESPESAS OPERACIONAIS - VENDAS')),
    operatingResult: required(report, '(=) LUCRO OU PREJUIZO LIQUIDO'), finalResult: required(report, '(=) RESULTADO OPERACIONAL')
  };
}
```

**Atenção (nomenclatura trocada em relação ao rótulo):**

| Campo interno | Rótulo lido | valor nov/2026 |
|---|---|---|
| `d.operatingResult` | `(=) LUCRO OU PREJUIZO LIQUIDO` | 61.649,48 |
| `d.finalResult` | `(=) RESULTADO OPERACIONAL` | 103.983,48 |

O "resultado final" usado na conciliação é o **último** rótulo da DRE. Replicar exatamente para não mudar os números.

### 3.5 `sales` — Relatório de vendas (por produto)

**Layout real confirmado** (`relatorio-vendas-nov.xlsx`, planilha com 7.407 linhas incluindo o cabeçalho → 7.406 registros, 15 colunas):

`Filial | Data | Cód. | Produto | Grupos de produto | Preço | Vendas à vista | Qtde. à vista | Total vendas à vista | Vendas a prazo | Qtde. a prazo | Total vendas a prazo | Total de vendas | Qtde. total | Total`

Consumo (`app.js:L169-L189`):

```js
const value = Number(numeric(record['TOTAL']) || 0), qty = Number(numeric(record['QTDE. TOTAL']) || 0);
const group = cleanGroup(record['GRUPOS DE PRODUTO']), product = String(record['PRODUTO'] || 'Produto não informado');
const date = String(record['DATA'] || '');
...
const key = `${record['COD.'] || ''}|${product}`;
```

- `TOTAL` (última coluna) é o **faturamento total** do produto no dia (à vista + a prazo); `QTDE. TOTAL` é a **quantidade total**. Verificado numa linha com prazo: `Total vendas à vista 32,70 + Total vendas a prazo 10,90 = Total 43,60`, `Qtde. total 4`.
- Grupo passa por `cleanGroup` (`app.js:L90-L93`): remove prefixo `(1.1) MV | ` → `SALGADOS`; vazio vira `Sem grupo informado`.
- Produto é agrupado por `COD.|Produto`.

### 3.6 `transactions` — Extrato financeiro

**Layout real** (`extrato-novembro.xlsx`, 718 linhas, 8 colunas):

`Data | Descrição | Nr. doc. | Categoria | Conta bancária | Valor | Saldo | Situação`

Uso (`app.js:L198-L202`, `L219`): filtra **categoria exata** `02.03.01 Fornecedores` **e** `VALOR < 0`; guarda `date`, `description`, `document` (`NR. DOC.` ou `—`), `amount = |VALOR|`, `account` (`CONTA BANCARIA` ou `—`).

### 3.7 `invoices` — Notas de entrada

**Layout real** (`notas-entrada-nov.xlsx`, 154 linhas, 6 colunas):

`Data da compra | Fornecedor | CNPJ/CPF | Valor total | Documento | Situação`

Uso (`app.js:L194-L197`): `date`, `supplier`, `document`, `doc = normalizeDocument(DOCUMENTO)`, `amount = |VALOR TOTAL|`, `used=false`.

`normalizeDocument` (`L86-L88`): maiúsculas, remove espaços, **remove sufixo `-N`** (ex.: `001/6442778-1` → `001/6442778`).

### 3.8 Evidência dos arquivos reais (nov/2026)

| kind | arquivo | linhas | cabeçalho bate? |
|---|---|---|---|
| financial | `demonstrativo-financeiro-novembro.xlsx` | 51 | sim (labels 01/02/Saldo inicial) |
| dre | `DRE-NOV-2.xlsx` | 23 | sim (`(+) RECEITA BRUTA` … `(=) RESULTADO OPERACIONAL`) |
| sales | `relatorio-vendas-nov.xlsx` | 7.407 (7.406 dados) | sim (`PRODUTO`, `TOTAL`, `DATA`, `QTDE. TOTAL`) |
| transactions | `extrato-novembro.xlsx` | 718 | sim |
| invoices | `notas-entrada-nov.xlsx` | 154 | sim |

---

## 4. Modelo de dados

### 4.1 Estado da aplicação (`app.js:L4-L9`)

```js
const state = {
  financial: null, dre: null, sales: null, transactions: null, invoices: null,
  purchases: [], view: 'import', purchaseFilter: 'pending', purchaseSearch: '',
  settings: { consumption: 5412, uninvoiced: 3772.89, uninvoicedOverridden: true, deductHealth: true },
  exportPages: { result: true, sales: false }
};
```

### 4.2 Objeto de relatório (saída de `parseMatrix`, `app.js:L127-L130`)

```ts
type Report = {
  type: 'financial' | 'dre' | 'sales' | 'transactions' | 'invoices';
  fileName: string;
  period: string;                 // matrix[0][1] cru, ex. "Novembro/2026"
  rows: { label: string; norm: string; value: number | null; row: number }[]; // 2 colunas
  matrix: (string | number | null)[][];
  records: Record<string, unknown>[]; // cabeçalho normalizado -> célula
  // closures:
  get(label: string, occurrence?: number): number | null;
  has(label: string): boolean;
  // + campos de extractFinancial / extractDre quando aplicável
};
```

### 4.3 Pacote JSON (`REPORT_BUNDLE_SCHEMA`, `app.js:L22-L55`) — copiar verbatim

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://lagoa.cafe/schemas/relatorios-v1.json",
  "title": "Lagoa Café — Pacote de relatórios",
  "description": "Pacote de entrada contendo somente relatórios tabulares. Não representa backup ou configurações do app de conciliação.",
  "type": "object", "additionalProperties": false,
  "required": ["schema", "reports"],
  "properties": {
    "schema": { "const": "lagoa-cafe.relatorios/v1" },
    "period": { "type": "string", "pattern": "^\\d{4}-\\d{2}$", "description": "Competência no formato AAAA-MM." },
    "reports": {
      "type": "object", "additionalProperties": false,
      "required": ["financial", "dre"],
      "properties": {
        "financial": { "$ref": "#/$defs/tabularReport" },
        "dre": { "$ref": "#/$defs/tabularReport" },
        "sales": { "$ref": "#/$defs/tabularReport" },
        "transactions": { "$ref": "#/$defs/tabularReport" },
        "purchaseInvoices": { "$ref": "#/$defs/tabularReport" }
      }
    }
  },
  "$defs": {
    "tabularReport": {
      "type": "object", "additionalProperties": false,
      "required": ["fileName", "headers", "rows"],
      "properties": {
        "fileName": { "type": "string", "minLength": 1 },
        "headers": { "type": "array", "minItems": 1, "items": { "type": "string" } },
        "rows": { "type": "array", "items": { "type": "array", "items": { "type": ["string","number","boolean","null"] } } }
      }
    }
  }
}
```

Importação (`importJsonBundle`, `app.js:L279-L308`):
- exige `schema === 'lagoa-cafe.relatorios/v1'` e `reports.financial` + `reports.dre`; senão `JSON incompatível. Use schema "lagoa-cafe.relatorios/v1" e o objeto "reports".`
- mapeia `purchaseInvoices` → `invoices`;
- cada relatório precisa de `fileName`, `headers`, `rows` (arrays);
- reconstrói a matriz `[headers, ...rows]` e passa pelo **mesmo** `parseMatrix`;
- limpa todos os kinds antes de aplicar; `state.exportPages.sales` conforme presença.

### 4.4 Modelo de compras e ajustes

```ts
type Purchase = {
  id: number; date: string; description: string; document: string; doc: string;
  amount: number; account: string;
  status: 'pending' | 'suggested' | 'matched' | 'without' | 'ignored';
  invoiceIndex: number | null;   // protótipo guarda o índice da nota; sugestão em `suggestion`
  suggestion: number | null;
};
```

> Observação fiel: `buildPurchaseMatching` usa `purchase.invoiceIndex` para o vínculo e `purchase.suggestion` para a sugestão; `renderPurchaseReview` lê `purchase.suggestion` para exibir a nota (`app.js:L203-L211`, `L385-L387`).

### 4.5 DTOs sugeridos para o port (FastAPI)

```python
class TabularReport(BaseModel):
    fileName: str
    headers: list[str]
    rows: list[list[str | int | float | bool | None]]

class ReportBundle(BaseModel):
    schema: Literal["lagoa-cafe.relatorios/v1"]
    period: str | None = None          # AAAA-MM
    reports: dict[str, TabularReport]  # financial, dre obrigatórios

class Adjustments(BaseModel):
    consumption: float = 0
    uninvoiced: float = 0
    uninvoicedOverride: bool = False
    deductHealth: bool = True

class PurchaseState(BaseModel):
    id: int
    status: Literal["pending", "suggested", "matched", "without", "ignored"]
    invoiceIndex: int | None = None

class AnalysisResponse(BaseModel):
    period: str
    financial: dict
    dre: dict
    calculations: dict
    revenueBase: float
    margin: float
    residuals: dict
    sales: dict | None
    quality: list[dict]
    purchases: list[dict]
    adjustments: Adjustments
    exportPages: dict[str, bool]
```

---

## 5. Cálculos e métricas

### 5.1 Helpers numéricos e formatação (`app.js:L13-L19`)

```js
const cents = (value) => Math.round((Number(value) + Number.EPSILON) * 100) / 100;
const absolute = (value) => Math.abs(Number(value) || 0);
const sum = (values) => cents(values.reduce((total, value) => total + value, 0));
const money = (value) => new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(Number(value) || 0);
const number = (value, digits = 0) => new Intl.NumberFormat('pt-BR', { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(Number(value) || 0);
const percent = (value) => `${number(value, 1)}%`;
```

- `money()` produz `"R$"` + **U+00A0** (NBSP) + número (`R$ 42.668,50`). Em Python: `f"R$\u00A0{...}"` com milhar `.` e decimal `,`.
- `number(28577)` → `28.577`; `number(x,1)` → `14,3`; `percent(14.30)` → `14,3%`.
- `cents` é `Math.round` (half-up) com `EPSILON`; replicar (não usar `round()` do Python, que é banker's).

### 5.2 `numeric(value)` — parser de célula (`app.js:L62-L73`)

```js
if (typeof value === 'number' && Number.isFinite(value)) return value;
if (value === null || value === undefined || value === '') return null;
let text = String(value).replace(/R\$|\s/g, '').replace(/[^\d,.()-]/g, '');
if (!text) return null;
const negative = text.startsWith('(') && text.endsWith(')');
text = text.replace(/[()]/g, '');
if (text.includes(',') && text.includes('.')) text = text.replace(/\./g, '').replace(',', '.');
else if (text.includes(',')) text = text.replace(',', '.');
const parsed = Number(text);
return Number.isFinite(parsed) ? (negative ? -parsed : parsed) : null;
```

- `"(1.234,56)"` → `-1234.56`; `"R$ 1.234,56"` → `1234.56`; `"1,5"` → `1.5`.
- **Pegadinha:** `"1.234"` (só ponto, sem vírgula) → `1.234` (milhar vira decimal). Só é seguro porque o Excel entrega números.

### 5.3 `normalize(value)` (`app.js:L57-L60`)

```js
String(value ?? '').replace(/^=+\s*"/, '').replace(/"$/, '')
  .normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/\s+/g, ' ').trim().toUpperCase();
```

Remove acento, colapsa espaços, `trim`, caixa alta, e limpa rótulo vindo como fórmula (`=+"..."`).

### 5.4 `calculations()` — núcleo (`app.js:L221-L233`)

```js
const consumption = Math.max(0, Number(state.settings.consumption) || 0), uninvoiced = currentUninvoiced();
const healthDeduction = state.settings.deductHealth ? f.health : 0;
const companyResult = cents(f.adjustedOperatingResult - healthDeduction);
const nonoperationalNet = cents(f.nonoperationalIncome - f.loans - f.otherNonoperational - (state.settings.deductHealth ? 0 : f.health));
const netMovement = cents(companyResult + nonoperationalNet - f.investments - f.dividends);
const revenueDifference = cents(d.revenue - f.sales - f.otherIncome), supplierDifference = cents(f.suppliers - d.cv), finalDifference = cents(d.finalResult - f.reportedNet);
const revenueResidual = cents(revenueDifference - consumption - d.fees), supplierResidual = cents(supplierDifference - uninvoiced), globalResidual = cents(finalDifference - consumption - uninvoiced);
const revenueBase = cents(f.sales + f.otherIncome), margin = revenueBase ? companyResult / revenueBase * 100 : 0;
```

Tabela de fórmulas (todas com `cents`):

| Métrica | Fórmula |
|---|---|
| Receita de vendas | `f.sales = f.available + f.cards` |
| Despesas operacionais | `Σ(taxes, suppliers, personnel, occupancy, administrative, financial, operational, maintenance, replacements)` |
| Resultado operacional | `f.sales − f.operatingExpenses` |
| Resultado operacional ajustado | `f.operatingResult + f.otherIncome` |
| Plano de saúde deduzido | `deductHealth ? f.health : 0` |
| **Resultado ajustado da empresa** | `f.adjustedOperatingResult − healthDeduction` |
| Não operacional líquido | `f.nonoperationalIncome − f.loans − f.otherNonoperational − (deductHealth ? 0 : f.health)` |
| Movimentação líquida | `companyResult + nonoperationalNet − f.investments − f.dividends` |
| Diferença de receita | `d.revenue − f.sales − f.otherIncome` |
| Diferença de fornecedores | `f.suppliers − d.cv` |
| Diferença final | `d.finalResult − f.reportedNet` |
| Resíduo de receita | `revenueDifference − consumption − d.fees` |
| Resíduo de fornecedores | `supplierDifference − uninvoiced` |
| Resíduo global | `finalDifference − consumption − uninvoiced` |
| Base de receita | `f.sales + f.otherIncome` |
| Margem ajustada | `companyResult / revenueBase × 100` |

**Invariante de ouro** (nov/2026, com `deductHealth=true`): `nonoperationalNet = 53.639,84`, `netMovement = 95.062,29`, e `openingBalance + netMovement = 152.079,91 = reportedClosing`. `reportedNet` também é 95.062,29 — por isso `finalDifference` mede exatamente a diferença de resultado.

### 5.5 `salesMetrics()` (`app.js:L169-L189`)

```js
total = cents(total); quantity = cents(quantity);
const dayCount = days.size;                       // dias distintos com data
groupList = [...].map(item => ({ ...item, share: total ? item.total / total * 100 : 0, daily: dayCount ? item.total / dayCount : 0 }))
productList = [...].sort((a,b) => b.total - a.total);
return { total, quantity, dayCount, dailyAverage: total / dayCount, itemsPerDay: quantity / dayCount,
         groups: groupList, products: productList, dreDifference: state.dre ? cents(total - state.dre.revenue) : null };
```

| Métrica | Fórmula |
|---|---|
| Faturamento | `Σ record.TOTAL` |
| Itens vendidos | `Σ record['QTDE. TOTAL']` |
| Dias com movimento | `|{ record.DATA }|` |
| Venda média diária | `total / dayCount` |
| Itens por dia | `quantity / dayCount` |
| Participação do grupo | `grupo.total / total × 100` |
| Média diária do grupo | `grupo.total / dayCount` |
| Diferença vs DRE | `total − d.revenue` |

Top produtos: `metrics.products.slice(0, 10)` (`app.js:L436`).

### 5.6 Compras sem nota (`app.js:L191-L219`)

```js
state.purchases = state.transactions.records.filter((record) => String(record['CATEGORIA'] || '').trim() === '02.03.01 Fornecedores' && Number(numeric(record['VALOR']) || 0) < 0).map(...)
// match exato por documento
const candidate = invoices.find((invoice) => !invoice.used && invoice.doc === purchase.doc);
// sugestão: 1 único candidato com |valor| < 0,005 e |data| <= 45 dias
const candidates = invoices.filter((invoice) => !invoice.used && Math.abs(invoice.amount - purchase.amount) < 0.005 && daysBetween(invoice.date, purchase.date) <= 45);
```

- `autoUninvoicedTotal()` = `Σ amount` dos `status === 'without'` (`L217`).
- `currentUninvoiced()` = automático **somente** se extrato+notas existem **e** `uninvoicedOverridden === false`; senão `max(0, settings.uninvoiced)` (`L218`).
- `supplierExtractTotal()` = `Σ |VALOR|` dos fornecedores do extrato (`L219`).
- `buildPurchaseMatching` roda a cada import de extrato/notas e **reseta o override** (`L212-L214`), gravando o total automático no input.
- `updatePurchase` (`L391-L400`): `without` marca, `ignore` ignora, `link` vincula a sugestão (`status='matched'`), `restore` volta para `suggested`/`pending` e zera vínculo.

### 5.7 Alertas de qualidade (`app.js:L354-L365`)

| Alerta | Condição de warning | Texto |
|---|---|---|
| Vendas × receita bruta da DRE | `|sales.dreDifference| >= 0.01` | `{vendas} no relatório de vendas contra {DRE} na DRE.`; valor = `|diferença|` |
| Fornecedores no extrato × demonstrativo | `|extrato − f.suppliers| >= 0.01` | `{extrato} no extrato contra {demo} no demonstrativo. Revise a competência antes de concluir.` |
| Revisão de compras sem nota | `pending+suggested > 0` | `{n} lançamentos pendentes ou sugeridos; {R$} confirmados como sem nota.` |
| Ajuste manual de compras sem nota | override + fontes completas | `O valor informado substitui o total revisado de {R$}.` |
| Sem fontes complementares | nenhum item | `Nenhuma fonte complementar importada` / `Importe vendas, extrato e notas para ampliar os alertas de qualidade.` / valor `Base mínima` |

### 5.8 Golden numbers — novembro/2026 (para testes de regressão)

Entradas reais + defaults do protótipo (`consumption=5412`, `uninvoiced=3772.89`, `deductHealth=true`, sem `transactions/invoices`):

| Variável | Valor |
|---|---|
| `f.available` | 119.748,65 |
| `f.cards` | 178.355,52 |
| `f.otherIncome` | 86,30 |
| `f.nonoperationalIncome` | 114.583,03 |
| `f.openingBalance` / `f.reportedNet` / `f.reportedClosing` | 57.017,62 / 95.062,29 / 152.079,91 |
| `f.health` | 10.059,79 |
| `f.investments` / `f.loans` / `f.dividends` / `f.otherNonoperational` | 646,05 / 50.000,00 / 600,00 / 10.943,19 |
| `f.suppliers` | 151.910,95 |
| `f.sales` | **298.104,17** |
| `f.operatingExpenses` | **245.462,18** |
| `f.operatingResult` | **52.641,99** |
| `f.adjustedOperatingResult` | **52.728,29** |
| `d.revenue` / `d.cv` / `d.fees` | 305.924,77 / 148.088,79 / 2.635,27 |
| `d.operatingResult` (LUCRO OU PREJUIZO LIQUIDO) | 61.649,48 |
| `d.finalResult` (RESULTADO OPERACIONAL) | 103.983,48 |
| `companyResult` | **42.668,50** |
| `nonoperationalNet` | 53.639,84 |
| `netMovement` | **95.062,29** |
| `revenueDifference` | 7.734,30 |
| `supplierDifference` | 3.822,16 |
| `finalDifference` | 8.921,19 |
| `revenueResidual` | **−312,97** |
| `supplierResidual` | **49,27** |
| `globalResidual` | **−263,70** → pill `Quase conciliado` (|263,70| < 500) |
| `revenueBase` | 298.190,47 |
| `margin` | **14,3 %** |

Com `sales` importado: `total = 305.950,75`, `quantity = 28.577`, `dayCount = 30`, `dailyAverage = 10.198,36`, `itemsPerDay = 952,6`, `grupos = 20`, `produtos = 729`, `dreDifference = 25,98`.

Grupos (top 6): SALGADOS 59.401,28 (19,4%), PRATOS 53.115,71 (17,4%), BEBIDAS S/ ALCOOL 46.969,61 (15,4%), REGIONAIS 26.060,71 (8,5%), CAFES 26.048,23 (8,5%), SANDUICHES 21.514,49 (7,0%).

Top produtos: PARMEGIANA DE BOI 14.404,61 (378), COXINHA FRANGO CATUPIRY 9.214,46 (718), CAFE EXPRESSO GRANDE C/LEITE 8.664,41 (795).

Compras: 173 lançamentos de fornecedores; 153 notas; **72 matched**, **2 suggested**, **99 pending**; soma do extrato 170.718,86 (vs 151.910,95 no demonstrativo → alerta); `autoUninvoicedTotal = 0` até marcar itens como “sem nota”.

---

## 6. Conciliação

1. **Receita**: DRE (regime de competência) × demonstrativo (caixa). Diferença deve ser explicada por **consumo interno** (venda não faturada) e **taxas de vendas** (que a DRE desconta da receita, mas o demonstrativo lança como despesa).
2. **Fornecedores / CV**: `f.suppliers` × `d.cv`; diferença deve ser explicada por **compras sem nota** (despesa no CV sem lastro no extrato).
3. **Resultado final**: `d.finalResult` × `f.reportedNet`; resíduo = diferença − consumo − compras sem nota.
4. **Tolerâncias**: tudo em centavos; “conciliado” = `|x| < 0.01`. Não existe tolerância percentual. Para a pill: `< 0.01` → Conciliado; `< 500` → Quase conciliado; senão Em revisão (`app.js:L321`, `L333`).
5. **Classificação das divergências**: verde (`.residual-ok`) quando fecha; âmbar (`.residual-warning`) caso contrário. Valores **sempre exibidos em módulo** na tabela e na faixa de resíduo; o sinal só existe internamente.
6. **Matching de notas** (assistido): vínculo exato por documento normalizado; sugestão só com **1** candidato por valor (±0,005) e data ≤ 45 dias; o usuário decide `Vincular nota`, `Sem nota`, `Ignorar` ou `Restaurar`.
7. **Estado dos itens**: `pending` (Sem correspondência), `suggested` (Correspondência sugerida), `matched` (Correspondido), `without` (Sem nota confirmado), `ignored` (Ignorado) — `app.js:L367-L370`.

Fluxo de explicação (texto do rodapé do relatório, `app.js:L412`):
> `Diferença de fornecedores/CV de {supplierDifference}; compras sem nota de {uninvoiced} ({sourceText}); resíduo de {supplierResidual}. Após as explicações de receita, consumo interno e compras sem nota, resíduo global de {globalResidual}.`

onde `sourceText` = `valor revisado no extrato` (sem override) ou `valor manual` (`L411`).

---

## 7. Relatório final (A4)

### 7.1 Geometria e impressão

| Regra | Valor | Origem |
|---|---|---|
| Tamanho | A4 210×297 mm | `styles.css:L19`, `L20` |
| Margem de página | `0` (`@page`) | `L19` |
| Padding da página (tela) | `10mm 11mm 8mm` | `L15` |
| Padding (print) | `9mm 10mm 7mm` | `L20` |
| Altura/largura (print) | `210mm × 297mm` fixos, `overflow:hidden` | `L20`, `L32` |
| Quebra entre páginas | `.print-page-break { break-before: page }` | `L32` |
| Cor de fundo | `var(--paper)` com `print-color-adjust: exact` | `L20` |
| Tipografia na impressão | linhas caem de 11,5px → **10,8px**, rodapé 8,2px | `L20` |

`renderReport` (`app.js:L459-L466`):

```js
if (state.exportPages.result) pages.push(resultReportHtml());
if (state.exportPages.sales && state.sales) pages.push(salesReportHtml());
$('#report-mount').innerHTML = pages.length ? pages.join('') : '<div class="panel"><h2>Nenhuma página selecionada</h2><p>Selecione ao menos uma página para visualizar e exportar.</p></div>';
$$('#report-mount .report-page').forEach((page, index) => page.classList.toggle('print-page-break', index > 0));
```

### 7.2 Página 1 — "Relatório de resultado" (`app.js:L404-L429`)

Ordem exata:

1. **Header** `.report-header` (grid 1fr/auto, borda inferior 6px navy):
   - esquerda `.report-brand`: logo `./assets/logo-lagoa-cafe.png`, `Lagoa Café` (Caladea 28px), `Relatório de resultado` (12px, uppercase, letter-spacing .115em), `{period} · Regime de competência`
   - direita `.report-header-result`: label `Resultado ajustado da empresa`, valor grande (27px), legenda `Após o plano de saúde dos sócios` / `Sem dedução do plano de saúde`
2. **Resumo** `.report-summary` — 3 métricas:
   | Label | Valor | Sub |
   |---|---|---|
   | Receita operacional | `f.sales` | `Dinheiro, Pix e cartões` |
   | Resultado operacional ajustado | `f.adjustedOperatingResult` | `Inclui outras entradas de {f.otherIncome}` |
   | Margem ajustada da empresa | `percent(c.margin)` | `Resultado ajustado ÷ receitas e outras entradas` |
3. **Grid** `.report-grid` (1.15fr / .85fr):

   **Coluna esquerda — "Operação" (sub: "Receitas e despesas")**
   - grupo `Receitas operacionais`: `Dinheiro e Pix` (`f.available`), `Cartões de crédito e débito` (`f.cards`), subtotal `Receita operacional de vendas`
   - grupo `Despesas operacionais`: `Impostos sobre vendas · Simples Nacional` (− `f.taxes`), `Custos com mercadorias e matéria-prima` com `<small>Inclui consumo interno dos sócios de {consumption}</small>` e classe `highlight` (− `f.suppliers`), `Despesas com pessoal`, `Despesas com ocupação`, `Despesas administrativas`, `Despesas financeiras`, `Despesas operacionais`, `Manutenções`, `Reposições`
   - subtotal `Total das despesas operacionais` (− `f.operatingExpenses`)
   - `Resultado operacional` (linha simples)
   - `Outras entradas · créditos de pessoa jurídica` (+ `f.otherIncome`)
   - `Resultado operacional ajustado` (`.total`)

   **Coluna direita (aside)**
   - `Consumo interno` (sub "Destaque do custo"): caixa `.report-note-box` com valor grande laranja, texto "Valor já incluído nos custos de {f.suppliers}. Não é somado nem deduzido novamente." e "Demais custos com mercadorias e matéria-prima: {f.suppliers − consumption}."
   - `Despesa dos sócios` (sub "Custo da empresa"): `Plano de saúde dos sócios` (− `f.health` ou R$ 0) + `.report-health-total` com texto `Fora das despesas operacionais` / `Não deduzido do resultado` e valor `healthDeduction`
   - Caixa navy `.report-result-adjusted`: `Resultado ajustado da empresa` + `companyResult` + legenda `{adjustedOperatingResult} − {healthDeduction}`
   - `Não operacionais` (sub "Fora do resultado"): `Outras entradas não operacionais` (+), `Devolução de empréstimos, mútuos ou sócios` (−), `Outras saídas não operacionais` (−), [se não deduziu saúde: `Plano de saúde dos sócios` (− `f.health`)], total `Saldo líquido não operacional` (`.total`)
   - `Investimentos e distribuição`: `Aplicações financeiras` (−), `Dividendos de sócios` (−)
4. **Reconciliação** `.report-reconciliation` (borda superior 6px navy):
   - fluxo: `Resultado ajustado da empresa`, `Saldo líquido não operacional` (+), `Aplicações financeiras` (−), `Dividendos de sócios` (−), `Movimentação líquida do período` (`.movement`)
   - balanço: `Saldo inicial`, `Movimentação líquida` (+), `Saldo final` calculado = `cents(openingBalance + netMovement)` (linha `.final`)
5. **Footer** `.report-footer`: bloco "Notas de conciliação:" com o texto do §6 e `.source`: `Base: demonstrativo financeiro` + `Lagoa Café · {period}`.

### 7.3 Página 2 — "Indicadores de vendas" (`app.js:L431-L445`)

1. **Header**: logo + `Lagoa Café` + `Indicadores de vendas` + `{period} · Relatório por produto`; direita: `Venda média diária` (`metrics.dailyAverage`), sub `{dayCount} dias com movimento`.
2. **KPIs** `.sales-kpis` (4): `Faturamento` (total), `Itens vendidos` (quantity), `Itens por dia` (`number(itemsPerDay,1)`), `Grupos ativos` (nº de grupos).
3. **Destaque** `.sales-highlight` (faixa navy): `Comparativo com a DRE` → `d.revenue` ("Receita bruta registrada na DRE"); à direita `Vendas acima da DRE`/`Vendas abaixo da DRE` + `|dreDifference|` ("Diferença absoluta entre as fontes").
4. **Duas colunas** `.sales-columns`:
   - **Desempenho por grupo** (`.group-table`): colunas `Grupo | Faturamento | % | Qtde. | Média/dia`; célula do grupo tem `.group-name` + barra `.group-track > i` com `width = share%`; `tfoot` com `Total`, `100,0%`, quantidade total e média diária.
   - **Principais produtos** (`.product-table`): `Produto | Faturamento | Qtde.`, top 10, com `.product-rank` (`01`…`10`).
5. **Footer metodologia** `.sales-method` (texto exato):
> "**Metodologia:** a venda média diária considera somente os dias com movimento. O ticket médio por cliente não é apresentado porque o relatório não contém identificador único de cupom; a coluna "Total de vendas" representa registros por produto e não vendas únicas. Grupos sem classificação são mantidos como "Sem grupo informado".
> **Fonte:** {fileName} · {n} linhas processadas."

### 7.4 Regras de formatação

- Moeda sempre `R$` + NBSP + milhar `.` + decimal `,` (`Intl` pt-BR).
- Percentual com **1 decimal** e vírgula: `14,3%`; na tabela de grupos o total usa literal `100,0%`.
- Quantidades: `number(qty)` sem decimais; `itens/dia` com 1 decimal.
- Sinais: valores de despesa são exibidos com **`−`** (U+2212) + espaço + `money(valor_positivo)`; entradas com `+`. Nunca se usa número negativo na string.
- Rótulos em Title Case; microtítulos em uppercase com `letter-spacing` .05–.12em.

### 7.5 Geração

`reportLine(name, value, className)` (`app.js:L402`):

```js
function reportLine(name, value, className = '') { return `<div class="report-line ${className}"><span class="name">${name}</span><span class="value">${value}</span></div>`; }
```

`name` aceita HTML (usado para `<br><small>`); `value` é string já formatada. Nomes dinâmicos (grupo, produto, arquivo, período) passam por `escapeHtml` (`L19`).

---

## 8. Design tokens

### 8.1 Cores (`styles.css:L4`) — OKLCH (fonte) + hexadecimal aproximado (sRGB)

| Token | OKLCH | Hex aprox. | Uso |
|---|---|---|---|
| `--navy` | `oklch(0.27 0.047 235)` | `#0A2A3A` | header, títulos, bordas fortes, caixas de resultado |
| `--navy-2` | `oklch(0.34 0.052 235)` | `#193C4F` | hover do botão primário |
| `--orange` | `oklch(0.66 0.19 39)` | `#EE5D27` | acento, eyebrows, destaque de custo, barra de grupo |
| `--paper` | `oklch(0.975 0.004 65)` | `#F9F6F4` | fundo da página A4 e de diálogos |
| `--surface` | `oklch(0.995 0.001 65)` | `#FEFDFD` | cards, inputs e texto sobre navy |
| `--canvas` | `oklch(0.945 0.006 65)` | `#F0ECE9` | fundo do app |
| `--ink` | `oklch(0.25 0.025 235)` | `#16242C` | texto principal |
| `--muted` | `oklch(0.47 0.025 235)` | `#4E5D67` | texto secundário |
| `--line` | `oklch(0.27 0.047 235 / .14)` | navy 14% | divisórias |
| `--soft` | `oklch(0.27 0.047 235 / .05)` | navy 5% | fundos suaves |
| `--success` | `oklch(0.48 0.105 155)` | `#1D6E42` | conciliado, upload ok |
| `--warning` | `oklch(0.57 0.13 65)` | `#AA6400` | resíduo, alerta |
| `--danger` | `oklch(0.52 0.17 28)` | `#B6322B` | erro |
| `--shadow` | `0 14px 36px oklch(0.2 0.02 235 / .09)` | — | página A4 na tela |
| toggle off | `oklch(0.7 0.02 235)` | `#93A1A9` | switch desligado |
| status dot | `oklch(0.77 0.15 155)` | `#56D089` | badge "Processamento local" |

### 8.2 Tipografia

| Papel | Família | Pesos | Tamanhos |
|---|---|---|---|
| Texto | **Carlito** (metric-compatible com Calibri) | 400 / 700 | base `16px/1.5`; corpo de UI 12–14px |
| Títulos | **Caladea** (metric-compatible com Cambria) | 700 | h1 42px (32px no toolbar), h2 de painel 21px, h1 compacto 35px, 24px seções complementares |
| Números | mesma família com `font-variant-numeric: tabular-nums lining-nums` | — | — |

Arquivos: `assets/carlito-regular.ttf`, `assets/carlito-bold.ttf`, `assets/caladea-bold.ttf` (+ fallback `Arial`/`Georgia`).

### 8.3 Espaçamento / layout

- Container máximo `1480px`; shell `250px` sidebar + conteúdo; workspace `padding: 44px 48px 64px`; `.view` máx. `1160px`.
- Breakpoints: `1050px` (esconde badge, sidebar 210px, grid de análise 1 coluna) e `760px` (sidebar oculta, grids 1 coluna, tabela com `min-width:690px`, relatório com scroll horizontal).
- Componentes-chave: `.panel` (surface + borda `--line` + 22px), `.reconciliation-status` (navy), `.status-pill`, `.money-input` (44px), `.toggle-visual` (42×24), `.primary-button` (46px, raio 3px), `.secondary-button`, `.text-button`, `.discrepancy-table`, `.quality-item`, `.purchase-*`, `.page-selector`.
- Foco visível: `outline: 3px solid var(--orange); outline-offset: 3px` (`styles.css:L8`); `prefers-reduced-motion` desliga animações (`L18`).

### 8.4 Logo

`assets/logo-lagoa-cafe.png` — **420×288**, usado: header 45×45 (`filter: invert(1)`), relatório 56×56 (tela) / 51×51 (print). Preservar proporção; o header inverte para branco.

---

## 9. Port para o Neo-Caixa (FastAPI + Svelte, download automático)

### 9.1 Arquitetura recomendada

```
app/modules/relatorio/
  __init__.py        # APIRouter(prefix="/api/relatorio")
  bundle.py          # ReportBundle, TabularReport, validação (pydantic)
  parsers.py         # port fiel de normalize/numeric/parse_matrix/extract_*
  metrics.py         # calculations, sales_metrics, purchase_matching (puro)
  service.py         # orquestra download -> parse -> persistência -> análise
  cloudfy.py         # baixa os 5 relatórios (reusa automacao do conciliador)
  pdf.py             # HTML -> PDF via Playwright (print_to_pdf)
  templates/relatorio_resultado.html, relatorio_vendas.html
  static/relatorio.css
```

- `parsers.py` e `metrics.py` **puros** (sem I/O) para testar com os XLSX reais (fixtures).
- `cloudfy.py` reusa o que já existe em `app/modules/conciliador/automacao.py`: abrir modal por `ClickLink`, escolher selectize por `skn-id`, clicar `EXCEL(XLS)` e salvar o download (`_abrir_relatorio`, `_selecionar_opcao`, `_exportar_excel`).
- Persistência: TinyDB (já é o driver do app), coleção `relatorios_periodos`, chave `periodo` (`YYYY-MM`), guardando bundle + ajustes + estados de compra + análise calculada. Guardar também o caminho dos XLSX baixados (rastreabilidade).

### 9.2 API (contrato sugerido)

| Método | Rota | Descrição |
|---|---|---|
| `POST` | `/api/relatorio/importar` | `{ "periodo": "2026-11" }` → baixa os 5 (2 obrigatórios + 3 opcionais), parseia, persiste e devolve `AnalysisResponse` + `sources[]` com status por kind |
| `GET` | `/api/relatorio/atual` | devolve o último período importado + análise + ajustes + compras |
| `PATCH` | `/api/relatorio/ajustes` | `{ consumption?, uninvoiced?, uninvoicedOverride?, deductHealth? }` → recalcula e devolve análise |
| `POST` | `/api/relatorio/compras/{id}` | `{ "action": "without|ignore|link|restore" }` → recalcula `autoUninvoiced` |
| `GET` | `/api/relatorio/exportar.pdf` | opcional `?paginas=resultado,vendas` → PDF A4 (Playwright) |
| `GET` | `/api/relatorio/schema` | devolve o JSON Schema (§4.3) |

Erros: `400` para layout inválido (mensagem idêntica à do protótipo), `409` se a automação estiver ocupada, `502` para falha de download, `500` com detalhe legível (padrão já usado no conciliador).

### 9.3 Download automático — mapa `data-kind` → relatório Cloudfy

| kind | Relatório Cloudfy provável | Colunas que o parser exige | Confiança | Observações |
|---|---|---|---|---|
| `financial` | "Demonstrativo financeiro" (categoria financeira + saldo) | 2 colunas: rótulo/valor; rótulos `01 RECEITAS`, `02 DESPESAS`, `Saldo inicial`, `Lucro/prejuízo`, `Saldo final` | **média** — confirmar tela/relatório | É o único layout com `Saldo inicial/final`; se o Cloudfy não tiver, manter upload manual só deste |
| `dre` | "DRE gerencial" | 2 colunas; `(+) RECEITA BRUTA`, `(-) CV`, `(-) DESPESAS OPERACIONAIS - VENDAS`, `(=) LUCRO OU PREJUIZO LIQUIDO`, `(=) RESULTADO OPERACIONAL` | **média/baixa** — pode ser planilha externa | Se externo, aceitar upload/colar matriz; o resto do fluxo não muda |
| `sales` | "Relatório de vendas" (por produto) | `PRODUTO`, `TOTAL`, `DATA`, `QTDE. TOTAL`, `GRUPOS DE PRODUTO`, `COD.` | **alta** (layout idêntico ao XLSX real de nov/2026) | Exportar Excel do relatório de vendas do período |
| `transactions` | Extrato do gerenciador financeiro (contas) | `DESCRICAO`, `CATEGORIA`, `VALOR`, `DATA`, `NR. DOC.`, `CONTA BANCARIA` | **alta** (idem) | Filtrar categoria `02.03.01 Fornecedores` no parser |
| `invoices` | Notas de entrada | `DATA DA COMPRA`, `DOCUMENTO`, `VALOR TOTAL`, `FORNECEDOR` | **alta** (idem) | Exportar notas do período |

**Estratégia de download (independente do menu exato):**
1. Resolver `periodo` → `data_ini`/`data_fim` (1º e último dia do mês) e preencher as datas nos relatórios que exigem `Data inicial`/`Data final` (no Cloudfy observado pelo Neo-Caixa esses campos são `skn-id="Components.ENT_DT_INI"`/`"Components.ENT_DT_FIM"` — reconferir na tela de cada relatório).
2. Para cada relatório: abrir via `ClickLink(item)` (não por clique no `<a>`, que é instável), esperar o `uk-modal-dialog`, selecionar tipo/variação pelo `skn-id` do selectize, clicar no Excel **visível** e salvar o download.
3. Se um obrigatório falhar → abortar com mensagem clara e não gerar relatório parcial. Se um opcional falhar → seguir com degradação (mesma UI de "fonte ausente").
4. Cachear por período: se já existe bundle com os XLSX baixados e hash igual, não rebaixar (a menos que `?forcar=true`).

> **Evidência paralela (probe no repo):** a rota Cloudfy `H02SF0201O` abre uma tela chamada **"Demonstrativo resultado"**
> com `Categoria financeira` e botões `GERAR RELATÓRIO` / `EXCEL` (arquivos `probe_H02SF0201O.html`, `probe_dre*.py`).
> É a melhor candidata para `financial` e/ou `dre`; falta validar o XLSX gerado contra os rótulos da §3.3/§3.4.

> A coluna "Confiança" é uma inferência a partir do layout dos arquivos reais — **não** é confirmação de menu do Cloudfy. Validar cada download no ambiente antes de fechar o módulo.

**Diferenças a tratar no port:** não há mais "upload zone" — a etapa 1 vira "Período + status das fontes", com barra de progresso por relatório e botão `Importar do Cloudfy`. O restante da tela (cards, `.loaded`, status) pode ser reaproveitado como *status cards* read-only.

### 9.4 Svelte (front)

- Rota nova (`/relatorio`), 3 `section` com o mesmo `hidden`/`active` do protótipo (ou router).
- Estado via store: `bundleMeta`, `analysis`, `adjustments`, `purchases`, `exportPages`.
- Ajustes enviam `PATCH` com debounce; compras enviam `POST` por item e recebem a análise recalculada (fonte da verdade no backend).
- CSS: portar os tokens para `relatorio.css` (ou `@theme` do Tailwind v4 com `--color-navy: oklch(...)` etc.). Reaproveitar classes do protótipo reduz risco visual.
- Numeração/formatação: replicar `money/number/percent` — em Svelte, `Intl.NumberFormat('pt-BR')` já dá o NBSP correto; para testes de snapshot, comparar com `R$\u00A0`.

### 9.5 PDF no servidor

Duas opções (o app já depende de `playwright` e `reportlab`):

1. **Recomendada: Playwright `page.pdf`** — renderizar o mesmo HTML/CSS com fontes e logo como `data:` URLs, `print_background=True`, `prefer_css_page_size=True`, `margin=0`. Garante fidelidade ao CSS A4 (quebras, cores, tamanhos de print).
2. Reportlab — exigiria reescrever o layout; só se for requisito não usar Chromium.

No caso 1, incluir no HTML as duas páginas na ordem escolhida e manter `.print-page-break`.

### 9.6 Testes

- Fixtures: os 5 XLSX reais de nov/2026 (anonimizar? já são do próprio negócio) + os golden numbers de §5.8.
- Casos: DRE/financeiro trocados (erro "Arquivo invertido"), rótulo ausente ("Conta não encontrada"), planilha vazia, valores como texto `R$`, negativos entre parênteses, `1.234` sem vírgula (documentar comportamento), documento com sufixo `-1`, sugestão ambígua (2 candidatos → continua `pending`), `deductHealth=false`, override manual, reset.
- Snapshot do HTML do relatório e (se possível) hash do PDF.

---

## 10. Riscos e pegadinhas do port

1. **SheetJS vendorizado** (881 KB, sem versão no header além de "xlsx.js © 2013-present SheetJS"): no backend trocar por `openpyxl` (xlsx; já é dependência) e `xlrd` (xls; também já é dependência). Não portar o vendor.
2. **Nomes de rótulo são contrato**: qualquer mudança de acento/espaço/pontuação quebra a importação. `normalize` cobre acento/caixa/espaço, mas não sinônimos. Criar um **mapa de aliases** (ex.: `02.99.07 Plano de Saúde` → já coberto; `CUSTOS C/ MERCADORIA` sem S não).
3. **Rótulo repetido**: `get(label, occurrence=0)` pega a primeira ocorrência; a DRE real tem `(-) DESPESAS OPERACIONAIS` duas vezes (total e filho). Nunca usar esse rótulo para valor — o protótipo usa `(-) DESPESAS OPERACIONAIS - VENDAS`.
4. **`d.finalResult` lê `(=) RESULTADO OPERACIONAL`** e `d.operatingResult` lê `(=) LUCRO OU PREJUIZO LIQUIDO` — invertido em relação ao nome. Manter e documentar, senão a diferença final muda.
5. **Coluna C (`Percentual(%)`) é ignorada**; percentuais são recalculados. Não usar a coluna para nada.
6. **`numeric` ambíguo para milhar sem decimal** (`"1.234"` → 1,234). No Excel real chega número; se algum export vier texto, normalizar no backend com regra explícita (ex.: ponto seguido de 3 dígitos e sem vírgula = milhar).
7. **Duplicidade de cabeçalho** em `records`: `headers.forEach` sobrescreve. O arquivo de vendas tem 5 colunas começando com "Total/Qtde"; só existe um `TOTAL` e um `QTDE. TOTAL` exatos hoje. Mapear explicitamente (`Total` = última coluna) e validar.
8. **Datas**: só `dd/mm/yyyy` (`parseDate`). O Cloudfy entrega nesse formato; se vier `Date` do Excel, tratar no backend (`cellDates` hoje é `false`).
9. **Matching de notas frágil**: documento normalizado + valor exato (0,005) + 45 dias. Em nov/2026 há 99 pendências — sem revisão humana o valor automático de "sem nota" fica **0** e o resíduo de fornecedores continua 3.822,16.
10. **Defaults mágicos**: `consumption = 5412` e `uninvoiced = 3772.89` são valores de um mês específico. No port, iniciar em 0 e persistir por período (ou manter como "último valor informado" explicitamente).
11. **Override x automático**: `currentUninvoiced` só usa o automático quando extrato **e** notas existem e o usuário não digitou. Digitar no campo liga o override; `restore` desliga. Replicar as duas flags.
12. **Resíduo assinado x exibido**: a UI mostra módulo; a pill decide pelo módulo; o texto do relatório também usa módulo. Se o port exibir sinal em algum lugar, os testes de snapshot quebram.
13. **Impressão**: sem `print-color-adjust: exact` as faixas navy saem brancas; sem `@page { margin:0 }` a página desloca; sem `height:297mm` e `overflow:hidden` a página 1 vaza para a 2.
14. **Fontes**: Carlito/Caladea são substitutas métricas de Calibri/Cambria (licenciamento). No PDF server-side, embutir os TTFs; sem elas, o layout muda de largura.
15. **Logo 420×288** (não quadrada) usada em caixa 45/56/51 px: `object-fit: contain`; no header há `filter: invert(1)`.
16. **Interação humana**: revisão de compras (pills e botões), dois campos de ajuste, toggle do plano de saúde e seleção de páginas. Automatizar tudo isso muda os números; o port deve manter os mesmos controles.
17. **`sales` sem cupom** não permite ticket médio por cliente — a UI documenta isso no rodapé; não "inventar" a métrica no port.
18. **Período** vem de `matrix[0][1]` ("Novembro/2026"), não do nome do arquivo: ao baixar do Cloudfy, gerar/validar esse rótulo.

---

## 11. Checklist de implementação

1. Portar `parsers.py` (normalize, numeric, parse_matrix, extract_financial, extract_dre) e validar contra os 5 XLSX reais (golden §5.8).
2. Portar `metrics.py` (calculations, sales_metrics, matching) com testes puros.
3. Implementar `cloudfy.py` baixando `sales`, `transactions`, `invoices` (layout confirmado) e resolver `financial`/`dre` (confirmar origem; fallback upload).
4. Endpoints `importar/atual/ajustes/compras` + persistência por período.
5. Svelte: etapa 1 (status das fontes), etapa 2 (ajustes + tabela + qualidade + diálogo de compras), etapa 3 (seletor de páginas + preview).
6. Portar CSS/tokens e as duas páginas A4; conferir impressão (print preview) e PDF via Playwright.
7. Testes de regressão com golden numbers, incluindo `deductHealth=false`, override e reset.
8. Documentar no módulo: rótulos esperados por relatório e o contrato do bundle.

---

## Anexo A — textos exatos da UI

- Título da página: `Lagoa Café — Conciliação de resultados`
- Steps: `Importar` / `Conciliar` / `Relatório`
- Sidebar: `Fluxo de trabalho`; itens `Importar relatórios`/`DRE e demonstrativo financeiro`, `Revisar divergências`/`Ajustes e explicações do mês`, `Exportar resultado`/`Relatório final em uma página A4`; `Arquivos do período`; `Nenhum arquivo importado.`; nota `Seus dados não saem do navegador.` + `Os arquivos são lidos localmente e não são enviados para servidores.`
- Import: `Nova conciliação`, `Dois relatórios. Um resultado confiável.`, `01 · BASE DO RELATÓRIO`, `02 · BASE DE COMPARAÇÃO`, `INDICADORES`, `COMPRAS`, `DOCUMENTOS`, `Importar todos os relatórios em JSON`, `Use o pacote produzido pelo seu outro app. O schema está disponível em Configurações.`, `Conferir discrepâncias`, `Formatos aceitos: .xlsx, .xls ou pacote .json · primeira planilha dos arquivos Excel.`
- Analysis: `Conciliação do período`, `Revisão das divergências`, `Resíduo após ajustes`, `Em revisão`, `AJUSTES DO MÊS`, `Explicações informadas`, `Zerar ajustes`, `BASE FINANCEIRA`, `Resultado do período`, `Visualizar relatório final`, `COMPARAÇÃO AUTOMÁTICA`, `Divergências encontradas`, `QUALIDADE DOS DADOS`, `Alertas e rastreabilidade`.
- Report: `Etapa final`, `Relatório pronto para exportar`, `Confira a prévia e use a impressão do navegador para salvar em PDF.`, `Páginas da exportação`, `Resultado e conciliação`, `Indicadores de vendas`, `Imprimir ou salvar PDF`.
- Diálogos: `Integração entre apps`, `Schema do JSON de relatórios`, `Copiar schema`, `Conciliação assistida`, `Revisão de fornecedores e notas`, `Concluir revisão`.

## Anexo B — mapa de rótulos (copiar para o código)

```python
# valores com sinal preservado (não passam por absolute())
CAMPOS_FINANCEIROS_SALDO = {
    "openingBalance": "Saldo inicial",
    "reportedNet": "Lucro/prejuízo",
    "reportedClosing": "Saldo final",
}
# categorias de despesa/receita (todas passam por absolute())
CAMPOS_FINANCEIROS_DESPESAS = {
    "available": "01.01 DISPONIVEIS",
    "cards": "01.02 CARTOES",
    "otherIncome": "01.98 OUTRAS ENTRADAS",
    "nonoperationalIncome": "01.99 ENOP - ENTRADAS NAO OPERACIONAIS",
    "health": "02.99.07 Plano de Saude",
    "investments": "02.99.03 Aplicacoes Financeiras",
    "loans": "02.99.05 Devolucao Emprestimos Mutuo / Socios",
    "dividends": "02.99.06 Dividendos de Socios",
    "otherNonoperational": "02.99.99 Outras Saidas Nao Operacionais",
    "taxes": "02.02 IMPOSTOS S/ VENDAS",
    "suppliers": "02.03 CUSTOS C/ MERCADORIAS",
    "personnel": "02.04 DESPESAS C/ PESSOAL",
    "occupancy": "02.05 DESPESAS C/ OCUPACAO",
    "administrative": "02.06 DESPESAS ADMINISTRATIVAS",
    "financial": "02.07 DESPESAS FINANCEIRAS",
    "operational": "02.08 DESPESAS OPERACIONAIS",
    "maintenance": "02.11 DESPESAS C/ MANUTENCOES",
    "replacements": "02.12 REPOSICOES",
}
CAMPOS_DRE = {
    "revenue": "(+) RECEITA BRUTA",
    "cv": "(-) CV",
    "fees": "(-) DESPESAS OPERACIONAIS - VENDAS",
    "operatingResult": "(=) LUCRO OU PREJUIZO LIQUIDO",
    "finalResult": "(=) RESULTADO OPERACIONAL",
}
```
