"use client";

/**
 * Gráficos do dashboard em SVG/HTML puro (sem biblioteca), seguindo o guia de visualização:
 * um eixo só, linhas de 2px, grade discreta, dica ao passar o dedo/mouse, legenda quando há duas
 * séries e uma tabela equivalente para cada gráfico (acessibilidade).
 */

import { type ReactNode, useEffect, useRef, useState } from "react";

import { DIAS_SEMANA, escala, inteiro, intensidade, moeda, moedaCurta, rotuloDia } from "@/lib/painel";

function useLargura<T extends HTMLElement>(): [React.RefObject<T | null>, number] {
  const ref = useRef<T>(null);
  const [largura, setLargura] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const obs = new ResizeObserver(([e]) => setLargura(Math.floor(e!.contentRect.width)));
    obs.observe(el);
    return () => obs.disconnect();
  }, []);
  return [ref, largura];
}

/** Cartão de gráfico com título, legenda opcional e a tabela equivalente recolhida. */
export function Bloco(p: { titulo: string; sub?: string; legenda?: ReactNode; tabela?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`cartao bloco ${p.className ?? ""}`} aria-label={p.titulo}>
      <header className="bloco__topo">
        <div>
          <h2 className="bloco__titulo">{p.titulo}</h2>
          {p.sub && <p className="small muted">{p.sub}</p>}
        </div>
        {p.legenda}
      </header>
      {p.children}
      {p.tabela && (
        <details className="bloco__tabela">
          <summary>Ver em tabela</summary>
          {p.tabela}
        </details>
      )}
    </section>
  );
}

export interface PontoSerie {
  dia: string;
  receita: number;
  anterior: number;
  vendas: number;
}

const ALTURA = 220;
const M = { topo: 12, dir: 12, base: 28, esq: 64 };

/** Receita por dia (ou mês) com o período anterior na mesma escala. */
export function GraficoReceita({ pontos, mensal }: { pontos: PontoSerie[]; mensal: boolean }) {
  const [ref, largura] = useLargura<HTMLDivElement>();
  const [foco, setFoco] = useState<number | null>(null);
  const n = pontos.length;
  const max = Math.max(0, ...pontos.map((p) => Math.max(p.receita, p.anterior)));
  const marcas = escala(max);
  const topo = marcas[marcas.length - 1]!;
  const w = Math.max(largura, 280);
  const areaW = w - M.esq - M.dir;
  const areaH = ALTURA - M.topo - M.base;
  const x = (i: number) => M.esq + (n <= 1 ? areaW / 2 : (i * areaW) / (n - 1));
  const y = (v: number) => M.topo + areaH - (v / topo) * areaH;
  const linha = (k: "receita" | "anterior") => pontos.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p[k]).toFixed(1)}`).join("");
  const area = `${linha("receita")}L${x(n - 1)},${y(0)}L${x(0)},${y(0)}Z`;
  const rotulos = n <= 1 ? [0] : [...new Set([0, Math.round((n - 1) / 2), n - 1])];

  function mover(e: React.PointerEvent<SVGSVGElement>) {
    const r = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * w;
    const i = n <= 1 ? 0 : Math.round(((px - M.esq) / areaW) * (n - 1));
    setFoco(Math.min(n - 1, Math.max(0, i)));
  }

  const p = foco === null ? null : pontos[foco];
  return (
    <div ref={ref} className="grafico">
      {largura > 0 && (
        <svg
          width={w}
          height={ALTURA}
          viewBox={`0 0 ${w} ${ALTURA}`}
          role="img"
          aria-label="Receita líquida por período comparada ao período anterior"
          onPointerMove={mover}
          onPointerDown={mover}
          onPointerLeave={() => setFoco(null)}
        >
          <defs>
            <linearGradient id="g-receita" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0" stopColor="var(--so-verde)" stopOpacity=".28" />
              <stop offset="1" stopColor="var(--so-verde)" stopOpacity="0" />
            </linearGradient>
          </defs>
          {marcas.map((m) => (
            <g key={m}>
              <line x1={M.esq} x2={w - M.dir} y1={y(m)} y2={y(m)} stroke="var(--grade)" strokeWidth={1} />
              <text x={M.esq - 8} y={y(m)} dy="0.32em" textAnchor="end" className="eixo">
                {moedaCurta(m)}
              </text>
            </g>
          ))}
          {rotulos.map((i) => (
            <text key={i} x={x(i)} y={ALTURA - 8} textAnchor={i === 0 ? "start" : i === n - 1 ? "end" : "middle"} className="eixo">
              {rotuloDia(pontos[i]!.dia, mensal)}
            </text>
          ))}
          <path d={linha("anterior")} fill="none" stroke="var(--chart-comparacao-linha)" strokeWidth={2} strokeDasharray="4 4" />
          <path d={area} fill="url(#g-receita)" />
          <path d={linha("receita")} fill="none" stroke="var(--serie-principal)" strokeWidth={2} strokeLinejoin="round" />
          {p && (
            <g>
              <line x1={x(foco!)} x2={x(foco!)} y1={M.topo} y2={y(0)} stroke="var(--texto-3)" strokeWidth={1} />
              <circle cx={x(foco!)} cy={y(p.anterior)} r={4} fill="var(--chart-comparacao-linha)" stroke="var(--card)" strokeWidth={2} />
              <circle cx={x(foco!)} cy={y(p.receita)} r={5} fill="var(--serie-principal)" stroke="var(--card)" strokeWidth={2} />
            </g>
          )}
        </svg>
      )}
      {p && (
        <div className="dica" style={{ left: x(foco!) > w / 2 ? Math.max(x(foco!) - 176, 0) : Math.min(x(foco!) + 8, w - 168) }} role="status">
          <strong>{rotuloDia(p.dia, mensal)}</strong>
          <span><i className="marca-serie principal" /> {moeda(p.receita)} · {inteiro(p.vendas)} {p.vendas === 1 ? "venda" : "vendas"}</span>
          <span><i className="marca-serie anterior" /> Anterior: {moeda(p.anterior)}</span>
        </div>
      )}
    </div>
  );
}

export const LegendaReceita = () => (
  <ul className="legenda" aria-label="Legenda">
    <li><i className="marca-serie principal" /> Período atual</li>
    <li><i className="marca-serie anterior" /> Período anterior</li>
  </ul>
);

export interface ItemBarra {
  nome: string;
  valor: number;
  texto: string;
  detalhe?: string;
}

/** Barras horizontais ordenadas (no lugar de pizza): fácil de comparar e cabe no celular. */
export function Barras({ itens, vazio }: { itens: ItemBarra[]; vazio: string }) {
  if (itens.length === 0) return <p className="muted small vazio">{vazio}</p>;
  const max = Math.max(...itens.map((i) => i.valor), 0);
  return (
    <ol className="barras">
      {itens.map((i) => (
        <li key={i.nome} title={`${i.nome}: ${i.texto}${i.detalhe ? ` · ${i.detalhe}` : ""}`}>
          <div className="barras__linha">
            <span className="barras__nome">{i.nome}</span>
            <span className="barras__valor num">{i.texto}</span>
          </div>
          <div className="barras__trilho" aria-hidden>
            <div className="barras__barra" style={{ width: `${max > 0 ? Math.max((i.valor / max) * 100, 1.5) : 0}%` }} />
          </div>
          {i.detalhe && <span className="small muted">{i.detalhe}</span>}
        </li>
      ))}
    </ol>
  );
}

/** Mapa de calor: vendas por dia da semana × hora, uma cor só (mais escuro = mais vendas). */
export function MapaCalor({ celulas }: { celulas: { dia_semana: number; hora: number; vendas: number }[] }) {
  const [foco, setFoco] = useState<{ d: number; h: number } | null>(null);
  const mapa = new Map(celulas.map((c) => [`${c.dia_semana}-${c.hora}`, c.vendas]));
  const max = Math.max(0, ...celulas.map((c) => c.vendas));
  const valor = (d: number, h: number) => mapa.get(`${d}-${h}`) ?? 0;
  const melhor = celulas.reduce<(typeof celulas)[number] | null>((a, c) => (!a || c.vendas > a.vendas ? c : a), null);
  return (
    <div className="calor">
      <div className="calor__grade" role="img" aria-label="Vendas por dia da semana e hora" onPointerLeave={() => setFoco(null)}>
        <span />
        {Array.from({ length: 24 }, (_, h) => (
          <span key={h} className="calor__hora">{h % 6 === 0 ? `${h}h` : ""}</span>
        ))}
        {DIAS_SEMANA.map((nome, d) => (
          <Linha key={nome} nome={nome} d={d} valor={valor} max={max} foco={foco} setFoco={setFoco} />
        ))}
      </div>
      <p className="small muted calor__nota" aria-live="polite">
        {foco
          ? `${DIAS_SEMANA[foco.d]}, ${foco.h}h: ${inteiro(valor(foco.d, foco.h))} vendas`
          : melhor
            ? `Pico: ${DIAS_SEMANA[melhor.dia_semana]} às ${melhor.hora}h (${inteiro(melhor.vendas)} vendas). Toque num quadro para ver.`
            : "Sem vendas no período."}
      </p>
      <div className="calor__escala small muted" aria-hidden>
        <span>Menos</span>
        {[0.15, 0.4, 0.65, 0.9].map((t) => (
          <i key={t} style={{ background: `color-mix(in oklab, var(--serie-principal) ${t * 100}%, var(--card))` }} />
        ))}
        <span>Mais</span>
      </div>
    </div>
  );
}

function Linha(p: {
  nome: string;
  d: number;
  valor: (d: number, h: number) => number;
  max: number;
  foco: { d: number; h: number } | null;
  setFoco: (f: { d: number; h: number }) => void;
}) {
  return (
    <>
      <span className="calor__dia">{p.nome}</span>
      {Array.from({ length: 24 }, (_, h) => {
        const v = p.valor(p.d, h);
        const t = intensidade(v, p.max);
        const ativo = p.foco?.d === p.d && p.foco.h === h;
        return (
          <span
            key={h}
            className={`calor__celula${ativo ? " ativo" : ""}`}
            style={{ background: v ? `color-mix(in oklab, var(--serie-principal) ${15 + t * 80}%, var(--card))` : undefined }}
            onPointerEnter={() => p.setFoco({ d: p.d, h })}
            onPointerDown={() => p.setFoco({ d: p.d, h })}
          />
        );
      })}
    </>
  );
}

/** Tabela simples para a versão acessível de cada gráfico. */
export function Tabela({ colunas, linhas }: { colunas: string[]; linhas: (string | number)[][] }) {
  return (
    <div className="tabela-rolagem">
      <table className="tabela">
        <thead>
          <tr>{colunas.map((c, i) => <th key={c} className={i ? "num" : undefined}>{c}</th>)}</tr>
        </thead>
        <tbody>
          {linhas.map((l, i) => (
            <tr key={i}>{l.map((c, j) => <td key={j} className={j ? "num" : undefined}>{c}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
