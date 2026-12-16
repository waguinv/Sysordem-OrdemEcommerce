"use client";

import { createContext, useContext } from "react";

import type { Empresa, Usuario } from "@/lib/api";

export interface Sessao {
  usuario: Usuario;
  empresa: Empresa | null;
  empresas: Empresa[];
  recarregar: () => Promise<void>;
}

export const SessaoContexto = createContext<Sessao | null>(null);

export function useSessao(): Sessao {
  const s = useContext(SessaoContexto);
  if (!s) throw new Error("useSessao fora do painel");
  return s;
}
