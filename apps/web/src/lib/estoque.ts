/** Regras puras das telas de estoque e de tabelas de preço (PNL-003). Testadas em estoque.test.ts. */
import type { Esquemas } from "./api";
import { valorParaApi } from "./catalogo";

export type Saldo = Esquemas["BalanceOut"];
// O nome curto colide com o de outro módulo no contrato gerado.
export type Movimento = Esquemas["sysordem_api__stock__schemas__MovementOut"];
export type ResumoMovimento = Esquemas["MovementSummary"];
export type TipoMovimento = Movimento["type"];
export type ListaPreco = Esquemas["PriceListOut"];
export type ItemLista = Esquemas["PriceListItemOut"];
type Opcao = Esquemas["VariantOption"];

/** Unidades contadas em peças: o servidor recusa casas decimais (mesma lista de stock/schemas.py). */
export const UNIDADES_INTEIRAS: ReadonlySet<string> = new Set(["un", "par", "cx", "pct"]);
export const LIMITE_ITENS_MOVIMENTO = 200;

export const NOMES_MOVIMENTO: Record<TipoMovimento, string> = {
  entrada: "Entrada",
  saida: "Saída",
  ajuste: "Contagem",
  estorno: "Estorno",
  venda: "Venda",
};

/** "M · Azul"; sem grade: "". */
export const nomeOpcoes = (opcoes: readonly Opcao[]) => opcoes.map((o) => o.value).join(" · ");

/** "Camiseta básica · M · Azul". */
export function nomeItem(i: { product_name: string; options: readonly Opcao[] }): string {
  const o = nomeOpcoes(i.options);
  return o ? `${i.product_name} · ${o}` : i.product_name;
}

/** Quantidade da API ("3.000", "-2") para mostrar: "3", "-2", "1,5". */
export function quantidade(v: string | number): string {
  const n = Number(v);
  return Number.isFinite(n) ? n.toLocaleString("pt-BR", { maximumFractionDigits: 3 }) : String(v);
}

/**
 * Quantidade digitada → formato da API ("2", "1.5"). Aceita vírgula. Em peças só inteiro.
 * `zeroVale` para contagem (prateleira vazia). Inválida → null.
 */
export function quantidadeParaApi(texto: string, unidade: string, zeroVale = false): string | null {
  const t = texto.trim().replace(",", ".");
  if (!/^\d{1,9}(\.\d{1,3})?$/.test(t)) return null;
  const n = Number(t);
  if (n === 0 && !zeroVale) return null;
  if (UNIDADES_INTEIRAS.has(unidade) && !Number.isInteger(n)) return null;
  return String(n);
}

export interface LinhaMovimento {
  variante: string;
  nome: string;
  sku: string;
  unidade: string;
  /** físico atual, para mostrar ao lado (e na contagem, a diferença) */
  fisico: string;
  quantidade: string;
  custo: string;
}

export const linhaDeSaldo = (s: Saldo): LinhaMovimento => ({
  variante: s.variant_id,
  nome: nomeItem(s),
  sku: s.sku,
  unidade: s.unit,
  fisico: s.on_hand,
  quantidade: "",
  custo: "",
});

export type TipoLancamento = "entrada" | "saida" | "ajuste";

/** Corpo do POST /stock/movements, ou a mensagem do primeiro problema. */
export function montarMovimento(
  tipo: TipoLancamento,
  linhas: readonly LinhaMovimento[],
  motivo: string,
): { corpo: Esquemas["EntryCreate"] | Esquemas["OutCreate"] | Esquemas["CountCreate"] } | { problema: string } {
  if (linhas.length === 0) return { problema: "Adicione pelo menos um item." };
  if (linhas.length > LIMITE_ITENS_MOVIMENTO) return { problema: `No máximo ${LIMITE_ITENS_MOVIMENTO} itens por lançamento.` };
  const m = motivo.trim();
  if (tipo !== "entrada" && m.length < 3) {
    return { problema: tipo === "saida" ? "Diga o motivo da saída (ex.: peça com defeito)." : "Diga o motivo da contagem (ex.: inventário do mês)." };
  }
  const itens = [];
  for (const l of linhas) {
    const q = quantidadeParaApi(l.quantidade, l.unidade, tipo === "ajuste");
    if (q === null) {
      const inteiro = UNIDADES_INTEIRAS.has(l.unidade) ? " (número inteiro)" : "";
      return { problema: `${l.nome}: ${tipo === "ajuste" ? "informe quanto foi contado" : "informe a quantidade"}${inteiro}.` };
    }
    if (tipo === "entrada") {
      const custo = l.custo.trim() ? valorParaApi(l.custo) : null;
      if (l.custo.trim() && custo === null) return { problema: `${l.nome}: custo inválido.` };
      itens.push(custo ? { variant_id: l.variante, quantity: q, unit_cost: custo } : { variant_id: l.variante, quantity: q });
    } else if (tipo === "saida") {
      itens.push({ variant_id: l.variante, quantity: q });
    } else {
      itens.push({ variant_id: l.variante, counted: q });
    }
  }
  const motivoApi = m || null;
  if (tipo === "entrada") return { corpo: { type: "entrada", reason: motivoApi, items: itens as Esquemas["EntryItemIn"][] } };
  if (tipo === "saida") return { corpo: { type: "saida", reason: m, items: itens as Esquemas["OutItemIn"][] } };
  return { corpo: { type: "ajuste", reason: m, items: itens as Esquemas["CountItemIn"][] } };
}

/** Na contagem: diferença entre o contado e o físico ("+2", "-1", "0"); vazio se o contado é inválido. */
export function diferencaContagem(l: LinhaMovimento): string {
  const q = quantidadeParaApi(l.quantidade, l.unidade, true);
  if (q === null) return "";
  const d = Math.round((Number(q) - Number(l.fisico)) * 1000) / 1000;
  return d > 0 ? `+${quantidade(d)}` : quantidade(d);
}

/** Detalhes do 409 `saldo_insuficiente` → texto por item, usando os nomes das linhas. */
export function textoSaldoInsuficiente(details: unknown, linhas: readonly LinhaMovimento[]): string | null {
  if (!Array.isArray(details)) return null;
  const partes = details.flatMap((d) => {
    if (!d || typeof d !== "object") return [];
    const r = d as Record<string, unknown>;
    const linha = linhas.find((l) => l.variante === r.variant_id);
    if (!linha) return [];
    const disp = r.available ?? r.disponivel;
    return [disp !== undefined ? `${linha.nome} (disponível: ${quantidade(String(disp))})` : linha.nome];
  });
  return partes.length ? `Sem estoque suficiente: ${partes.join("; ")}.` : null;
}

/** Gera a chave que impede lançar duas vezes o mesmo movimento ao reenviar. */
export const novaChave = () =>
  typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `k-${Date.now()}-${Math.random().toString(36).slice(2)}`;

/** Quem lança o quê, pelo tipo e pelas permissões (o servidor confere de novo). */
export function tiposPermitidos(pode: (p: string) => boolean): TipoLancamento[] {
  const t: TipoLancamento[] = [];
  if (pode("estoque.entrada")) t.push("entrada");
  if (pode("estoque.ajustar")) t.push("saida", "ajuste");
  return t;
}

/** Venda e estorno não se estornam pela tela; estornado uma vez só. */
export const podeEstornar = (m: { type: TipoMovimento; reversed_by_id: string | null }) =>
  m.reversed_by_id === null && m.type !== "venda" && m.type !== "estorno";

// ---------- tabelas de preço ----------

/** Preço digitado de cada variante (texto), comparado ao que veio da API: só o que mudou vai no PUT. */
export function alteracoesPrecos(
  itens: readonly ItemLista[],
  digitado: Readonly<Record<string, string>>,
): { itens: Esquemas["PriceListItemIn"][] } | { problema: string } {
  const saida: Esquemas["PriceListItemIn"][] = [];
  for (const i of itens) {
    const texto = digitado[i.variant_id];
    if (texto === undefined) continue;
    const novo = texto.trim() ? valorParaApi(texto) : null;
    if (texto.trim() && (novo === null || Number(novo) <= 0)) return { problema: `${nomeItem(i)}: preço inválido.` };
    const antes = i.price === null ? null : Number(i.price);
    if ((novo === null ? null : Number(novo)) === antes) continue;
    saida.push({ variant_id: i.variant_id, price: novo });
  }
  return { itens: saida };
}

/** "20% abaixo do varejo" para ajudar a conferir o preço de atacado. */
export function descontoSobreVarejo(base: string, preco: string | null): string | null {
  if (preco === null) return null;
  const b = Number(base);
  const p = Number(preco);
  if (!(b > 0) || !(p > 0)) return null;
  const pct = Math.round((1 - p / b) * 100);
  if (pct === 0) return "igual ao varejo";
  return pct > 0 ? `${pct}% abaixo do varejo` : `${-pct}% acima do varejo`;
}

/** Mínimo de peças do atacado: inteiro de 1 a 10000. */
export function minimoValido(texto: string): number | null {
  if (!/^\d{1,5}$/.test(texto.trim())) return null;
  const n = Number(texto.trim());
  return n >= 1 && n <= 10000 ? n : null;
}
