"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { api, mensagemDe } from "@/lib/api";
import { NOMES_MOVIMENTO, type ResumoMovimento, type TipoMovimento } from "@/lib/estoque";
import { formatarDataHora } from "@/lib/formato";

const TIPOS = Object.keys(NOMES_MOVIMENTO) as TipoMovimento[];

/** ECO-EST-03. Histórico de movimentos do estoque, mais recentes primeiro. */
export default function Movimentos() {
  return (
    <Suspense fallback={<p className="muted">Carregando…</p>}>
      <Historico />
    </Suspense>
  );
}

function Historico() {
  const router = useRouter();
  const caminho = usePathname();
  const params = useSearchParams();
  const tipo = params.get("tipo") ?? "";
  const variante = params.get("variante");
  const nomeVariante = params.get("nome");
  const [itens, setItens] = useState<ResumoMovimento[] | null>(null);
  const [proximo, setProximo] = useState<string | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [carregando, setCarregando] = useState(false);

  const filtrar = useCallback(
    (mudanca: Record<string, string>) => {
      const p = new URLSearchParams(params.toString());
      for (const [k, v] of Object.entries(mudanca)) {
        if (v) p.set(k, v);
        else p.delete(k);
      }
      const q = p.toString();
      router.replace(q ? `${caminho}?${q}` : caminho, { scroll: false });
    },
    [params, router, caminho],
  );

  const carregar = useCallback(
    async (cursor: string | null) => {
      setCarregando(true);
      setErro(null);
      try {
        const p = new URLSearchParams({ limit: "30" });
        if (tipo) p.set("type", tipo);
        if (variante) p.set("variant_id", variante);
        if (cursor) p.set("cursor", cursor);
        const r = await api<{ items: ResumoMovimento[]; next_cursor: string | null }>("GET", `/stock/movements?${p}`);
        setItens((antes) => (cursor && antes ? [...antes, ...r.items] : r.items));
        setProximo(r.next_cursor ?? null);
      } catch (e) {
        setErro(mensagemDe(e));
      } finally {
        setCarregando(false);
      }
    },
    [tipo, variante],
  );

  useEffect(() => { void carregar(null); }, [carregar]);

  return (
    <section className="pagina">
      <Link className="voltar" href="/app/estoque">← Estoque</Link>
      <h1 className="titulo-pagina">Histórico do estoque</h1>
      {variante && (
        <p className="small">
          Só de <strong>{nomeVariante ?? "um item"}</strong>.{" "}
          <button type="button" className="link-botao" onClick={() => filtrar({ variante: "", nome: "" })}>Ver todos</button>
        </p>
      )}
      <div className="filtros">
        <div className="campo">
          <label htmlFor="tipo">Tipo</label>
          <select id="tipo" value={tipo} onChange={(e) => filtrar({ tipo: e.target.value })}>
            <option value="">Todos</option>
            {TIPOS.map((t) => <option key={t} value={t}>{NOMES_MOVIMENTO[t]}</option>)}
          </select>
        </div>
      </div>
      <Erro texto={erro} />
      {erro && <button type="button" className="botao" onClick={() => void carregar(null)}>Tentar de novo</button>}
      {itens === null ? (
        !erro && <p className="muted">Carregando…</p>
      ) : itens.length === 0 ? (
        <div className="cartao cartao-vazio">
          <p>{tipo || variante ? "Nenhum movimento com esses filtros." : "Nenhum movimento ainda. Comece lançando a entrada da mercadoria que você tem."}</p>
          {tipo || variante ? (
            <button type="button" className="botao" onClick={() => filtrar({ tipo: "", variante: "", nome: "" })}>Limpar filtros</button>
          ) : (
            <Link className="botao" href="/app/estoque/lancar">Lançar entrada</Link>
          )}
        </div>
      ) : (
        <ul className="lista" aria-live="polite">
          {itens.map((m) => (
            <li key={m.id}>
              <Link className="item-cadastro cartao" href={`/app/estoque/movimentos/${m.id}`}>
                <span className="item-cadastro__titulo">
                  {NOMES_MOVIMENTO[m.type]}
                  {m.reversed_by_id && <span className="etiqueta etiqueta--apagado">Estornado</span>}
                </span>
                <span className="small muted">
                  {formatarDataHora(m.created_at)} · {m.item_count} {m.item_count === 1 ? "item" : "itens"}
                </span>
                {m.reason && <span className="small muted">{m.reason}</span>}
              </Link>
            </li>
          ))}
        </ul>
      )}
      {proximo && (
        <button type="button" className="botao" disabled={carregando} onClick={() => void carregar(proximo)}>
          {carregando ? "Carregando…" : "Carregar mais"}
        </button>
      )}
    </section>
  );
}
