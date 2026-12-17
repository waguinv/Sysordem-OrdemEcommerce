"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { useSessao } from "@/components/Sessao";
import { api, mensagemDe } from "@/lib/api";
import { formatarDataHora } from "@/lib/formato";
import { moeda, nomeCanal } from "@/lib/painel";
import { nomeSituacao, type PaginaPedidos, type ResumoPedido, SITUACOES, tomSituacao } from "@/lib/pedidos";

const CANAIS = ["loja", "whatsapp", "balcao", "manual"] as const;

/** ECO-PED-01. Pedidos da empresa, mais recentes primeiro, com filtro por situação e canal. */
export default function Pedidos() {
  return (
    <Suspense fallback={<p className="muted">Carregando…</p>}>
      <ListaPedidos />
    </Suspense>
  );
}

function ListaPedidos() {
  const { empresa } = useSessao();
  const router = useRouter();
  const caminho = usePathname();
  const params = useSearchParams();
  const situacao = params.get("situacao") ?? "";
  const canal = params.get("canal") ?? "";
  const [busca, setBusca] = useState(params.get("q") ?? "");
  const [itens, setItens] = useState<ResumoPedido[] | null>(null);
  const [proximo, setProximo] = useState<string | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [carregando, setCarregando] = useState(false);

  // Filtros ficam no endereço: voltar do detalhe mantém a lista como estava.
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
        if (situacao) p.set("status", situacao);
        if (canal) p.set("channel", canal);
        const q = params.get("q");
        if (q) p.set("q", q);
        if (cursor) p.set("cursor", cursor);
        const r = await api<PaginaPedidos>("GET", `/orders?${p}`);
        setItens((antes) => (cursor && antes ? [...antes, ...r.items] : r.items));
        setProximo(r.next_cursor ?? null);
      } catch (e) {
        setErro(mensagemDe(e));
      } finally {
        setCarregando(false);
      }
    },
    [situacao, canal, params],
  );

  useEffect(() => { void carregar(null); }, [carregar]);

  // Busca pelo número ou nome do cliente, depois de uma pausa curta.
  useEffect(() => {
    const atual = params.get("q") ?? "";
    if (busca.trim() === atual) return;
    const t = setTimeout(() => filtrar({ q: busca.trim() }), 350);
    return () => clearTimeout(t);
  }, [busca, params, filtrar]);

  const filtrando = Boolean(situacao || canal || params.get("q"));

  return (
    <section className="pagina">
      <div className="pagina__topo">
        <h1 className="titulo-pagina">Pedidos</h1>
      </div>
      <div className="filtros">
        <div className="campo">
          <label htmlFor="busca">Buscar</label>
          <input
            id="busca"
            type="search"
            value={busca}
            onChange={(e) => setBusca(e.target.value)}
            placeholder="Número ou nome do cliente"
            maxLength={100}
            autoComplete="off"
          />
        </div>
        <div className="campo">
          <label htmlFor="situacao">Situação</label>
          <select id="situacao" value={situacao} onChange={(e) => filtrar({ situacao: e.target.value })}>
            <option value="">Todas</option>
            {SITUACOES.map((s) => (
              <option key={s.valor} value={s.valor}>{s.nome}</option>
            ))}
          </select>
        </div>
        <div className="campo">
          <label htmlFor="canal">Canal</label>
          <select id="canal" value={canal} onChange={(e) => filtrar({ canal: e.target.value })}>
            <option value="">Todos</option>
            {CANAIS.map((c) => (
              <option key={c} value={c}>{nomeCanal(c)}</option>
            ))}
          </select>
        </div>
      </div>
      <Erro texto={erro} />
      {erro && (
        <button type="button" className="botao" onClick={() => void carregar(null)}>
          Tentar de novo
        </button>
      )}
      {itens === null ? (
        !erro && <p className="muted">Carregando…</p>
      ) : itens.length === 0 ? (
        <div className="cartao cartao-vazio">
          {filtrando ? (
            <>
              <p>Nenhum pedido com esses filtros.</p>
              <button type="button" className="botao" onClick={() => { setBusca(""); filtrar({ situacao: "", canal: "", q: "" }); }}>
                Limpar filtros
              </button>
            </>
          ) : (
            <>
              <p>Nenhum pedido ainda. Os pedidos da loja virtual aparecem aqui assim que o cliente finaliza.</p>
              {empresa && (
                <a className="botao" href={`/${empresa.slug}`} target="_blank" rel="noopener">Abrir a loja virtual</a>
              )}
            </>
          )}
        </div>
      ) : (
        <ul className="lista" aria-live="polite">
          {itens.map((p) => (
            <li key={p.id}>
              <Link className="item-pedido cartao" href={`/app/pedidos/${p.id}`}>
                <span className="item-pedido__titulo">
                  Pedido nº {p.number}
                  <span className={`etiqueta etiqueta--${tomSituacao(p.status)}`}>{nomeSituacao(p.status)}</span>
                </span>
                <span className="item-pedido__info small muted">
                  {p.customer_name ?? "Sem cliente"} · {nomeCanal(p.channel)} · {p.item_count}{" "}
                  {p.item_count === 1 ? "item" : "itens"} · {formatarDataHora(p.created_at)}
                </span>
                <span className="item-pedido__total num">{p.total === null ? "—" : moeda(p.total)}</span>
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
