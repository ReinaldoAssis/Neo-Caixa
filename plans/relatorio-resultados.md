# Relatório de resultados + ícone do app

Data: 2026-12-11 · Branch: `master` (após `3db3325`)

## Pedido

1. Ícone do app = ícone da interface (N branco em fundo azul).
2. Nova ferramenta baseada no protótipo `Downloads/app-relatorio` (Lagoa Café),
   com os relatórios de entrada baixados automaticamente do Cloudfy.

## 1. Ícone

- `app/assets/icon.ico` (16–256 px), `app/assets/icon.png` (512), `app/frontend/public/favicon.svg`.
- Gerado com Carlito Bold, fundo `#2563eb` (o `--color-primary` da UI) e "N" branco.
- `helena.spec`: `icon=` no EXE (Windows) e o `.ico` nos `datas`.
- macOS (`.icns`) ainda não gerado — o `BUNDLE` segue com `icon=None`.

## 2. Investigação do Cloudfy (o que mudou de abordagem)

O caminho de UI/export mostrou-se instável (menus hover, grids paginadas). A
descoberta que resolveu: o Cloudfy usa **uma API JSON única**
(`https://api.cloudfy.net.br/QueryApi`) com o token do `localStorage["Token"]`:

| Fonte | Query | Parâmetros |
|---|---|---|
| DRE | `site/H02SF0201O/PFI0201035_EXEC` | `ENT_IT_REGIME=30`, `ENT_IT_PERIOD=30`, `ENT_IT_CMV=1`, `ENT_IT_CUSTO=1`, `ENT_IT_TPREL=1`, `ENT_IT_SITUAC=10`, `ENT_DT_INI/FIM` (`AAAAMMDD`) |
| Demonstrativo | `site/H02SF0201M/PFI0201029_EXEC` | idem sem CMV/CUSTO/TPREL |
| Extrato | `site/H02SF0201E/PFI0201004_EXEC` | `ENT_IT_TPDATA=10`, `ENT_IT_TPMOVTO=10`, `ENT_VC_GUID=<uuid>`, datas |
| Notas | `site/H02SF0130A/QueryGetCompras` | `DtIni`, `DtFim`, `ENT_IT_TPCP="3"` |
| Vendas | modal `com-report` (`H02SF0104A`) | datas no `scope.RS` (inteiro `AAAAMMDD`) + Excel(XLS) |
| Vendas por cliente | modal `com-report` (`H02SF0104Y`) | idem; `Cód` + `Total de vendas` por cliente |

- Colunas mensais do DRE/demonstrativo são **sequenciais** (`fi030_vl_m01` = 1º mês
  do período), não o número do mês — somar `m01..mNN`.
- DRE segue a instrução do usuário: **Previsto** (`ENT_IT_TPREL=1`).
- Demonstrativo em **Regime de competência** (`ENT_IT_REGIME=30`).

## 3. Implementação

- `app/modules/conciliador/relatorio/`
  - `parsers.py` — port fiel do protótipo (normalize/numeric/parse_matrix,
    `extract_financial`, `extract_dre`, validação de layout).
  - `metrics.py` — cálculos, vendas, compras sem nota (casamento híbrido: documento
    normalizado → nota única de mesmo valor em até 45 dias → pendente → sugerida sem
    nota; reserva 1:1 e notas já vinculadas fora da comparação), alertas.
  - `cloudfy.py` — download das 5 fontes (API + modal de vendas).
  - `service.py` — montagem do documento, análise, ajustes, ações de compra,
    persistência por período (TinyDB `relatorios`).
  - `report_html.py` — 2 páginas A4 com CSS do protótipo (fonts Carlito/Caladea e
    logo embutidos em base64).
  - `pdf.py` — HTML→PDF via Playwright (`prefer_css_page_size`, `print_background`).
  - `api.py` — `/api/conciliador/relatorio` (`importar`, `atual`, `ajustes`,
    `compras/{id}`, `documento.html`, `documento.pdf`).
- Sessão: `SESSAO.relatorios(...)` reusa o browser/login do conciliador.
- Front: `Relatorio.svelte` na tela de Ferramentas (período mês ou personalizado,
  cards das fontes, resíduo/pill, ajustes, pontos de conferência, compras e preview
  do A4 em iframe + botão de PDF).

## 4. Verificação

- Download real (headless, nov/2026): **5 fontes em ~13 s**, zero erros
  (DRE 22 linhas, demonstrativo 50, extrato 261 com 173 fornecedores, notas 153,
  vendas 7.406 registros).
- Números: vendas 305.950,75 · 28.577 itens · 30 dias · 20 grupos · 729 produtos ·
  diferença vs DRE 25,98; compras 72 vinculadas / 2 sugeridas / 0 pendentes /
  99 sugeridas sem nota (R$ 101.813,12, não somadas).
- Relatório: 2 páginas A4 confirmadas no PDF (Chromium), altura da página em
  294 mm para não gerar página fantasma.
- `pytest -q`: **143 passed** (novos: parsers, métricas, formatação, documento,
  queries/colunas do Cloudfy).
- `npm run build`: ok; svelte-check mantém os 4 erros de tipo pré-existentes.

## 4.1 Consumo interno automático (sócios)

- Fonte: `Vendas por cliente` (Sintético) — colunas `Cód`, `Nome do cliente`, `Total de vendas`.
- Config nova `relatorio_socios`: lista `{codigo, nome}` (nome só display, busca por código),
  editável na própria ferramenta (`GET/POST /relatorio/socios`).
- `metrics.partner_consumption` soma o total dos clientes cujo `Cód` está na lista.
- Cálculo usa o automático quando há clientes + sócios configurados; o **campo exibe o
  valor efetivo** (automático ou override) e digitar nele cria o override
  (`consumptionOverride`), com botão "usar automático".
- Nov/2026 com os cinco "ASSIS" (73, 75, 76, 77, 81): **R$ 5.412,48**
  (o protótipo usava 5.412,00 fixo).

## 4.2 Revisão de compras

- Status possíveis: `matched` (documento), `suggested` (nota única de mesmo valor em
  45 dias, reservada 1:1), `pending` (documento ambíguo ou várias notas candidatas),
  `suggested_without` (nenhuma nota não vinculada com o mesmo valor), `without`,
  `ignored`.
- Filtros: pendentes, sugeridas, sugeridas sem nota, sem nota, ignoradas, vinculadas,
  todas; a linha de sugerida mostra a nota candidata (data, fornecedor, valor).
- O total automático de "compras sem nota" soma **só as confirmadas** (`without`);
  as sugeridas sem nota aparecem como contagem/valor informativo no campo.
- Ação **Restaurar** devolve o status calculado (sugerida, pendente ou sugerida sem
  nota).

## 5. Diferenças/limitações conhecidas

- A API devolve `Outras entradas` (01.98) de nov/2026 com R$ 25,96, contra
  R$ 86,30 no XLSX exportado antes → resultado ajustado 42.608,16 (API) vs
  42.668,50 (arquivo). A ferramenta usa a fonte viva do Cloudfy.
- Revisão de compras: ações Vincular/Sem nota/Ignorar/Restaurar (sem escolher entre
  múltiplas notas candidatas por linha).
- Respostas: plano de saúde **não** é valor fixo — vem da conta `02.99.07 Plano de Saude`
  do demonstrativo (nov/2026: R$ 10.059,79); o checkbox só decide se deduz do resultado.
- Sem seleção de páginas do relatório (sempre resultado + vendas quando existir).
- macOS sem ícone `.icns`.

## 6. Fora de escopo

Edição de textos do relatório, comparação entre períodos, exportação em Excel do
resumo, revisão completa de notas com múltiplos candidatos.
