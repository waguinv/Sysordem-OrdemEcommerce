import type { ReactNode } from "react";

import { Selo } from "./Selo";

/** Moldura das telas sem login (entrar, senha, convite). */
export function Acesso({ titulo, children }: { titulo: string; children: ReactNode }) {
  return (
    <main className="acesso">
      <div className="acesso__caixa">
        <p className="acesso__marca" aria-label="Ordem+ E-commerce">
          Ordem<span>+</span> E-commerce
        </p>
        <h1>{titulo}</h1>
        {children}
        <Selo />
      </div>
    </main>
  );
}

export function Erro({ texto }: { texto: string | null }) {
  return texto ? (
    <p className="aviso erro" role="alert">
      {texto}
    </p>
  ) : null;
}
