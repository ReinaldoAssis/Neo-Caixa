// Estado global da tarefa financeira em segundo plano. Fica fora dos
// componentes para sobreviver à troca de tela e alimentar footer/toast em
// qualquer rota.

export interface TarefaFinanceira {
  id: string;
  tipo: string;
  titulo: string;
  descricao: string;
  caixa_id: string;
  status: "rodando" | "concluida" | "erro" | string;
  iniciada_em: string;
  concluida_em: string;
  total: number;
  sucessos: number;
  falhas: number;
  erro: string;
  detalhe: string;
  decorrido_segundos?: number;
}

export interface AvisoTarefa {
  id: string;
  tipo: "sucesso" | "falha";
  mensagem: string;
  detalhe: string;
}

let _ativa = $state<TarefaFinanceira | null>(null);
let _aviso = $state<AvisoTarefa | null>(null);
let _inicializado = false;
let _polling = false;
let _idAtivoAnterior: string | null = null;
let _timer: ReturnType<typeof setTimeout> | null = null;
let _avisoTimer: ReturnType<typeof setTimeout> | null = null;

export function getTarefaAtiva(): TarefaFinanceira | null {
  return _ativa;
}

export function getAvisoTarefa(): AvisoTarefa | null {
  return _aviso;
}

export function fecharAvisoTarefa() {
  if (_avisoTimer) {
    clearTimeout(_avisoTimer);
    _avisoTimer = null;
  }
  _aviso = null;
}

function agendarPolling(atraso = 1500) {
  if (_timer) clearTimeout(_timer);
  _timer = setTimeout(() => {
    _timer = null;
    void consultarTarefas();
  }, atraso);
}

function anunciarConclusao(tarefa: TarefaFinanceira) {
  const falhou = tarefa.status === "erro" || Number(tarefa.falhas || 0) > 0;
  let mensagem: string;
  if (tarefa.status === "erro") {
    mensagem = "Falha ao lançar as notas do caixa.";
  } else if (Number(tarefa.falhas || 0) > 0) {
    mensagem =
      `${tarefa.sucessos || 0} lançamento(s) concluído(s), ` +
      `${tarefa.falhas} falha(s).`;
  } else {
    mensagem = `${tarefa.sucessos || tarefa.total || 0} lançamento(s) concluído(s).`;
  }

  if (_avisoTimer) {
    clearTimeout(_avisoTimer);
    _avisoTimer = null;
  }
  _aviso = {
    id: tarefa.id,
    tipo: falhou ? "falha" : "sucesso",
    mensagem,
    detalhe: tarefa.erro || tarefa.detalhe || "",
  };
  if (!falhou) {
    _avisoTimer = setTimeout(() => {
      _aviso = null;
      _avisoTimer = null;
    }, 5000);
  }
}

async function consultarTarefas() {
  if (_polling) return;
  _polling = true;
  try {
    const res = await fetch("/api/conciliador/tarefas");
    if (!res.ok) return;
    const data = await res.json();
    const ativa: TarefaFinanceira | null = data.ativa || null;
    const ultima: TarefaFinanceira | null = data.ultima || null;
    const anterior = _idAtivoAnterior;

    if (anterior && ultima?.id === anterior && anterior !== ativa?.id) {
      _idAtivoAnterior = null;
      anunciarConclusao(ultima);
    }

    if (ativa) {
      _ativa = ativa;
      _idAtivoAnterior = ativa.id;
    } else {
      _ativa = null;
      _idAtivoAnterior = null;
    }
  } catch {
    // Próximo poll tenta de novo; o footer continua mostrando o estado atual.
  } finally {
    _polling = false;
    if (_ativa) agendarPolling();
  }
}

export function iniciarMonitorTarefas() {
  if (_inicializado) return;
  _inicializado = true;
  void consultarTarefas();
}

export async function iniciarTarefaFinanceira(
  caixaId: string,
  chaves: string[],
  forcar = false,
): Promise<TarefaFinanceira> {
  const res = await fetch("/api/conciliador/financeiro/lancar-tarefa", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ caixa_id: caixaId, chaves, forcar }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || "Erro ao iniciar o lançamento.");
  }
  const tarefa = data as TarefaFinanceira;
  _ativa = tarefa;
  _idAtivoAnterior = tarefa.id;
  agendarPolling(250);
  return tarefa;
}
