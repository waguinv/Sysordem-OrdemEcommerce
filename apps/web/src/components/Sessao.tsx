"use client";

import { createContext, useContext } from "react";

import type { Empresa, Usuario } from "@/lib/api";

export interface Sessao {
  usuario: Usuario;
  empresa: Empresa | null;
  empresas: Empresa[];
  /** Ações liberadas na empresa ativa (GET /me/permissions). Só para mostrar ou esconder opções. */
  permissoes: ReadonlySet<string>;
  /** Papel na empresa ativa (só para mostrar opções; o servidor confere). */
  papel: "dono" | "administrador" | "equipe" | null;
  recarregar: () => Promise<void>;
}

export const SessaoContexto = createContext<Sessao | null>(null);

/** Se a pessoa pode fazer a ação na empresa ativa (o servidor confere de novo). */
export function usePode(permissao: string): boolean {
  return useSessao().permissoes.has(permissao);
}

export function useSessao(): Sessao {
  const s = useContext(SessaoContexto);
  if (!s) throw new Error("useSessao fora do painel");
  return s;
}
