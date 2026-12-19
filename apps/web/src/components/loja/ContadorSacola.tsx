"use client";

import Link from "next/link";
import { useSyncExternalStore } from "react";

import { chaveSacola, type ItemSacola, lerSacola, pecas } from "@/lib/loja";

const EVENTO = "ordem-sacola";

/** A sacola guardada neste aparelho (vazia fora do navegador ou com o armazenamento bloqueado). */
export function lerSacolaGuardada(slug: string): ItemSacola[] {
  try {
    return lerSacola(window.localStorage.getItem(chaveSacola(slug)));
  } catch {
    return [];
  }
}

export function gravarSacola(slug: string, itens: ItemSacola[]): void {
  try {
    if (itens.length === 0) window.localStorage.removeItem(chaveSacola(slug));
    else window.localStorage.setItem(chaveSacola(slug), JSON.stringify(itens));
  } catch {
    // Armazenamento cheio ou bloqueado (navegação privada): a sacola só vale nesta página.
  }
  window.dispatchEvent(new Event(EVENTO));
}

function assinar(avisar: () => void): () => void {
  window.addEventListener(EVENTO, avisar);
  window.addEventListener("storage", avisar); // outra aba mudou a sacola
  return () => {
    window.removeEventListener(EVENTO, avisar);
    window.removeEventListener("storage", avisar);
  };
}

/** Quantidade de peças guardadas, atualizada quando a sacola muda (nesta aba ou em outra). */
export function usePecasNaSacola(slug: string): number {
  return useSyncExternalStore(
    assinar,
    () => pecas(lerSacolaGuardada(slug)),
    () => 0,
  );
}

export function ContadorSacola({ slug }: { slug: string }) {
  const n = usePecasNaSacola(slug);
  // O nome falado começa pelo que está escrito ("Sacola") e completa com a quantidade (WCAG 2.5.3).
  const complemento = n === 0 ? "vazia" : n === 1 ? "com 1 peça" : `com ${n} peças`;
  return (
    <Link href={`/${slug}/sacola`} className="loja__sacola">
      <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true" focusable="false">
        <path d="M6 7h12l1 13H5L6 7Z" fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" />
        <path d="M9 7a3 3 0 0 1 6 0" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
      </svg>
      <span>Sacola</span>
      <span className="sr-only"> {complemento}</span>
      {n > 0 ? (
        <span className="loja__sacola-numero" aria-hidden="true">
          {n}
        </span>
      ) : null}
    </Link>
  );
}
