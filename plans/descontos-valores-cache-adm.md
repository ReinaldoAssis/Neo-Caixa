# Descontos com valor real + cache do extrato ADM

Data: 2026-12-10 · Branch: `master` (após `db7c9e2`)

## Pedido

1. Opção "Considerar apenas notas a prazo" (default OFF); desligada, puxar
   qualquer desconto acima de um limite configurável (default 10%). Indicador
   de cupons por faixa de desconto.
2. Conferência ADM: reaproveitar o extrato completo recém-puxado ao trocar para
   "selecionar itens", em vez de abrir o Cloudfy de novo. Janela de 40 s.

## Investigação (o relatório usado era o errado)

Baixei os 4 tipos de "Relatório de desconto" e o "Relatório de cupons de vendas"
(real, headless) e comparei com o cupom 41880:

| Fonte | Campo | Valor |
|---|---|---|
| Desconto → por cupom | `Valor` | 88,56 |
| Vendas → Analítico | Σ \|`Acrésc./desc.`\| | 88,56 |
| Vendas → Analítico | Σ `Preço × Qtde.` (bruto) | 151,20 |
| Vendas → Sintético | `Total Cupom` (líquido) | 62,64 |

- `Relatório de desconto.Valor` = **desconto em R$**, nunca o valor do cupom.
- Nenhum relatório de desconto traz percentual; o percentual real é
  `desconto / bruto`.
- Só o **Analítico** tem bruto por item (Sintético tem `Desc. cupom = 0` quando
  o desconto é por item, como nas promoções).
- Nos 117 cupons do período: desconto do relatório == soma dos ajustes em
  **117/117**.

## Decisões (alinhadas)

| Tema | Decisão |
|---|---|
| Fonte de valores | `Relatório de desconto` + `Cupons de vendas → Analítico`, junção por (data, cupom) |
| Toggle prazo | ON = só `Venda a prazo`; OFF = prazo + desconto acima do limite |
| Config | na tela do Gerenciador, persistida no banco (settings) |
| Colunas | Valor do cupom · Desconto R$ · Desconto % |
| Indicador | faixas de 5% sobre a lista filtrada + grupo `Prazo (0%)` |
| Cache ADM | memória, 1 slot por data, TTL 40 s, reusa em qualquer modo |
| Acréscimo no item | entra no líquido, não entra no desconto/% |

## Implementação

- `automacao.parse_descontos_xlsx`: devolve todas as linhas (sem filtrar).
- `automacao.parse_vendas_analitico_xlsx`: agrega bruto/líquido/desconto/
  promoção por (data, cupom).
- `automacao.enriquecer_descontos` + `filtrar_descontos` + `montar_descontos`.
- `automacao.baixar_relatorio_vendas`: abre "Cupons de vendas", escolhe
  `Analítico` e exporta; `_abrir_relatorio`/`_selecionar_opcao`/`_exportar_excel`
  ficaram genéricos (os dois relatórios usam o mesmo caminho).
- `config_posto`: `descontos_apenas_prazo` (False) e
  `descontos_limite_percentual` (10.0) + `normalizar_limite_desconto`.
- API: `GET/POST /api/conciliador/descontos/config`; sync usa as settings.
- `descontos.normalize_desconto` persiste `valor_bruto`, `valor_cupom`,
  `promocao`; upsert faz backfill desses campos sem tocar em `conferido`.
- `conferencia_cache`: `guardar`/`obter`/`limpar` com TTL 40 s.
- API da conferência: `extrato_reutilizado` + `extrato_idade_s` na resposta;
  reuso não chama a automação.
- UI: barra de config no Gerenciador, colunas novas, rodapé com faixas, aviso
  "extrato reaproveitado" na Conferência ADM.

## Verificação

- Sync real (headless): OFF = **39 de 117** mantidos; ON = **28** (só prazo).
  Cupom 41880: bruto 151,20 · desconto 88,56 · cupom 62,64 · **58,57%**.
- Faixas com OFF: `prazo 28 · 10-15% 2 · 15-20% 3 · 20-25% 6`.
- Cache ADM (stub da automação): pull 1 puxa; pull 2 (<40 s) reusa sem chamar
  Cloudfy; TTL 0 volta a puxar; outra data puxa.
- `pytest -q`: **130 passed** (novos: analítico, enriquecimento, filtros,
  backfill, cache, settings).
- `npm run build`: ok (svelte-check segue com os 4 erros de tipo pré-existentes
  em Importacao/Resultado/Gerenciador(menu)/App).

## Fora de escopo

Histórico/exportação do indicador, TTL configurável, botão "forçar atualização",
re-puxar apenas dias novos do Analítico.
