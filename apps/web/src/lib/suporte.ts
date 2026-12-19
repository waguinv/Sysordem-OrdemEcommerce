/** Regras de tela do suporte padrão SysOrdem (spec 21): Preciso de ajuda, Meus chamados, suporte remoto. */
import type { Esquemas } from "./api";
import { codigoCompleto, telaDoEndereco } from "./telas";

export type Canais = Esquemas["SupportChannelsOut"];
export type Chamado = Esquemas["SupportTicketOut"];
export type DetalheChamado = Esquemas["SupportTicketDetail"];
export type PaginaChamados = Esquemas["SupportTicketPage"];
export type LinkRemoto = Esquemas["RemoteSupportLink"];
export type SituacaoRemoto = Esquemas["RemoteSupportStatus"];
export type SituacaoChamado = Chamado["status"];

const SITUACOES: Record<SituacaoChamado, string> = { novo: "Recebido", em_analise: "Em análise", resolvido: "Resolvido" };
export const nomeSituacaoChamado = (s: SituacaoChamado) => SITUACOES[s] ?? s;
export const tomChamado = (s: SituacaoChamado) => (s === "resolvido" ? "etiqueta--ok" : s === "em_analise" ? "etiqueta--alerta" : "");

/** Situação da entrega à SysOrdem Central, só quando ainda não chegou. */
export function textoEntrega(d: Chamado["delivery"]): string | null {
  if (d === "enviando") return "Enviando à SysOrdem…";
  if (d === "falhou") return "Não chegou à SysOrdem. Use o WhatsApp do suporte.";
  return null;
}

/**
 * Tela de onde a pessoa veio (`?de=`), para o chamado. Só o código e a rota modelo
 * (`/app/pedidos/[id]`, nunca o id do registro). Fora do painel ou desconhecida: nada.
 */
export function telaDeOrigem(de: string | null): { screen_code: string; screen_name: string; screen_path: string } | null {
  if (!de || !de.startsWith("/app")) return null;
  const t = telaDoEndereco(de);
  if (!t || t.rota.startsWith("/app/ajuda")) return null;
  return { screen_code: codigoCompleto(t), screen_name: t.nome, screen_path: t.rota };
}

export interface FormChamado {
  aconteceu: string;
  fezOQue: string;
  esperava: string;
  urgente: boolean;
}

export function chamadoParaApi(
  f: FormChamado,
  tela: ReturnType<typeof telaDeOrigem>,
  versao: string | null,
): { ok: Esquemas["SupportTicketCreate"] } | { erro: string } {
  const aconteceu = f.aconteceu.trim();
  if (aconteceu.length < 5) return { erro: "Conte o que aconteceu (pelo menos 5 letras)." };
  if ([aconteceu, f.fezOQue, f.esperava].some((t) => t.length > 4000)) return { erro: "Cada campo aceita até 4.000 letras." };
  return {
    ok: {
      happened: aconteceu,
      did_what: f.fezOQue.trim(),
      expected: f.esperava.trim(),
      urgency: f.urgente ? "urgente" : "normal",
      screen_code: tela?.screen_code ?? null,
      screen_name: tela?.screen_name ?? "",
      screen_path: tela?.screen_path ?? null,
      app_version: versao && /^[\w.\-+]{1,40}$/.test(versao) ? versao : "",
    },
  };
}

/** Aviso do cartão de suporte remoto a partir da situação consultada. */
export function textoRemoto(s: SituacaoRemoto | null): string | null {
  if (!s?.open) return null;
  if (s.authorization_pending) return "O técnico pediu para acessar este aparelho: autorize na página do suporte remoto.";
  return `Suporte remoto aberto${s.ticket_number ? ` (chamado ${s.ticket_number})` : ""}.`;
}
