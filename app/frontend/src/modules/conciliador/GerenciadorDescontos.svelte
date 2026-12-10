<script lang="ts">
  import { onMount } from "svelte";
  import { ArrowLeft, Check, Loader2, RefreshCw, Search, Trash2 } from "lucide-svelte";

  interface Desconto {
    _id: string;
    tipo: string;
    motivo: string;
    data: string;
    caixa: string;
    cupom: string;
    qtde_itens: string;
    valor: number;
    valor_bruto?: number;
    valor_cupom?: number;
    promocao?: string;
    percentual?: number;
    cliente: string;
    forma_pagamento: string;
    conferido: boolean;
  }

  interface Props {
    onVoltar: () => void;
  }

  let { onVoltar }: Props = $props();

  let descontos = $state<Desconto[]>([]);
  let loading = $state(true);
  let syncing = $state(false);
  let mensagem = $state("");
  let erro = $state("");

  let apenasPrazo = $state(false);
  let limitePercentual = $state(10);
  let salvandoConfig = $state(false);

  let filtroDataIni = $state("");
  let filtroDataFim = $state("");
  let filtroCupom = $state("");
  let filtroCliente = $state("");
  let filtroMotivo = $state("");

  let menu = $state<{ x: number; y: number; d: Desconto } | null>(null);

  function abrirMenu(event: MouseEvent, d: Desconto) {
    event.preventDefault();
    menu = { x: event.clientX, y: event.clientY, d };
  }

  function fecharMenu() {
    menu = null;
  }

  async function excluir(d: Desconto) {
    fecharMenu();
    if (!confirm(`Excluir o cupom ${d.cupom} (${d.data})?`)) return;
    descontos = descontos.filter((item) => item._id !== d._id);
    try {
      const res = await fetch(
        `/api/conciliador/descontos/${encodeURIComponent(d._id)}`,
        { method: "DELETE" }
      );
      if (!res.ok) {
        await load();
      }
    } catch {
      await load();
    }
  }

  onMount(() => {
    load();
    loadConfig();
  });

  async function load() {
    loading = true;
    erro = "";
    try {
      const res = await fetch("/api/conciliador/descontos");
      if (res.ok) {
        descontos = await res.json();
      } else {
        erro = "Erro ao carregar descontos.";
      }
    } catch {
      erro = "Erro de conexao.";
    } finally {
      loading = false;
    }
  }

  async function loadConfig() {
    try {
      const res = await fetch("/api/conciliador/descontos/config");
      if (!res.ok) return;
      const cfg = await res.json();
      apenasPrazo = !!cfg.apenas_prazo;
      limitePercentual = Number(cfg.limite_percentual ?? 10);
    } catch {
      // config nao bloqueia a tela
    }
  }

  async function salvarConfig() {
    salvandoConfig = true;
    erro = "";
    try {
      const res = await fetch("/api/conciliador/descontos/config", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          descontos_apenas_prazo: apenasPrazo,
          descontos_limite_percentual: limitePercentual,
        }),
      });
      const corpo = await res.json().catch(() => ({}));
      if (!res.ok) {
        erro = corpo.detail || "Erro ao salvar a configuracao.";
        return;
      }
      apenasPrazo = !!corpo.apenas_prazo;
      limitePercentual = Number(corpo.limite_percentual ?? limitePercentual);
      mensagem = "Configuracao salva. Vale na proxima sincronizacao.";
    } catch {
      erro = "Erro de conexao ao salvar a configuracao.";
    } finally {
      salvandoConfig = false;
    }
  }

  async function sincronizar() {
    if (syncing) return;
    syncing = true;
    erro = "";
    mensagem = "";
    try {
      const res = await fetch("/api/conciliador/descontos/sync", { method: "POST" });
      const data = await res.json();
      if (!res.ok) {
        erro = data.detail || "Erro ao sincronizar com o Cloudfy.";
        return;
      }
      mensagem = `${data.baixados} cupom(ns) baixado(s) - ${data.inseridos} novo(s), ${data.ignorados} ja existente(s).`;
      await load();
    } catch {
      erro = "Erro de conexao.";
    } finally {
      syncing = false;
    }
  }

  async function toggle(d: Desconto) {
    const alvo = !d.conferido;
    descontos = descontos.map((item) =>
      item._id === d._id ? { ...item, conferido: alvo } : item
    );
    try {
      const res = await fetch(
        `/api/conciliador/descontos/${encodeURIComponent(d._id)}/conferido`,
        { method: "POST" }
      );
      if (!res.ok) {
        descontos = descontos.map((item) =>
          item._id === d._id ? { ...item, conferido: !alvo } : item
        );
      }
    } catch {
      descontos = descontos.map((item) =>
        item._id === d._id ? { ...item, conferido: !alvo } : item
      );
    }
  }

  function isoFromBr(br: string): string {
    const [d, m, y] = (br || "").split("/");
    if (!d || !m || !y) return "";
    return `${y}-${m.padStart(2, "0")}-${d.padStart(2, "0")}`;
  }

  let filtrados = $derived(
    descontos.filter((d) => {
      const iso = isoFromBr(d.data);
      if (filtroDataIni && iso && iso < filtroDataIni) return false;
      if (filtroDataFim && iso && iso > filtroDataFim) return false;
      if (filtroCupom && !d.cupom.includes(filtroCupom.trim())) return false;
      if (filtroCliente && !d.cliente.toLowerCase().includes(filtroCliente.trim().toLowerCase()))
        return false;
      if (filtroMotivo && !d.motivo.toLowerCase().includes(filtroMotivo.trim().toLowerCase()))
        return false;
      return true;
    })
  );

  let totalValor = $derived(filtrados.reduce((acc, d) => acc + (d.valor || 0), 0));
  let totalConferidos = $derived(filtrados.filter((d) => d.conferido).length);

  // Distribuicao por faixa de 5% sobre a lista filtrada; "Venda a prazo" fica
  // num grupo separado porque o desconto dela nao vem do percentual do cupom.
  let distribuicao = $derived.by(() => {
    const mapa = new Map<number, number>();
    let prazo = 0;
    for (const d of filtrados) {
      if ((d.forma_pagamento || "").toLowerCase().includes("venda a prazo")) {
        prazo += 1;
        continue;
      }
      const faixa = Math.floor((d.percentual || 0) / 5) * 5;
      mapa.set(faixa, (mapa.get(faixa) || 0) + 1);
    }
    return {
      prazo,
      faixas: [...mapa.entries()].sort((a, b) => a[0] - b[0]),
    };
  });

  function formatMoney(value: number): string {
    const formatted = (value || 0).toFixed(2).replace(".", ",");
    return `R$ ${formatted.replace(/\B(?=(\d{3})+(?!\d))/g, ".")}`;
  }

  function limparFiltros() {
    filtroDataIni = "";
    filtroDataFim = "";
    filtroCupom = "";
    filtroCliente = "";
    filtroMotivo = "";
  }
</script>

<svelte:window
  onclick={fecharMenu}
  onkeydown={(e) => { if (e.key === "Escape") fecharMenu(); }}
/>

<div class="flex h-full flex-col overflow-hidden">
  <div class="flex items-center gap-3 border-b px-4 py-3">
    <button
      onclick={onVoltar}
      class="inline-flex h-8 w-8 items-center justify-center rounded-md border hover:bg-accent"
      title="Voltar"
    >
      <ArrowLeft class="h-4 w-4" />
    </button>
    <h1 class="text-lg font-bold">Gerenciador de Descontos</h1>
    <button
      onclick={sincronizar}
      disabled={syncing}
      class="ml-auto inline-flex h-8 items-center gap-1.5 rounded-md bg-primary px-3 text-sm text-primary-foreground hover:bg-primary/90 disabled:opacity-50"
      title="Puxar novos descontos do Cloudfy"
    >
      {#if syncing}
        <Loader2 class="h-4 w-4 animate-spin" />
        Buscando...
      {:else}
        <RefreshCw class="h-4 w-4" />
        Atualizar
      {/if}
    </button>
  </div>

  <div class="flex flex-wrap items-center gap-4 border-b bg-muted/30 px-4 py-2 text-xs text-muted-foreground">
    <label class="flex items-center gap-2">
      <input
        type="checkbox"
        bind:checked={apenasPrazo}
        onchange={salvarConfig}
        disabled={salvandoConfig}
      />
      Considerar apenas notas a prazo
    </label>
    <label class="flex items-center gap-1.5">
      Limite de desconto
      <input
        type="number"
        min="0.01"
        max="100"
        step="0.5"
        bind:value={limitePercentual}
        onchange={salvarConfig}
        disabled={apenasPrazo || salvandoConfig}
        class="w-20 rounded-md border bg-background px-2 py-0.5 text-sm text-foreground disabled:opacity-50"
      />
      %
    </label>
    <span class="text-muted-foreground/80">
      {apenasPrazo
        ? "Ligado: so cupons de Venda a prazo."
        : `Desligado: Venda a prazo + descontos acima de ${limitePercentual}%.`}
    </span>
    <span class="ml-auto">Vale na proxima sincronizacao</span>
  </div>

  <div class="flex flex-wrap items-end gap-3 border-b px-4 py-3">
    <label class="flex flex-col gap-1 text-xs text-muted-foreground">
      Data inicial
      <input type="date" bind:value={filtroDataIni} class="rounded-md border bg-background px-2 py-1 text-sm text-foreground" />
    </label>
    <label class="flex flex-col gap-1 text-xs text-muted-foreground">
      Data final
      <input type="date" bind:value={filtroDataFim} class="rounded-md border bg-background px-2 py-1 text-sm text-foreground" />
    </label>
    <label class="flex flex-col gap-1 text-xs text-muted-foreground">
      Cupom
      <input type="text" bind:value={filtroCupom} placeholder="12345" class="w-28 rounded-md border bg-background px-2 py-1 text-sm text-foreground" />
    </label>
    <label class="flex flex-col gap-1 text-xs text-muted-foreground">
      Cliente
      <input type="text" bind:value={filtroCliente} placeholder="Nome" class="w-44 rounded-md border bg-background px-2 py-1 text-sm text-foreground" />
    </label>
    <label class="flex flex-col gap-1 text-xs text-muted-foreground">
      Motivo
      <input type="text" bind:value={filtroMotivo} placeholder="Desconto..." class="w-44 rounded-md border bg-background px-2 py-1 text-sm text-foreground" />
    </label>
    <button
      onclick={limparFiltros}
      class="inline-flex h-8 items-center gap-1.5 rounded-md border px-3 text-sm hover:bg-accent"
    >
      <Search class="h-3.5 w-3.5" />
      Limpar
    </button>
  </div>

  {#if erro}
    <div class="border-b bg-red-50 px-4 py-2 text-sm text-red-700">{erro}</div>
  {/if}
  {#if mensagem}
    <div class="border-b bg-green-50 px-4 py-2 text-sm text-green-700">{mensagem}</div>
  {/if}

  <div class="flex-1 overflow-auto">
    {#if loading}
      <div class="flex h-full items-center justify-center gap-2 text-muted-foreground">
        <Loader2 class="h-5 w-5 animate-spin" />
        Carregando descontos...
      </div>
    {:else if filtrados.length === 0}
      <div class="flex h-full flex-col items-center justify-center gap-2 text-muted-foreground">
        <p>
          {apenasPrazo
            ? "Nenhum cupom de venda a prazo encontrado."
            : `Nenhum cupom de venda a prazo ou com desconto acima de ${limitePercentual}% encontrado.`}
        </p>
        <p class="text-xs">Clique em "Atualizar" para puxar os dados do Cloudfy.</p>
      </div>
    {:else}
      <table class="w-full text-sm">
        <thead>
          <tr class="sticky top-0 border-b bg-muted/50 text-left">
            <th class="px-3 py-2">Tipo</th>
            <th class="px-3 py-2">Motivo</th>
            <th class="px-3 py-2">Data</th>
            <th class="px-3 py-2">Caixa</th>
            <th class="px-3 py-2">Cupom</th>
            <th class="px-3 py-2 text-right">Qtde. itens</th>
            <th class="px-3 py-2 text-right">Valor do cupom</th>
            <th class="px-3 py-2 text-right">Desconto R$</th>
            <th class="px-3 py-2 text-right">Desconto %</th>
            <th class="px-3 py-2">Cliente</th>
            <th class="px-3 py-2">Forma de pagamento</th>
            <th class="px-3 py-2 text-center">Conferido</th>
          </tr>
        </thead>
        <tbody>
          {#each filtrados as d}
            <tr
              class="cursor-pointer border-b hover:bg-accent/50"
              class:bg-green-50={d.conferido}
              onclick={() => toggle(d)}
              oncontextmenu={(e) => abrirMenu(e, d)}
            >
              <td class="px-3 py-2">{d.tipo}</td>
              <td class="px-3 py-2">{d.motivo}</td>
              <td class="px-3 py-2 whitespace-nowrap">{d.data}</td>
              <td class="px-3 py-2">{d.caixa}</td>
              <td class="px-3 py-2">{d.cupom}</td>
              <td class="px-3 py-2 text-right">{d.qtde_itens}</td>
              <td class="px-3 py-2 text-right whitespace-nowrap">
                {d.valor_cupom ? formatMoney(d.valor_cupom) : "-"}
              </td>
              <td class="px-3 py-2 text-right whitespace-nowrap">{formatMoney(d.valor)}</td>
              <td class="px-3 py-2 text-right whitespace-nowrap">
                {d.percentual ? `${d.percentual.toLocaleString("pt-BR", { maximumFractionDigits: 2 })}%` : "-"}
              </td>
              <td class="px-3 py-2">{d.cliente || "-"}</td>
              <td class="px-3 py-2">{d.forma_pagamento}</td>
              <td class="px-3 py-2 text-center">
                <span
                  class="inline-flex h-5 w-5 items-center justify-center rounded border"
                  class:bg-primary={d.conferido}
                  class:border-primary={d.conferido}
                  class:text-primary-foreground={d.conferido}
                >
                  {#if d.conferido}
                    <Check class="h-3.5 w-3.5" />
                  {/if}
                </span>
              </td>
            </tr>
          {/each}
        </tbody>
      </table>
    {/if}
  </div>

  <div class="flex flex-col gap-1 border-t px-4 py-2 text-sm text-muted-foreground">
    <div class="flex items-center gap-4">
      <span>{filtrados.length} cupom(ns)</span>
      <span>{totalConferidos} conferido(s)</span>
      <span class="ml-auto font-medium text-foreground">Desconto: {formatMoney(totalValor)}</span>
    </div>
    {#if filtrados.length}
      <div class="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
        <span class="font-medium">Por faixa:</span>
        {#if distribuicao.prazo}
          <span>Prazo (0%): {distribuicao.prazo}</span>
        {/if}
        {#each distribuicao.faixas as [inicio, qtd]}
          <span>{inicio}-{inicio + 5}%: {qtd}</span>
        {/each}
      </div>
    {/if}
  </div>
</div>

{#if menu}
  <div
    class="fixed z-50 min-w-40 rounded-md border bg-background py-1 shadow-lg"
    style="left: {menu.x}px; top: {menu.y}px;"
    onclick={(e) => e.stopPropagation()}
    role="menu"
  >
    <div class="border-b px-3 py-1.5 text-xs text-muted-foreground">
      Cupom {menu.d.cupom} - {menu.d.data}
    </div>
    <button
      type="button"
      class="flex w-full items-center gap-2 px-3 py-2 text-left text-sm text-red-600 hover:bg-red-50"
      onclick={() => excluir(menu.d)}
    >
      <Trash2 class="h-4 w-4" />
      Excluir
    </button>
  </div>
{/if}
