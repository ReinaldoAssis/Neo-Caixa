<script lang="ts">
  import { Loader2 } from "lucide-svelte";
  import { getTarefaAtiva } from "./tarefas.svelte";

  let tarefa = $derived(getTarefaAtiva());
</script>

{#if tarefa}
  <footer
    class="flex h-9 shrink-0 items-center gap-2 border-t bg-muted/50 px-4 text-xs text-muted-foreground"
    role="status"
    aria-live="polite"
  >
    <Loader2 class="h-3.5 w-3.5 animate-spin text-primary" />
    <span class="font-medium text-foreground">{tarefa.titulo}</span>
    {#if tarefa.descricao}
      <span>· {tarefa.descricao}</span>
    {/if}
    {#if tarefa.total > 0}
      <span class="ml-auto">{tarefa.total} lançamento(s)</span>
    {/if}
  </footer>
{/if}
