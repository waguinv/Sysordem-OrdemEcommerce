/** Formatação e escalas do dashboard (DSH-001, ADR-0042). Funções puras, testadas em painel.test.ts. */

const MOEDA = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const MOEDA_CURTA = new Intl.NumberFormat("pt-BR", {
  style: "currency",
  currency: "BRL",
  notation: "compact",
  maximumFractionDigits: 1,
  minimumFractionDigits: 0,
});
const INTEIRO = new Intl.NumberFormat("pt-BR");
const DECIMAL1 = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 1 });

export const moeda = (v: string | number) => MOEDA.format(Number(v));
/** Para eixos e rótulos curtos: "R$ 1,2 mil". */
export const moedaCurta = (v: number) => MOEDA_CURTA.format(v);
export const inteiro = (v: number) => INTEIRO.format(v);
export const decimal = (v: string | number) => DECIMAL1.format(Number(v));

export type Tendencia = "boa" | "ruim" | "neutra";

/**
 * Texto e sentido da variação contra o período anterior. `menorMelhor` para custo, descontos e
 * cancelamentos (subir é ruim). Sem base (null) não há variação, nunca "100%".
 */
export function variacao(pct: number | null | undefined, menorMelhor = false): { texto: string; curto: string; tendencia: Tendencia; seta: string } {
  if (pct === null || pct === undefined) return { texto: "sem base de comparação", curto: "sem base", tendencia: "neutra", seta: "" };
  if (pct === 0) return { texto: "igual ao anterior", curto: "0%", tendencia: "neutra", seta: "=" };
  const subiu = pct > 0;
  const boa = subiu !== menorMelhor;
  const curto = `${subiu ? "+" : "−"}${DECIMAL1.format(Math.abs(pct))}%`;
  return {
    texto: `${curto} vs. período anterior`,
    curto,
    tendencia: boa ? "boa" : "ruim",
    seta: subiu ? "▲" : "▼",
  };
}

/** Topo "redondo" do eixo e as marcas (0 incluso), para 3 ou 4 linhas de grade. */
export function escala(maximo: number): number[] {
  if (!(maximo > 0)) return [0, 1];
  const bruto = maximo / 4;
  const ordem = 10 ** Math.floor(Math.log10(bruto));
  const passo = [1, 2, 2.5, 5, 10].map((m) => m * ordem).find((p) => p >= bruto)!;
  const marcas = [];
  for (let v = 0; v < maximo + passo; v += passo) {
    marcas.push(Number(v.toFixed(10)));
    if (v >= maximo) break;
  }
  return marcas;
}

export const DIAS_SEMANA = ["Dom", "Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"] as const;

const CANAIS: Record<string, string> = {
  balcao: "Balcão",
  whatsapp: "WhatsApp",
  manual: "Manual",
  loja: "Loja virtual",
  marketplace: "Marketplace",
  api: "Integração",
};
const PAGAMENTOS: Record<string, string> = {
  dinheiro: "Dinheiro",
  pix: "Pix",
  cartao_credito: "Cartão de crédito",
  cartao_debito: "Cartão de débito",
  boleto: "Boleto",
  outro: "Outro",
  misto: "Misto",
  nao_informado: "Não informado",
};
export const nomeCanal = (c: string) => CANAIS[c] ?? c;
export const nomePagamento = (p: string) => PAGAMENTOS[p] ?? p;

/** "2026-12-15" → "15/12" (ou "dez/26" quando a série é mensal). */
export function rotuloDia(iso: string, mensal: boolean): string {
  const [a, m, d] = iso.split("-");
  if (mensal) {
    const nomes = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
    return `${nomes[Number(m) - 1]}/${a!.slice(2)}`;
  }
  return `${d}/${m}`;
}

/** Intensidade 0..1 do mapa de calor (0 = sem venda). */
export const intensidade = (v: number, max: number) => (max > 0 ? v / max : 0);

export const PERIODOS = [
  { valor: "7d", nome: "7 dias" },
  { valor: "30d", nome: "30 dias" },
  { valor: "90d", nome: "90 dias" },
  { valor: "mes", nome: "Este mês" },
  { valor: "mes_anterior", nome: "Mês passado" },
  { valor: "12m", nome: "12 meses" },
] as const;
