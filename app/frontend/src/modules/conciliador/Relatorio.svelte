<script lang="ts">
  import { onMount } from "svelte";
  import {
    AlertTriangle,
    ArrowLeft,
    CheckCircle2,
    Download,
    FileSpreadsheet,
    Loader2,
    RefreshCw,
  } from "lucide-svelte";

  interface Props {
    onVoltar: () => void;
  }

  let { onVoltar }: Props = $props();

  interface Compra {
    id: number;
    date: string;
    description: string;
    document: string;
    amount: number;
    status: string;
    suggestion: number | null;
    suggestionNote?: { date: string; supplier: string; amount: number; document: string } | null;
  }

  interface Analise {
    vazio?: boolean;
    key?: string;
    period?: string;
    dataIni?: string;
    dataFim?: string;
    financial?: Record<string, number>;
    dre?: Record<string, number>;
    calculations?: Record<string, number | boolean>;
    residuals?: { revenue: number; supplier: number; global: number };
    status?: { label: string; tone: string };
    sales?: any;
    purchases?: Compra[];
    purchaseSummary?: Record<string, number>;
    supplierExtractTotal?: number;
    adjustments?: {
      consumption: number;
      consumptionOverride: boolean;
      uninvoiced: number;
      uninvoicedOverride: boolean;
      deductHealth: boolean;
    };
    quality?: { level: string; title: string; text: string }[];
    fontes?: Record<string, { fileName: string; linhas: number }>;
    erros?: Record<string, string>;
    periodos?: { key: string; period: string }[];
    socios?: { codigo: string; nome: string }[];
    partnerConsumption?: number;
    hasConsumptionSources?: boolean;
    hasPurchaseSources?: boolean;
    suggestedWithoutTotal?: number;
  }

  const MONEY = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
  const money = (v: number | undefined) => MONEY.format(Number(v || 0));
  const pct = (v: number | undefined) =>
    `${(Number(v || 0)).toLocaleString("pt-BR", { maximumFractionDigits: 1 })}%`;

  function mesAnterior(): string {
    const hoje = new Date();
    const d = new Date(hoje.getFullYear(), hoje.getMonth() - 1, 1);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
  }

  let periodo = $state(mesAnterior());
  let custom = $state(false);
  let dataIni = $state("");
  let dataFim = $state("");
  let analise = $state<Analise | null>(null);
  let loading = $state(true);
  let importando = $state(false);
  let salvando = $state(false);
  let erro = $state("");
  let previewKey = $state(0);

  onMount(carregar);

  async function carregar() {
    loading = true;
    try {
      const res = await fetch("/api/conciliador/relatorio");
      const corpo = await res.json();
      analise = corpo;
      socios = corpo?.socios || [];
      if (corpo?.dataIni) {
        dataIni = corpo.dataIni;
        dataFim = corpo.dataFim;
      }
    } catch {
      erro = "Erro de conexao ao carregar o relatorio.";
    } finally {
      loading = false;
    }
  }

  async function importar() {
    importando = true;
    erro = "";
    try {
      const payload = custom
        ? { data_ini: dataIni, data_fim: dataFim }
        : { periodo };
      const res = await fetch("/api/conciliador/relatorio/importar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const corpo = await res.json().catch(() => ({}));
      if (!res.ok) {
        erro = corpo.detail || "Erro ao baixar os relatorios do Cloudfy.";
        return;
      }
      analise = corpo;
      socios = corpo?.socios || socios;
      previewKey = Date.now();
    } catch {
      erro = "Erro de conexao ao baixar do Cloudfy.";
    } finally {
      importando = false;
    }
  }

  async function ajustar(patch: Record<string, unknown>) {
    if (!analise?.key) return;
    salvando = true;
    try {
      const res = await fetch("/api/conciliador/relatorio/ajustes", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ key: analise.key, ...patch }),
      });
      const corpo = await res.json().catch(() => ({}));
      if (res.ok) {
        analise = { ...corpo, periodos: analise.periodos };
        previewKey = Date.now();
      } else {
        erro = corpo.detail || "Erro ao salvar os ajustes.";
      }
    } catch {
      erro = "Erro de conexao ao salvar os ajustes.";
    } finally {
      salvando = false;
    }
  }

  async function acaoCompra(id: number, action: string) {
    if (!analise?.key) return;
    try {
      const res = await fetch(`/api/conciliador/relatorio/compras/${id}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ key: analise.key, action }),
      });
      const corpo = await res.json().catch(() => ({}));
      if (res.ok) {
        analise = { ...corpo, periodos: analise.periodos };
        previewKey = Date.now();
      } else {
        erro = corpo.detail || "Erro ao atualizar o lancamento.";
      }
    } catch {
      erro = "Erro de conexao ao atualizar o lancamento.";
    }
  }

  async function salvarSocios(lista: { codigo: string; nome: string }[]) {
    salvandoSocios = true;
    try {
      const res = await fetch("/api/conciliador/relatorio/socios", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ socios: lista, key: analise?.key }),
      });
      const corpo = await res.json().catch(() => ({}));
      if (!res.ok) {
        erro = corpo.detail || "Erro ao salvar os sócios.";
        return;
      }
      socios = corpo.socios || lista;
      if (!corpo.vazio) {
        analise = { ...corpo, periodos: analise?.periodos };
        previewKey = Date.now();
      }
    } catch {
      erro = "Erro de conexao ao salvar os sócios.";
    } finally {
      salvandoSocios = false;
    }
  }

  function adicionarSocio() {
    const codigo = novoCodigo.trim();
    if (!codigo) return;
    const nome = novoNome.trim() || `Cliente ${codigo}`;
    const lista = [...socios.filter((s) => s.codigo !== codigo), { codigo, nome }];
    novoCodigo = "";
    novoNome = "";
    salvarSocios(lista);
  }

  function removerSocio(codigo: string) {
    salvarSocios(socios.filter((s) => s.codigo !== codigo));
  }

  function exportarPdf() {
    if (!analise?.key) return;
    window.open(
      `/api/conciliador/relatorio/documento.pdf?periodo=${encodeURIComponent(analise.key)}`,
      "_blank",
    );
  }

  const fontes = [
    { kind: "financial", label: "Demonstrativo financeiro", obrigatoria: true },
    { kind: "dre", label: "DRE gerencial", obrigatoria: true },
    { kind: "sales", label: "Relatório de vendas", obrigatoria: false },
    { kind: "transactions", label: "Extrato financeiro", obrigatoria: false },
    { kind: "invoices", label: "Notas de entrada", obrigatoria: false },
    { kind: "clients", label: "Vendas por cliente", obrigatoria: false },
  ];

  type FiltroCompras =
    | "pendentes"
    | "sugeridas"
    | "sugeridas_sem_nota"
    | "sem_nota"
    | "ignoradas"
    | "vinculadas"
    | "todas";
  let filtroCompras = $state<FiltroCompras>("pendentes");
  let socios = $state<{ codigo: string; nome: string }[]>([]);
  let salvandoSocios = $state(false);
  let novoCodigo = $state("");
  let novoNome = $state("");

  let comprasFiltradas = $derived.by(() => {
    const lista = analise?.purchases || [];
    if (filtroCompras === "todas") return lista;
    if (filtroCompras === "pendentes") return lista.filter((c) => c.status === "pending");
    if (filtroCompras === "sugeridas") return lista.filter((c) => c.status === "suggested");
    if (filtroCompras === "sugeridas_sem_nota")
      return lista.filter((c) => c.status === "suggested_without");
    if (filtroCompras === "sem_nota") return lista.filter((c) => c.status === "without");
    if (filtroCompras === "ignoradas") return lista.filter((c) => c.status === "ignored");
    return lista.filter((c) => c.status === "matched");
  });

  const rotuloStatus: Record<string, string> = {
    pending: "pendente",
    suggested: "sugerida (nota)",
    suggested_without: "sugerida sem nota",
    matched: "vinculada",
    without: "sem nota",
    ignored: "ignorada",
  };

  let pendentes = $derived(
    (analise?.purchases || []).filter((c) => c.status === "pending" || c.status === "suggested"),
  );
</script>

<div class="flex h-full flex-col overflow-hidden">
  <div class="flex flex-wrap items-center gap-3 border-b px-4 py-3">
    <button
      onclick={onVoltar}
      class="inline-flex h-8 w-8 items-center justify-center rounded-md border hover:bg-accent"
      title="Voltar"
    >
      <ArrowLeft class="h-4 w-4" />
    </button>
    <h1 class="text-lg font-bold">Relatório de resultados</h1>

    <label class="ml-4 flex items-center gap-2 text-xs text-muted-foreground">
      <input type="checkbox" bind:checked={custom} /> período personalizado
    </label>
    {#if custom}
      <input type="date" bind:value={dataIni} class="rounded-md border bg-background px-2 py-1 text-sm" />
      <span class="text-sm text-muted-foreground">até</span>
      <input type="date" bind:value={dataFim} class="rounded-md border bg-background px-2 py-1 text-sm" />
    {:else}
      <input type="month" bind:value={periodo} class="rounded-md border bg-background px-2 py-1 text-sm" />
    {/if}

    <button
      onclick={importar}
      disabled={importando}
      class="inline-flex h-8 items-center gap-1.5 rounded-md bg-primary px-3 text-sm text-primary-foreground hover:bg-primary/90 disabled:opacity-50"
      title="Baixar os relatórios do Cloudfy"
    >
      {#if importando}
        <Loader2 class="h-4 w-4 animate-spin" /> Buscando...
      {:else}
        <RefreshCw class="h-4 w-4" /> Puxar do Cloudfy
      {/if}
    </button>

    {#if analise?.key}
      <button
        onclick={exportarPdf}
        class="inline-flex h-8 items-center gap-1.5 rounded-md border px-3 text-sm hover:bg-accent"
      >
        <Download class="h-4 w-4" /> Exportar PDF
      </button>
    {/if}
    {#if salvando}<span class="text-xs text-muted-foreground">salvando...</span>{/if}
  </div>

  {#if erro}
    <div class="border-b bg-red-50 px-4 py-2 text-sm text-red-700">{erro}</div>
  {/if}

  <div class="flex-1 overflow-auto p-4">
    {#if loading}
      <div class="flex h-40 items-center justify-center gap-2 text-muted-foreground">
        <Loader2 class="h-5 w-5 animate-spin" /> Carregando...
      </div>
    {:else if !analise || analise.vazio}
      <div class="flex h-40 flex-col items-center justify-center gap-2 text-muted-foreground">
        <p>Nenhum período importado ainda.</p>
        <p class="text-xs">Escolha o mês e clique em "Puxar do Cloudfy".</p>
      </div>
    {:else}
      <!-- fontes -->
      <div class="mb-4 grid gap-2 sm:grid-cols-5">
        {#each fontes as fonte}
          {@const info = analise.fontes?.[fonte.kind]}
          <div class="rounded-md border p-2 text-xs">
            <p class="font-medium">{fonte.label}</p>
            {#if info}
              <p class="text-green-700">{info.linhas} linhas</p>
            {:else}
              <p class="text-amber-600">{fonte.obrigatoria ? "falhou" : "não baixado"}</p>
            {/if}
            {#if analise.erros?.[fonte.kind]}
              <p class="mt-1 text-[10px] text-red-600">{analise.erros[fonte.kind].slice(0, 90)}</p>
            {/if}
          </div>
        {/each}
      </div>

      <!-- status -->
      <div class="mb-4 flex flex-wrap items-center gap-4 rounded-md bg-primary px-4 py-3 text-primary-foreground">
        <div>
          <p class="text-[10px] uppercase tracking-wider opacity-80">Resíduo após ajustes</p>
          <p class="text-2xl font-bold">{money(Math.abs(analise.residuals?.global || 0))}</p>
        </div>
        <span class="rounded bg-white/15 px-2 py-1 text-xs">{analise.status?.label}</span>
        <span class="ml-auto text-sm">{analise.period}</span>
      </div>

      <div class="grid gap-4 lg:grid-cols-[1fr_1.1fr]">
        <!-- ajustes -->
        <section class="rounded-md border p-4">
          <h2 class="mb-3 text-sm font-semibold">Ajustes do mês</h2>
          <label class="mb-3 block text-xs text-muted-foreground">
            Consumo interno dos sócios
            <input
              type="number"
              min="0"
              step="0.01"
              value={(analise.calculations?.consumption as number) ?? 0}
              onchange={(e) => ajustar({ consumption: Number(e.currentTarget.value) })}
              class="mt-1 w-full rounded-md border bg-background px-2 py-1 text-sm text-foreground"
            />
            <span class="mt-1 block text-[10px]">
              {#if analise.adjustments?.consumptionOverride}
                Valor manual ·
                <button class="underline" onclick={() => ajustar({ consumptionOverride: false })}>usar automático</button>
              {:else if analise.hasConsumptionSources && socios.length}
                Puxado automaticamente dos sócios ({socios.length} cliente(s)).
              {:else if !analise.hasConsumptionSources}
                Vendas por cliente não importadas — valor manual.
              {:else}
                Nenhum sócio configurado — adicione abaixo.
              {/if}
            </span>
          </label>
          <label class="mb-3 block text-xs text-muted-foreground">
            Compras sem nota identificadas
            <input
              type="number"
              min="0"
              step="0.01"
              value={(analise.calculations?.uninvoiced as number) ?? 0}
              onchange={(e) => ajustar({ uninvoiced: Number(e.currentTarget.value) })}
              class="mt-1 w-full rounded-md border bg-background px-2 py-1 text-sm text-foreground"
            />
            <span class="mt-1 block text-[10px]">
              {#if analise.adjustments?.uninvoicedOverride}
                Valor manual ·
                <button class="underline" onclick={() => ajustar({ uninvoicedOverride: false })}>usar automático</button>
              {:else if analise.hasPurchaseSources}
                Soma de {analise.purchaseSummary?.without || 0} confirmada(s) como sem nota ·
                {analise.purchaseSummary?.suggested_without || 0} sugerida(s) sem nota
                ({money(analise.suggestedWithoutTotal)}) aguardando confirmação.
              {:else}
                Extrato ou notas de entrada não importados — valor manual.
              {/if}
            </span>
          </label>
          <label class="flex items-center gap-2 text-xs">
            <input
              type="checkbox"
              checked={analise.adjustments?.deductHealth}
              onchange={(e) => ajustar({ deductHealth: e.currentTarget.checked })}
            />
            Deduzir plano de saúde dos sócios
          </label>

          <div class="mt-4 space-y-1 border-t pt-3 text-sm">
            <div class="flex justify-between"><span>Receita operacional</span><b>{money(analise.financial?.sales)}</b></div>
            <div class="flex justify-between"><span>Resultado operacional ajustado</span><b>{money(analise.financial?.adjustedOperatingResult)}</b></div>
            <div class="flex justify-between"><span>Plano de saúde deduzido</span><b>{analise.adjustments?.deductHealth ? money(analise.calculations?.healthDeduction as number) : "Não deduzido"}</b></div>
            <div class="flex justify-between border-t pt-2 text-base font-bold"><span>Resultado ajustado</span><b>{money(analise.calculations?.companyResult as number)}</b></div>
            <p class="text-xs text-muted-foreground">Margem ajustada {pct(analise.calculations?.margin as number)}</p>
          </div>
        </section>

        <!-- divergências -->
        <section class="rounded-md border p-4">
          <h2 class="mb-3 text-sm font-semibold">Pontos de conferência</h2>
          <table class="w-full text-sm">
            <thead class="text-left text-xs text-muted-foreground">
              <tr class="border-b">
                <th class="py-1">Ponto</th><th class="py-1 text-right">DRE</th>
                <th class="py-1 text-right">Financeiro</th><th class="py-1 text-right">Diferença</th>
                <th class="py-1 text-right">Após explicações</th>
              </tr>
            </thead>
            <tbody>
              <tr class="border-b">
                <td class="py-1">Receita</td>
                <td class="py-1 text-right">{money(analise.dre?.revenue)}</td>
                <td class="py-1 text-right">{money((analise.financial?.sales || 0) + (analise.financial?.otherIncome || 0))}</td>
                <td class="py-1 text-right">{money(Math.abs(analise.calculations?.revenueDifference as number))}</td>
                <td class="py-1 text-right">{money(Math.abs(analise.residuals?.revenue || 0))}</td>
              </tr>
              <tr class="border-b">
                <td class="py-1">Fornecedores / CV</td>
                <td class="py-1 text-right">{money(analise.dre?.cv)}</td>
                <td class="py-1 text-right">{money(analise.financial?.suppliers)}</td>
                <td class="py-1 text-right">{money(Math.abs(analise.calculations?.supplierDifference as number))}</td>
                <td class="py-1 text-right">{money(Math.abs(analise.residuals?.supplier || 0))}</td>
              </tr>
              <tr class="border-b">
                <td class="py-1">Taxas de vendas</td>
                <td class="py-1 text-right">{money(analise.dre?.fees)}</td>
                <td class="py-1 text-right text-xs">Não identificadas</td>
                <td class="py-1 text-right">{money(analise.dre?.fees)}</td>
                <td class="py-1 text-right text-xs">Consideradas na receita</td>
              </tr>
              <tr>
                <td class="py-1">Resultado final</td>
                <td class="py-1 text-right">{money(analise.dre?.finalResult)}</td>
                <td class="py-1 text-right">{money(analise.financial?.reportedNet)}</td>
                <td class="py-1 text-right">{money(Math.abs(analise.calculations?.finalDifference as number))}</td>
                <td class="py-1 text-right">{money(Math.abs(analise.residuals?.global || 0))}</td>
              </tr>
            </tbody>
          </table>

          {#if analise.quality?.length}
            <div class="mt-3 space-y-2">
              {#each analise.quality as alerta}
                <div class="flex gap-2 text-xs {alerta.level === 'warning' ? 'text-amber-700' : 'text-muted-foreground'}">
                  {#if alerta.level === "warning"}
                    <AlertTriangle class="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  {:else}
                    <CheckCircle2 class="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  {/if}
                  <span><b>{alerta.title}.</b> {alerta.text}</span>
                </div>
              {/each}
            </div>
          {/if}
        </section>
      </div>

      <!-- sócios -->
      <section class="mt-4 rounded-md border p-4">
        <div class="mb-2 flex flex-wrap items-center gap-3">
          <h2 class="text-sm font-semibold">Sócios · consumo interno</h2>
          <span class="text-xs text-muted-foreground">
            Soma de "Total de vendas" dos clientes abaixo (identificados pelo código).
          </span>
          {#if salvandoSocios}<span class="text-xs text-muted-foreground">salvando...</span>{/if}
        </div>
        <div class="flex flex-wrap items-end gap-2">
          <label class="text-xs text-muted-foreground">Código
            <input bind:value={novoCodigo} placeholder="73" class="mt-1 w-20 rounded-md border bg-background px-2 py-1 text-sm text-foreground" />
          </label>
          <label class="text-xs text-muted-foreground">Nome (display)
            <input bind:value={novoNome} placeholder="RONY ASSIS" class="mt-1 w-56 rounded-md border bg-background px-2 py-1 text-sm text-foreground" />
          </label>
          <button class="h-8 rounded-md bg-primary px-3 text-sm text-primary-foreground" onclick={adicionarSocio}>Adicionar</button>
        </div>
        {#if socios.length}
          <div class="mt-3 flex flex-wrap gap-2">
            {#each socios as socio}
              <span class="inline-flex items-center gap-2 rounded-md border px-2 py-1 text-xs">
                <b>{socio.codigo}</b> {socio.nome}
                <button class="text-red-600" title="Remover" onclick={() => removerSocio(socio.codigo)}>×</button>
              </span>
            {/each}
          </div>
        {/if}
      </section>

      <!-- compras -->
      {#if analise.purchases?.length}
        <section class="mt-4 rounded-md border p-4">
          <div class="mb-2 flex flex-wrap items-center gap-3">
            <FileSpreadsheet class="h-4 w-4 text-muted-foreground" />
            <h2 class="text-sm font-semibold">Compras sem nota</h2>
            <span class="text-xs text-muted-foreground">
              {analise.purchaseSummary?.matched || 0} vinculadas ·
              {analise.purchaseSummary?.suggested || 0} sugeridas ·
              {analise.purchaseSummary?.suggested_without || 0} sugeridas sem nota ·
              {analise.purchaseSummary?.pending || 0} pendentes ·
              {analise.purchaseSummary?.without || 0} sem nota ·
              {analise.purchaseSummary?.ignored || 0} ignoradas
            </span>
          </div>

          <div class="mb-2 flex flex-wrap gap-2 text-xs">
            {#each [["pendentes", "Pendentes"], ["sugeridas", "Sugeridas"], ["sugeridas_sem_nota", "Sugeridas sem nota"], ["sem_nota", "Sem nota"], ["ignoradas", "Ignoradas"], ["vinculadas", "Vinculadas"], ["todas", "Todas"]] as [valor, rotulo]}
              <button
                class="rounded-md border px-2 py-1"
                class:bg-primary={filtroCompras === valor}
                class:text-primary-foreground={filtroCompras === valor}
                onclick={() => (filtroCompras = valor as FiltroCompras)}
              >{rotulo}</button>
            {/each}
          </div>

          <div class="max-h-64 overflow-auto">
            <table class="w-full text-xs">
              <thead class="sticky top-0 bg-muted/60 text-left">
                <tr><th class="px-2 py-1">Data</th><th class="px-2 py-1">Descrição</th>
                  <th class="px-2 py-1">Documento</th><th class="px-2 py-1 text-right">Valor</th>
                  <th class="px-2 py-1">Status</th><th class="px-2 py-1">Ações</th></tr>
              </thead>
              <tbody>
                {#each comprasFiltradas.slice(0, 80) as compra}
                  <tr class="border-t">
                    <td class="px-2 py-1 whitespace-nowrap">{compra.date}</td>
                    <td class="px-2 py-1">{compra.description}
                      {#if compra.suggestionNote}
                        <span class="block text-[10px] text-muted-foreground">
                          nota {compra.suggestionNote.date} · {compra.suggestionNote.supplier} ·
                          {money(compra.suggestionNote.amount)}
                        </span>
                      {/if}
                    </td>
                    <td class="px-2 py-1 whitespace-nowrap">{compra.document}</td>
                    <td class="px-2 py-1 text-right whitespace-nowrap">{money(compra.amount)}</td>
                    <td class="px-2 py-1">{rotuloStatus[compra.status] || compra.status}</td>
                    <td class="px-2 py-1 whitespace-nowrap">
                      {#if compra.status === "suggested"}
                        <button class="mr-2 underline" onclick={() => acaoCompra(compra.id, "link")}>Vincular</button>
                      {/if}
                      {#if compra.status === "pending" || compra.status === "suggested" || compra.status === "suggested_without"}
                        <button class="mr-2 underline" onclick={() => acaoCompra(compra.id, "without")}>Sem nota</button>
                        <button class="underline" onclick={() => acaoCompra(compra.id, "ignored")}>Ignorar</button>
                      {:else}
                        <button class="underline" onclick={() => acaoCompra(compra.id, "restore")}>Restaurar</button>
                      {/if}
                    </td>
                  </tr>
                {/each}
                {#if comprasFiltradas.length === 0}
                  <tr><td class="px-2 py-2 text-muted-foreground" colspan="6">Nenhum lançamento neste filtro.</td></tr>
                {/if}
              </tbody>
            </table>
          </div>
          {#if comprasFiltradas.length > 80}
            <p class="mt-1 text-[10px] text-muted-foreground">mostrando 80 de {comprasFiltradas.length}</p>
          {/if}
        </section>
      {/if}

      <!-- preview -->
      <section class="mt-4 rounded-md border">
        <div class="flex items-center justify-between border-b px-4 py-2">
          <h2 class="text-sm font-semibold">Relatório final</h2>
          <span class="text-xs text-muted-foreground">2 páginas A4 · estilo Lagoa Café</span>
        </div>
        <iframe
          title="Relatório de resultado"
          class="h-[900px] w-full bg-muted"
          src={`/api/conciliador/relatorio/documento.html?periodo=${encodeURIComponent(analise.key || "")}&v=${previewKey}`}
        ></iframe>
      </section>
    {/if}
  </div>
</div>
