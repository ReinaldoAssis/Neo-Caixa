<script lang="ts">
  import { AlertTriangle, CheckCircle2, X } from "lucide-svelte";
  import { fecharAvisoTarefa, getAvisoTarefa } from "./tarefas.svelte";

  let aviso = $derived(getAvisoTarefa());
</script>

{#if aviso}
  <div
    class="toast-in fixed bottom-16 right-6 z-[80] w-[380px] max-w-[calc(100vw-2rem)] border bg-background p-3 shadow-xl"
    class:border-green-500={aviso.tipo === "sucesso"}
    class:border-red-500={aviso.tipo === "falha"}
    role={aviso.tipo === "falha" ? "alert" : "status"}
    aria-live={aviso.tipo === "falha" ? "assertive" : "polite"}
  >
    <div class="flex items-start gap-3">
      {#if aviso.tipo === "sucesso"}
        <CheckCircle2 class="mt-0.5 h-5 w-5 shrink-0 text-green-600" />
      {:else}
        <AlertTriangle class="mt-0.5 h-5 w-5 shrink-0 text-red-600" />
      {/if}
      <div class="min-w-0 flex-1">
        <p class="text-sm font-semibold">{aviso.mensagem}</p>
        {#if aviso.detalhe}
          <p
            class="mt-1 max-h-32 overflow-auto whitespace-pre-wrap break-words text-xs text-muted-foreground"
          >
            {aviso.detalhe}
          </p>
        {/if}
      </div>
      <button
        onclick={fecharAvisoTarefa}
        class="shrink-0 text-muted-foreground hover:text-foreground"
        aria-label="Fechar aviso"
      >
        <X class="h-4 w-4" />
      </button>
    </div>
  </div>
{/if}
