/** Regras puras das telas do financeiro (FIN-001, ADR-0046). Testadas em financeiro.test.ts. */
import type { Esquemas } from "./api";
import { paraApi } from "./caixa";

export type Parcela = Esquemas["FinInstallmentOut"];
export type ParcelaDetalhe = Esquemas["FinInstallmentDetailOut"];
export type PaginaParcelas = Esquemas["FinInstallmentPage"];
export type Conta = Esquemas["FinEntryOut"];
export type Categoria = Esquemas["FinCategoryOut"];
export type Resumo = Esquemas["FinSummaryOut"];
export type ResumoTipo = Esquemas["FinKindSummary"];
export type Tipo = Esquemas["FinEntryCreate"]["kind"];
export type FormaPagamento = Esquemas["FinPaymentIn"]["method"];
export type Pagamento = Esquemas["FinPaymentOut"];

export const MAX_PARCELAS = 36;

export const FORMAS: readonly { valor: FormaPagamento; nome: string }[] = [
  { valor: "pix", nome: "Pix" },
  { valor: "dinheiro", nome: "Dinheiro" },
  { valor: "boleto", nome: "Boleto" },
  { valor: "transferencia", nome: "Transferência" },
  { valor: "cartao_debito", nome: "Cartão de débito" },
  { valor: "cartao_credito", nome: "Cartão de crédito" },
  { valor: "outro", nome: "Outro" },
];
export const nomeForma = (f: string | null | undefined) => FORMAS.find((x) => x.valor === f)?.nome ?? "—";

export const FILTROS = [
  { valor: "abertas", nome: "Em aberto" },
  { valor: "vencidas", nome: "Vencidas" },
  { valor: "pagas", nome: "Pagas" },
  { valor: "todas", nome: "Todas" },
] as const;
export type Filtro = (typeof FILTROS)[number]["valor"];

/** Hoje em São Paulo, "AAAA-MM-DD" (o mesmo dia do servidor). */
export function hojeISO(agora = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "America/Sao_Paulo" }).format(agora);
}

function diasNoMes(ano: number, mes: number): number {
  return new Date(Date.UTC(ano, mes + 1, 0)).getUTCDate(); // mes: 0–11
}

/** Soma meses mantendo o dia; dia que não existe no mês vira o último (31/01 + 1 → 28/02). */
export function somarMeses(iso: string, meses: number): string {
  const [a, m, d] = iso.split("-").map(Number) as [number, number, number];
  const total = (m - 1) + meses;
  const ano = a + Math.floor(total / 12);
  const mes = ((total % 12) + 12) % 12;
  const dia = Math.min(d, diasNoMes(ano, mes));
  return `${ano}-${String(mes + 1).padStart(2, "0")}-${String(dia).padStart(2, "0")}`;
}

export interface ParcelaNova {
  due_date: string;
  amount: string;
}

/**
 * Divide o total em `n` parcelas mensais a partir do primeiro vencimento. Os centavos que sobram
 * vão para a primeira parcela, para a soma bater sempre com o total.
 */
export function dividir(totalCentavos: number, n: number, primeiro: string): ParcelaNova[] {
  if (!Number.isInteger(n) || n < 1 || n > MAX_PARCELAS || totalCentavos < n) return [];
  const base = Math.floor(totalCentavos / n);
  const sobra = totalCentavos - base * n;
  return Array.from({ length: n }, (_, i) => ({
    due_date: somarMeses(primeiro, i),
    amount: paraApi(base + (i === 0 ? sobra : 0)),
  }));
}

export type Tom = "ok" | "alerta" | "neutro";

/** Como a parcela aparece: situação em palavras e o tom da etiqueta. */
export function situacao(p: Pick<Parcela, "status" | "overdue" | "paid_amount" | "due_date">, hoje: string): { nome: string; tom: Tom } {
  if (p.status === "paga") return { nome: "Paga", tom: "ok" };
  if (p.status === "cancelada") return { nome: "Cancelada", tom: "neutro" };
  if (p.overdue) return { nome: "Vencida", tom: "alerta" };
  if (p.due_date === hoje) return { nome: "Vence hoje", tom: "alerta" };
  if (Number(p.paid_amount) > 0) return { nome: "Paga em parte", tom: "neutro" };
  return { nome: "Em aberto", tom: "neutro" };
}

export const nomeTipo = (t: Tipo) => (t === "pagar" ? "A pagar" : "A receber");
export const verboBaixa = (t: Tipo) => (t === "pagar" ? "Pagar" : "Receber");
export const textoParcela = (p: Pick<Parcela, "number" | "count">) => (p.count > 1 ? `${p.number}/${p.count}` : "Única");
