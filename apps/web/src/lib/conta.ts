/** Regras de tela de Minha conta (verificação em duas etapas), equipe e convites, e plano contratado. */
import { type Esquemas, ErroApi } from "./api";

export type Papel = Esquemas["MemberOut"]["role"];
export type Membro = Esquemas["MemberOut"];
export type Convite = Esquemas["InviteOut"];
export type SituacaoMfa = Esquemas["MfaStatusOut"];
export type AtivacaoMfa = Esquemas["MfaSetupOut"];
export type Plano = Esquemas["TenantPlanOut"];
export type Limite = Esquemas["LimitOut"];

export const PAPEIS: readonly { valor: Papel; nome: string; texto: string }[] = [
  { valor: "equipe", nome: "Equipe", texto: "Vende, confere pagamento, expede e lança entrada de estoque." },
  { valor: "administrador", nome: "Administrador", texto: "Tudo da equipe e mais: custos, configurações, caixa, equipe." },
  { valor: "dono", nome: "Dono", texto: "Tudo, inclusive a conta que recebe o dinheiro e outros donos." },
];
export const nomePapel = (p: Papel) => PAPEIS.find((x) => x.valor === p)?.nome ?? p;

/** Papéis que quem está logado pode dar: só um dono concede, altera ou retira o papel de dono. */
export const papeisQuePodeDar = (meu: Papel | null): Papel[] =>
  meu === "dono" ? ["equipe", "administrador", "dono"] : meu === "administrador" ? ["equipe", "administrador"] : [];

/** Se pode trocar o papel ou remover a pessoa (o servidor confere de novo). */
export const podeMexerEm = (meu: Papel | null, alvo: Papel) =>
  meu === "dono" || (meu === "administrador" && alvo !== "dono");

/** Código do aplicativo (6 dígitos) ou de recuperação (XXXXX-XXXXX); espaços são ignorados. */
export function codigoMfa(texto: string): string | null {
  const c = texto.replace(/\s/g, "");
  return /^(\d{6}|[A-Za-z0-9]{5}-?[A-Za-z0-9]{5})$/.test(c) ? c : null;
}

/** Segredo em grupos de 4 para digitar no aplicativo sem errar. */
export const segredoEmGrupos = (s: string) => s.replace(/\s/g, "").replace(/(.{4})(?=.)/g, "$1 ");

export const emailValido = (e: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(e.trim()) && e.trim().length <= 254;

/**
 * Ação sensível recusada por falta da verificação em duas etapas (403 `mfa_obrigatorio`):
 * diz o caminho, ativar em Minha conta ou entrar de novo com o código.
 */
export function faltaMfa(e: unknown): "ativar" | "entrar_de_novo" | null {
  if (!(e instanceof ErroApi) || e.code !== "mfa_obrigatorio") return null;
  const acao = (e.details as { acao?: string } | null)?.acao;
  return acao === "entrar_de_novo" ? "entrar_de_novo" : "ativar";
}

const NOMES_LIMITE: Record<Limite["key"], [string, string]> = {
  produtos: ["produto", "produtos"],
  usuarios: ["pessoa", "pessoas"],
  pedidos_mes: ["pedido no mês", "pedidos no mês"],
  ia_fotos_mes: ["foto analisada pela IA no mês", "fotos analisadas pela IA no mês"],
};

export function textoLimite(l: Limite): string {
  const [um, varios] = NOMES_LIMITE[l.key] ?? [l.key, l.key];
  const usado = `${l.used.toLocaleString("pt-BR")} ${l.used === 1 ? um : varios}`;
  return l.max === null || l.max === undefined ? `${usado} · sem limite` : `${usado} de ${l.max.toLocaleString("pt-BR")}`;
}

/** Uso em % (0–100) para a barra; null sem limite. */
export function usoLimite(l: Limite): number | null {
  if (l.max === null || l.max === undefined) return null;
  if (l.max <= 0) return 100;
  return Math.min(100, Math.round((l.used / l.max) * 100));
}

const RECURSOS: Record<string, string> = {
  pagamentos_online: "Pix e cartão pela loja (Mercado Pago)",
  frete_integrado: "Frete calculado e etiqueta (Melhor Envio)",
  automacoes: "Avisos automáticos por e-mail",
  pdv: "Caixa no balcão",
  atacado: "Preço de atacado e tabelas de preço",
};
export const TODOS_RECURSOS = Object.keys(RECURSOS) as Plano["features"];
export const nomeRecurso = (r: string) => RECURSOS[r] ?? r;

export function situacaoPlano(p: Plano): { texto: string; tom: "ok" | "alerta" | "erro" } {
  const dias = p.days_left ?? null;
  const prazo = dias === null ? "" : dias <= 0 ? " Termina hoje." : ` Faltam ${dias} ${dias === 1 ? "dia" : "dias"}.`;
  if (p.situation === "BLOCKED") return { texto: "Acesso bloqueado: regularize a assinatura para voltar a vender.", tom: "erro" };
  if (p.situation === "GRACE") return { texto: `Pagamento pendente: o acesso segue por um prazo de tolerância.${prazo}`, tom: "alerta" };
  if (p.trial) return { texto: `Período de teste.${prazo}`, tom: dias !== null && dias <= 3 ? "alerta" : "ok" };
  return { texto: "Assinatura em dia.", tom: "ok" };
}
