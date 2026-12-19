/**
 * Regras de tela do caixa (PDV no celular, POS-002). O servidor calcula preço, desconto, total e
 * troco (regra 10) e confere tudo de novo: aqui só se monta o carrinho, mostra a prévia e se barra
 * erro de digitação antes de enviar (ADR-0035).
 */
import type { Esquemas } from "./api";
import { valorParaApi } from "./catalogo";
import { moeda } from "./painel";

export type Caixa = Esquemas["sysordem_api__pos__schemas__SessionOut"];
export type DetalheCaixa = Esquemas["SessionDetailOut"];
export type ResumoCaixa = Esquemas["SessionSummary"];
export type PaginaCaixas = Esquemas["SessionPage"];
export type MovimentoCaixa = Esquemas["sysordem_api__pos__schemas__MovementOut"];
export type Venda = Esquemas["PosSaleOut"];
export type Forma = Esquemas["PosPaymentIn"]["method"];
export type PagamentoApi = Esquemas["PosPaymentIn"];
export type Cotacao = Esquemas["sysordem_api__pricing__schemas__QuoteOut"];
export type Loja = Esquemas["StoreOut"];

export const FORMAS: readonly { valor: Forma; nome: string }[] = [
  { valor: "dinheiro", nome: "Dinheiro" },
  { valor: "pix", nome: "Pix" },
  { valor: "cartao_debito", nome: "Cartão de débito" },
  { valor: "cartao_credito", nome: "Cartão de crédito" },
  { valor: "outro", nome: "Outro" },
];
const NOMES_FORMA = Object.fromEntries(FORMAS.map((f) => [f.valor, f.nome])) as Record<string, string>;
export const nomeForma = (f: string) => NOMES_FORMA[f] ?? f;

const NOMES_MOVIMENTO: Record<MovimentoCaixa["kind"], string> = {
  venda: "Venda",
  estorno: "Venda cancelada",
  suprimento: "Suprimento",
  sangria: "Sangria",
};
export const nomeMovimentoCaixa = (k: string) => NOMES_MOVIMENTO[k as MovimentoCaixa["kind"]] ?? k;

// ---------- valores em centavos (sem erro de vírgula flutuante) ----------

/** "45.90" → 4590. Texto inválido vira null. */
export function centavos(valor: string): number | null {
  const v = valorParaApi(valor);
  if (v === null) return null;
  const [inteira, dec = "0"] = v.split(".");
  return Number(inteira) * 100 + Number(dec.padEnd(2, "0"));
}
/** 4590 → "45.90" (formato da API). */
export const paraApi = (c: number) => `${Math.floor(c / 100)}.${String(c % 100).padStart(2, "0")}`;
/** Valor da API ("45.90") em centavos. */
export const deApi = (v: string) => Math.round(Number(v) * 100);

// ---------- carrinho ----------

export interface LinhaCarrinho {
  variante: string;
  nome: string;
  opcoes: string;
  codigo: string;
  /** Unidade do produto: em un/par/cx/pct só vale quantidade inteira. */
  unidade: string;
  quantidade: number;
}

const UNIDADES_INTEIRAS = new Set(["un", "par", "cx", "pct"]);
export const unidadeInteira = (u: string) => UNIDADES_INTEIRAS.has(u);

/** Soma 1 se a variante já está no carrinho; senão entra no fim. */
export function adicionar(carrinho: readonly LinhaCarrinho[], item: Omit<LinhaCarrinho, "quantidade">, quantidade = 1): LinhaCarrinho[] {
  const existe = carrinho.find((l) => l.variante === item.variante);
  if (existe) return carrinho.map((l) => (l.variante === item.variante ? { ...l, quantidade: l.quantidade + quantidade } : l));
  return [...carrinho, { ...item, quantidade }];
}

/** Troca a quantidade; zero ou menos tira o item. Unidade inteira arredonda para baixo. */
export function mudarQuantidade(carrinho: readonly LinhaCarrinho[], variante: string, quantidade: number): LinhaCarrinho[] {
  return carrinho.flatMap((l) => {
    if (l.variante !== variante) return [l];
    const q = unidadeInteira(l.unidade) ? Math.floor(quantidade) : Math.round(quantidade * 1000) / 1000;
    return q > 0 ? [{ ...l, quantidade: q }] : [];
  });
}

/** Itens para a cotação e para a venda (quantidade em texto, como a API pede). */
export const itensParaApi = (carrinho: readonly LinhaCarrinho[]) =>
  carrinho.map((l) => ({ variant_id: l.variante, quantity: String(l.quantidade) }));

export const pecas = (carrinho: readonly LinhaCarrinho[]) => carrinho.reduce((s, l) => s + l.quantidade, 0);

// ---------- desconto ----------

export type TipoDesconto = "percent" | "amount";

/**
 * Prévia do desconto em centavos, com o mesmo arredondamento do servidor (meio para cima). O valor
 * que vale é o da venda concluída; se a prévia divergir, o servidor recusa o pagamento com o total certo.
 */
export function descontoEmCentavos(subtotal: number, tipo: TipoDesconto, valor: string): number | null {
  if (!valor.trim()) return 0;
  const v = centavos(valor);
  if (v === null) return null;
  if (tipo === "percent") {
    if (v > 10000) return null;
    return Math.floor((subtotal * v + 5000) / 10000);
  }
  return v;
}

export function descontoParaApi(tipo: TipoDesconto, valor: string): { type: TipoDesconto; value: string } | null {
  const v = valor.trim() ? valorParaApi(valor) : null;
  return v && Number(v) > 0 ? { type: tipo, value: v } : null;
}

// ---------- pagamento ----------

export interface LinhaPagamento {
  forma: Forma;
  /** Dinheiro: o valor entregue pelo cliente. Outras formas: o cobrado. */
  valor: string;
  parcelas: string;
  nsu: string;
  autorizacao: string;
  nota: string;
}

export const pagamentoVazio = (forma: Forma = "pix", valor = ""): LinhaPagamento => ({
  forma, valor, parcelas: "1", nsu: "", autorizacao: "", nota: "",
});

/** Quanto ainda falta cobrar e o troco previsto, em centavos, a partir das linhas digitadas. */
export function situacaoPagamento(linhas: readonly LinhaPagamento[], total: number): { falta: number; troco: number } {
  let outras = 0;
  let dinheiro = 0;
  for (const l of linhas) {
    const c = centavos(l.valor) ?? 0;
    if (l.forma === "dinheiro") dinheiro += c;
    else outras += c;
  }
  const restante = Math.max(0, total - outras);
  return { falta: Math.max(0, restante - dinheiro), troco: Math.max(0, dinheiro - restante) };
}

const CODIGO_COMPROVANTE = /^[A-Za-z0-9-]{1,20}$/;

/**
 * Formas de pagamento para a venda, com as mesmas regras do servidor: até 5, uma de dinheiro, as
 * outras sem passar do total e o dinheiro cobrindo o resto (o excesso dele vira troco).
 */
export function pagamentosParaApi(linhas: readonly LinhaPagamento[], total: number): { ok: PagamentoApi[] } | { erro: string } {
  if (total === 0) return { ok: [] };
  if (linhas.length === 0) return { erro: "Escolha como o cliente vai pagar." };
  if (linhas.length > 5) return { erro: "No máximo 5 formas de pagamento na mesma venda." };
  if (linhas.filter((l) => l.forma === "dinheiro").length > 1) return { erro: "Use uma linha só de dinheiro." };
  const out: PagamentoApi[] = [];
  for (const l of linhas) {
    const v = centavos(l.valor);
    const nome = nomeForma(l.forma);
    if (v === null || v <= 0) return { erro: `${nome}: informe o valor.` };
    const p: PagamentoApi = { method: l.forma, amount: paraApi(v) };
    if (l.forma === "cartao_credito") {
      const parcelas = Number(l.parcelas || "1");
      if (!Number.isInteger(parcelas) || parcelas < 1 || parcelas > 12) return { erro: "Parcelas: de 1 a 12." };
      p.installments = parcelas;
    }
    if (l.forma === "cartao_credito" || l.forma === "cartao_debito") {
      if (l.nsu.trim() && !CODIGO_COMPROVANTE.test(l.nsu.trim())) return { erro: "NSU: só letras, números e traço (até 20)." };
      if (l.autorizacao.trim() && !CODIGO_COMPROVANTE.test(l.autorizacao.trim())) {
        return { erro: "Autorização: só letras, números e traço (até 20)." };
      }
      p.nsu = l.nsu.trim() || null;
      p.authorization = l.autorizacao.trim() || null;
    }
    if (l.nota.trim()) p.note = l.nota.trim().slice(0, 200);
    out.push(p);
  }
  const outras = linhas.filter((l) => l.forma !== "dinheiro").reduce((s, l) => s + (centavos(l.valor) ?? 0), 0);
  const temDinheiro = linhas.some((l) => l.forma === "dinheiro");
  if (outras > total) return { erro: "Pix, cartão e outras formas somam mais que o total." };
  if (temDinheiro && outras === total) return { erro: "O total já está pago sem o dinheiro: tire a linha de dinheiro." };
  const { falta } = situacaoPagamento(linhas, total);
  if (falta > 0) return { erro: `Falta receber ${moedaCentavos(falta)}.` };
  return { ok: out };
}

export const moedaCentavos = (c: number) => moeda(c / 100);

/** Texto do 409 de pagamento, com o total que o servidor calculou (pode divergir da prévia). */
export function textoErroPagamento(code: string, details: unknown): string | null {
  if (code !== "pagamento_incompleto" && code !== "pagamento_maior_que_o_total") return null;
  const d = (details ?? {}) as { total?: string; missing?: string };
  const total = d.total ? moedaCentavos(deApi(d.total)) : null;
  if (code === "pagamento_incompleto") {
    return `O total da venda é ${total ?? "outro"}${d.missing ? `: faltam ${moedaCentavos(deApi(d.missing))}` : ""}. Ajuste o pagamento.`;
  }
  return `O total da venda é ${total ?? "outro"}: os pagamentos passam dele. Ajuste o pagamento.`;
}

/** Diferença do fechamento: sobra, falta ou bateu. */
export function textoDiferenca(diferenca: string | null): string | null {
  if (diferenca === null) return null;
  const c = deApi(diferenca);
  if (c === 0) return "Bateu: o dinheiro contado é igual ao esperado.";
  return c > 0 ? `Sobrou ${moedaCentavos(c)} na gaveta.` : `Faltou ${moedaCentavos(-c)} na gaveta.`;
}
