/**
 * Regras puras do cadastro de produto por foto (AI-001, ADR-0041). Testadas em ia.test.ts.
 *
 * A IA só sugere: o rascunho preenche a tela de novo produto e a pessoa confere e salva.
 * Preço e custo nunca vêm da IA.
 */
import { type Esquemas, ErroApi, mensagemDe } from "./api";

export type Rascunho = Esquemas["ProductDraftOut"];
export type UsoIa = Esquemas["AiUsageOut"];
type Atributo = Esquemas["AttributeOut"];

/** Lado máximo da foto enviada (o servidor reduz para o mesmo tamanho). */
export const LADO_MAXIMO = 1568;

/** Compara nomes sem diferença de maiúsculas, acentos e espaços a mais (como o servidor). */
export function norm(texto: string): string {
  return texto.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase("pt-BR").split(/\s+/).filter(Boolean).join(" ");
}

export interface ForaDaGrade {
  /** Atributo da empresa com o mesmo nome; null = a empresa ainda não tem esse atributo. */
  attribute_id: string | null;
  nome: string;
  valores: string[];
}

export interface Aplicado {
  /** Valores da grade já marcados: id do atributo → ids dos valores. */
  escolhidos: Record<string, string[]>;
  /** Sugestões que a grade da empresa ainda não tem (a pessoa decide se acrescenta). */
  foraDaGrade: ForaDaGrade[];
}

/** Casa os atributos sugeridos com a grade da empresa: marca o que existe, separa o que falta. */
export function aplicarRascunho(r: Rascunho, atributos: readonly Atributo[]): Aplicado {
  const escolhidos: Record<string, string[]> = {};
  const foraDaGrade: ForaDaGrade[] = [];
  for (const s of r.attributes ?? []) {
    const attr = atributos.find((a) => (s.attribute_id && a.id === s.attribute_id) || norm(a.name) === norm(s.name));
    if (!attr) {
      foraDaGrade.push({ attribute_id: null, nome: s.name, valores: [...s.values] });
      continue;
    }
    const ids: string[] = [];
    const faltam: string[] = [];
    for (const v of s.values) {
      const achou = attr.values.find((x) => norm(x.value) === norm(v));
      if (achou) {
        if (!ids.includes(achou.id)) ids.push(achou.id);
      } else if (!faltam.some((f) => norm(f) === norm(v))) {
        faltam.push(v);
      }
    }
    if (ids.length > 0) escolhidos[attr.id] = ids;
    if (faltam.length > 0) foraDaGrade.push({ attribute_id: attr.id, nome: attr.name, valores: faltam });
  }
  return { escolhidos, foraDaGrade };
}

/** Junta a marcação nova com a que a pessoa já tinha, sem repetir. */
export function juntarEscolhas(antes: Record<string, string[]>, novos: Record<string, string[]>): Record<string, string[]> {
  const out: Record<string, string[]> = { ...antes };
  for (const [attr, ids] of Object.entries(novos)) {
    out[attr] = [...new Set([...(out[attr] ?? []), ...ids])];
  }
  return out;
}

export function fotosAcabaram(u: UsoIa): boolean {
  return u.max !== null && u.max !== undefined && u.used >= u.max;
}

export function textoUsoIa(u: UsoIa): string {
  const fotos = `${u.used.toLocaleString("pt-BR")} ${u.used === 1 ? "foto" : "fotos"}`;
  if (u.max === null || u.max === undefined) return `${fotos} neste mês`;
  return `${fotos} de ${u.max.toLocaleString("pt-BR")} neste mês`;
}

/** Medida da foto reduzida, sem aumentar foto pequena e sem distorcer. */
export function medidaReduzida(largura: number, altura: number, lado = LADO_MAXIMO): { largura: number; altura: number } {
  const maior = Math.max(largura, altura);
  if (maior <= lado) return { largura, altura };
  const f = lado / maior;
  return { largura: Math.max(1, Math.round(largura * f)), altura: Math.max(1, Math.round(altura * f)) };
}

export interface ErroFoto {
  texto: string;
  /** Mostrar o caminho para o plano (limite do mês ou cobrança em atraso). */
  plano: boolean;
  /** Avisos da IA quando ela não reconheceu um produto. */
  avisos: string[];
}

export function erroDaFoto(e: unknown): ErroFoto {
  const texto = mensagemDe(e);
  if (!(e instanceof ErroApi)) return { texto, plano: false, avisos: [] };
  const plano = e.status === 402;
  const brutos = e.code === "ia_sem_resultado" ? (e.details as { avisos?: unknown } | null)?.avisos : null;
  const avisos = Array.isArray(brutos) ? brutos.filter((a): a is string => typeof a === "string").slice(0, 3) : [];
  return { texto, plano, avisos };
}
