/** Regras puras das telas de configurações (PNL-004). Testadas em configuracoes.test.ts. */
import type { Esquemas } from "./api";
import { formatarCep } from "./cadastros";
import { valorParaApi, valorParaCampo } from "./catalogo";

export type ContaPagamento = Esquemas["PaymentAccountOut"];
export type ProvedorPagamento = Esquemas["ProviderOut"];
export type ContaFrete = Esquemas["ShippingAccountOut"];
export type ProvedorFrete = Esquemas["ShippingProviderOut"];
export type Entrega = Esquemas["DeliverySettingsOut"];
export type EntregaApi = Esquemas["DeliverySettingsUpdate"];
export type Faixa = Esquemas["DeliveryZoneOut"];
export type FaixaApi = Esquemas["DeliveryZoneIn"];
export type ServicoTransportadora = Esquemas["CarrierServiceOut"];
export type Mensagens = Esquemas["MessagingSettingsOut"];
export type Automacoes = Esquemas["AutomationSettingsOut"];
export type AutomacoesApi = Esquemas["AutomationSettingsUpdate"];
export type EventoAutomacao = Esquemas["AutomationEventOut"];
export type ConfigPedidos = Esquemas["OrderSettingsOut"];

const digitos = (s: string) => s.replace(/\D/g, "");

type Resultado<T> = { corpo: T } | { problema: string };

// ---------- conexões (Mercado Pago, Melhor Envio) ----------

/** Volta do site do provedor (`?mp=erro&motivo=…` ou `?frete=…`) → texto para a pessoa. */
const MOTIVOS: Record<string, string> = {
  autorizacao_negada: "A autorização foi cancelada no site do provedor. Tente de novo e toque em Autorizar.",
  estado_invalido: "O link de conexão venceu (vale 10 minutos e uma vez só). Comece de novo.",
  sessao_diferente: "A conexão foi aberta com outro usuário. Entre com a conta do dono e tente de novo.",
  sem_permissao: "Só o dono da empresa pode conectar contas.",
  codigo_invalido: "O provedor não confirmou a autorização. Tente de novo.",
  provedor_fora_do_ar: "O provedor não respondeu agora. Tente de novo em alguns minutos.",
  provedor_indisponivel: "Esse provedor ainda não está disponível na plataforma.",
};

export function retornoConexao(resultado: string | null, motivo: string | null): { ok: boolean; texto: string } | null {
  if (resultado === "conectado") return { ok: true, texto: "Conta conectada." };
  if (resultado === "erro") return { ok: false, texto: (motivo && MOTIVOS[motivo]) || "Não foi possível conectar. Tente de novo." };
  return null;
}

export const SITUACAO_CONTA: Record<ContaPagamento["status"], string> = {
  desconectada: "Não conectada",
  conectada: "Conectada",
  expirada: "Autorização vencida: conecte de novo",
};

// ---------- CEP ----------

/** CEP com 8 dígitos (com ou sem hífen) → "01310100"; inválido → null. */
export function cepParaApi(texto: string): string | null {
  const d = digitos(texto);
  return d.length === 8 ? d : null;
}

// ---------- formas de entrega ----------

export interface FormEntrega {
  retirada: boolean;
  retiradaInstrucoes: string;
  retiradaDias: string;
  propria: boolean;
  transportadora: boolean;
  servicos: string[];
  diasExtra: string;
  taxaExtra: string;
  freteGratis: boolean;
  freteMinimo: string;
  gratisPropria: boolean;
  gratisTransportadora: boolean;
  pacote: boolean;
  peso: string;
  altura: string;
  largura: string;
  comprimento: string;
}

export function entregaParaForm(e: Entrega): FormEntrega {
  const p = e.default_package;
  const minimo = e.free_shipping?.min_amount ?? null;
  const aplica = e.free_shipping?.applies_to ?? [];
  const taxa = e.carrier?.extra_fee ?? "0";
  return {
    retirada: Boolean(e.pickup?.enabled),
    retiradaInstrucoes: e.pickup?.instructions ?? "",
    retiradaDias: String(e.pickup?.ready_in_days ?? 0),
    propria: Boolean(e.local_delivery?.enabled),
    transportadora: Boolean(e.carrier?.enabled),
    servicos: [...(e.carrier?.services ?? [])],
    diasExtra: String(e.carrier?.extra_days ?? 0),
    taxaExtra: Number(taxa) ? valorParaCampo(taxa) : "",
    freteGratis: minimo !== null,
    freteMinimo: minimo !== null ? valorParaCampo(minimo) : "",
    gratisPropria: minimo === null ? true : aplica.includes("entrega_propria"),
    gratisTransportadora: minimo === null ? false : aplica.includes("transportadora"),
    pacote: p !== null && p !== undefined,
    peso: p ? String(p.weight_grams) : "",
    altura: p ? String(p.height_cm) : "",
    largura: p ? String(p.width_cm) : "",
    comprimento: p ? String(p.length_cm) : "",
  };
}

/** Inteiro entre min e max (texto da tela); fora disso → null. */
export function inteiroEntre(texto: string, min: number, max: number): number | null {
  if (!/^\d{1,6}$/.test(texto.trim())) return null;
  const n = Number(texto.trim());
  return n >= min && n <= max ? n : null;
}

export function formParaEntrega(f: FormEntrega): Resultado<EntregaApi> {
  if (!f.retirada && !f.propria && !f.transportadora) {
    return { problema: "Ligue pelo menos uma forma de entrega para a loja poder vender." };
  }
  const retiradaDias = inteiroEntre(f.retiradaDias || "0", 0, 30);
  if (retiradaDias === null) return { problema: "Retirada: dias até ficar pronto, de 0 a 30." };
  const diasExtra = inteiroEntre(f.diasExtra || "0", 0, 30);
  if (diasExtra === null) return { problema: "Transportadora: dias a mais de 0 a 30." };
  const taxaExtra = f.taxaExtra.trim() ? valorParaApi(f.taxaExtra) : "0.00";
  if (taxaExtra === null) return { problema: "Transportadora: acréscimo por envio inválido." };

  let freeShipping: EntregaApi["free_shipping"] = { min_amount: null, applies_to: [] };
  if (f.freteGratis) {
    const min = valorParaApi(f.freteMinimo);
    if (min === null) return { problema: "Frete grátis: informe o valor mínimo da compra." };
    const aplica: ("entrega_propria" | "transportadora")[] = [];
    if (f.gratisPropria) aplica.push("entrega_propria");
    if (f.gratisTransportadora) aplica.push("transportadora");
    if (!aplica.length) return { problema: "Frete grátis: escolha em qual entrega ele vale." };
    freeShipping = { min_amount: min, applies_to: aplica };
  }

  let pacote: EntregaApi["default_package"] = null;
  if (f.pacote) {
    const peso = inteiroEntre(f.peso, 1, 30000);
    const altura = inteiroEntre(f.altura, 1, 200);
    const largura = inteiroEntre(f.largura, 1, 200);
    const comprimento = inteiroEntre(f.comprimento, 1, 200);
    if (peso === null) return { problema: "Pacote padrão: peso em gramas, de 1 a 30000." };
    if (altura === null || largura === null || comprimento === null) return { problema: "Pacote padrão: medidas em cm, de 1 a 200." };
    pacote = { weight_grams: peso, height_cm: altura, width_cm: largura, length_cm: comprimento };
  }

  return {
    corpo: {
      pickup: { enabled: f.retirada, instructions: f.retiradaInstrucoes.trim() || null, ready_in_days: retiradaDias },
      local_delivery: { enabled: f.propria },
      carrier: { enabled: f.transportadora, services: f.servicos, extra_days: diasExtra, extra_fee: taxaExtra },
      free_shipping: freeShipping,
      default_package: pacote,
    },
  };
}

// ---------- faixas de CEP (entrega própria) ----------

export interface FormFaixa {
  nome: string;
  cepInicio: string;
  cepFim: string;
  taxa: string;
  diasMin: string;
  diasMax: string;
  ativa: boolean;
}

export const faixaVazia = (): FormFaixa => ({ nome: "", cepInicio: "", cepFim: "", taxa: "", diasMin: "0", diasMax: "1", ativa: true });

export const faixaParaForm = (z: Faixa): FormFaixa => ({
  nome: z.name,
  cepInicio: formatarCep(z.zip_start),
  cepFim: formatarCep(z.zip_end),
  taxa: valorParaCampo(z.fee),
  diasMin: String(z.days_min),
  diasMax: String(z.days_max),
  ativa: z.active,
});

export function formParaFaixa(f: FormFaixa): Resultado<FaixaApi> {
  if (!f.nome.trim()) return { problema: "Dê um nome à faixa (ex.: Centro)." };
  const ini = cepParaApi(f.cepInicio);
  const fim = cepParaApi(f.cepFim);
  if (ini === null || fim === null) return { problema: "CEP inicial e final com 8 números." };
  if (ini > fim) return { problema: "O CEP inicial precisa ser menor ou igual ao final." };
  const taxa = f.taxa.trim() ? valorParaApi(f.taxa) : null;
  if (taxa === null) return { problema: "Informe a taxa de entrega (0 para grátis)." };
  const dmin = inteiroEntre(f.diasMin || "0", 0, 30);
  const dmax = inteiroEntre(f.diasMax || "0", 0, 30);
  if (dmin === null || dmax === null) return { problema: "Prazo em dias, de 0 a 30." };
  if (dmin > dmax) return { problema: "O prazo mínimo não pode passar do máximo." };
  return { corpo: { name: f.nome.trim(), zip_start: ini, zip_end: fim, fee: taxa, days_min: dmin, days_max: dmax, active: f.ativa } };
}

export function prazoDias(min: number, max: number): string {
  if (max === 0) return "no mesmo dia";
  if (min === max) return `${max} ${max === 1 ? "dia" : "dias"}`;
  return `${min} a ${max} dias`;
}

// ---------- prazos de pedido ----------

/** Opções de prazo para pagar (minutos). O servidor aceita de 5 min a 7 dias. */
export const PRAZOS = [15, 30, 60, 120, 360, 720, 1440, 2880, 4320, 10080] as const;

export function textoMinutos(min: number): string {
  if (min % 1440 === 0) return `${min / 1440} ${min === 1440 ? "dia" : "dias"}`;
  if (min % 60 === 0) return `${min / 60} ${min === 60 ? "hora" : "horas"}`;
  if (min > 60) return `${Math.floor(min / 60)} h ${min % 60} min`;
  return `${min} min`;
}

/** As opções, mais o valor atual se ele estiver fora da lista (para não sumir da tela). */
export const opcoesPrazo = (atual: number): number[] =>
  [...new Set<number>([...PRAZOS, atual])].sort((a, b) => a - b);

/** Desconto da equipe (%) digitado → "10" / "7.5"; fora de 0–100 → null. */
export function percentualParaApi(texto: string): string | null {
  const t = texto.trim().replace(",", ".").replace("%", "");
  if (!/^\d{1,3}(\.\d{1,2})?$/.test(t)) return null;
  const n = Number(t);
  return n <= 100 ? String(n) : null;
}

// ---------- automações ----------

export const NOMES_EVENTO: Record<EventoAutomacao["type"], string> = {
  "pedido.novo": "Pedido novo",
  "pagamento.confirmado": "Pagamento confirmado",
  "estoque.baixo": "Estoque baixo",
  "resumo.diario": "Resumo do dia",
  teste: "Teste",
};

export const EVENTOS_CONFIGURAVEIS = ["pedido.novo", "pagamento.confirmado", "estoque.baixo", "resumo.diario"] as const;

export interface FormAutomacoes {
  ligado: boolean;
  email: string;
  eventos: string[];
  limite: string;
  hora: string;
}

export const automacoesParaForm = (a: Automacoes): FormAutomacoes => ({
  ligado: a.enabled,
  email: a.notify_email ?? "",
  eventos: [...a.events],
  limite: String(a.low_stock_threshold),
  hora: String(a.daily_summary_hour),
});

export function formParaAutomacoes(f: FormAutomacoes): Resultado<AutomacoesApi> {
  const email = f.email.trim();
  if (email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return { problema: "E-mail inválido." };
  if (f.ligado && !email) return { problema: "Para ligar, informe o e-mail que recebe os avisos." };
  if (f.ligado && f.eventos.length === 0) return { problema: "Para ligar, escolha pelo menos um aviso." };
  const limite = inteiroEntre(f.limite || "0", 0, 999);
  if (limite === null) return { problema: "Estoque baixo: um número de 0 a 999." };
  const hora = inteiroEntre(f.hora || "0", 0, 23);
  if (hora === null) return { problema: "Hora do resumo: de 0 a 23." };
  return {
    corpo: {
      enabled: f.ligado,
      notify_email: email || null,
      events: f.eventos as AutomacoesApi["events"],
      low_stock_threshold: limite,
      daily_summary_hour: hora,
    },
  };
}
