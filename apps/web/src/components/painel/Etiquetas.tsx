"use client";

import type { ReactNode } from "react";

import { barras } from "@/lib/code128";
import { regraPagina } from "@/lib/etiquetas";

/** Código de barras Code 128 em SVG: preto no branco, bordas nítidas para o leitor. */
export function CodigoBarras({ texto, altura = "12mm" }: { texto: string; altura?: string }) {
  const b = barras(texto);
  return (
    <svg
      className="codigo-barras"
      viewBox={`0 0 ${b.total} 40`}
      preserveAspectRatio="none"
      style={{ height: altura }}
      role="img"
      aria-label={`Código de barras ${texto}`}
      shapeRendering="crispEdges"
    >
      <rect x="0" y="0" width={b.total} height="40" fill="#fff" />
      {b.map((r) => (
        <rect key={r.x} x={r.x} y="0" width={r.largura} height="40" fill="#000" />
      ))}
    </svg>
  );
}

/**
 * Folha de etiquetas: na tela, a prévia; na impressão, só as etiquetas, no tamanho do formato.
 * O resto do painel some na impressão (regra `@media print` do globals.css).
 */
export function FolhaEtiquetas(props: { pagina: string; largura: number; altura: number; children: ReactNode }) {
  const umaPorPagina = props.pagina !== "A4";
  return (
    <>
      <style>{regraPagina(props.pagina)}</style>
      <div
        className={`folha-etiquetas ${umaPorPagina ? "folha-etiquetas--uma" : ""}`}
        style={{ ["--etq-l" as string]: `${props.largura}mm`, ["--etq-a" as string]: `${props.altura}mm` }}
      >
        {props.children}
      </div>
    </>
  );
}
