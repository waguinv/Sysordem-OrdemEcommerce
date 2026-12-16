"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { usePode } from "@/components/Sessao";
import { api, type Esquemas, mensagemDe } from "@/lib/api";
import { faixaPreco } from "@/lib/catalogo";

type Resumo = Esquemas["ProductSummary"];
type Pagina = Esquemas["ProductPage"];

/** ECO-CAT-01. Produtos da empresa, com busca por nome, SKU ou código de barras. */
export default function Produtos() {
  const podeEditar = usePode("catalogo.editar");
  const [busca, setBusca] = useState("");
  const [itens, setItens] = useState<Resumo[] | null>(null);
  const [proximo, setProximo] = useState<string | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [carregando, setCarregando] = useState(false);

  const carregar = useCallback(async (q: string, cursor: string | null) => {
    setCarregando(true);
    setErro(null);
    try {
      const p = new URLSearchParams({ limit: "50" });
      if (q.trim()) p.set("q", q.trim());
      if (cursor) p.set("cursor", cursor);
      const r = await api<Pagina>("GET", `/products?${p}`);
      setItens((antes) => (cursor && antes ? [...antes, ...r.items] : r.items));
      setProximo(r.next_cursor ?? null);
    } catch (e) {
      setErro(mensagemDe(e));
    } finally {
      setCarregando(false);
    }
  }, []);

  // Busca enquanto digita, depois de uma pausa curta.
  useEffect(() => {
    const t = setTimeout(() => void carregar(busca, null), busca ? 300 : 0);
    return () => clearTimeout(t);
  }, [busca, carregar]);

  return (
    <section className="pagina">
      <div className="pagina__topo">
        <h1 className="titulo-pagina">Produtos</h1>
        {podeEditar && (
          <Link className="botao primario" href="/app/produtos/novo">
            Novo produto
          </Link>
        )}
      </div>
      <div className="campo">
        <label htmlFor="busca">Buscar</label>
        <input
          id="busca"
          type="search"
          value={busca}
          onChange={(e) => setBusca(e.target.value)}
          placeholder="Nome, SKU ou código de barras"
          maxLength={80}
          autoComplete="off"
        />
      </div>
      <Erro texto={erro} />
      {erro && (
        <button type="button" className="botao" onClick={() => void carregar(busca, null)}>
          Tentar de novo
        </button>
      )}
      {itens === null ? (
        !erro && <p className="muted">Carregando…</p>
      ) : itens.length === 0 ? (
        <div className="cartao cartao-vazio">
          {busca ? (
            <p>Nenhum produto encontrado para “{busca}”.</p>
          ) : (
            <>
              <p>Nenhum produto cadastrado ainda.</p>
              {podeEditar ? (
                <Link className="botao primario" href="/app/produtos/novo">
                  Cadastrar o primeiro produto
                </Link>
              ) : (
                <p className="muted small">Peça ao dono ou a um administrador para cadastrar os produtos.</p>
              )}
            </>
          )}
        </div>
      ) : (
        <ul className="lista" aria-live="polite">
          {itens.map((p) => (
            <li key={p.id}>
              <Link className="item-produto cartao" href={`/app/produtos/${p.id}`}>
                <span className="item-produto__nome">
                  {p.name}
                  {p.status === "inativo" && <span className="etiqueta">Inativo</span>}
                </span>
                <span className="item-produto__info small muted">
                  Cód. {p.code} · {p.variant_count} {p.variant_count === 1 ? "variante" : "variantes"}
                  {p.category ? ` · ${p.category.name}` : ""}
                </span>
                <span className="item-produto__preco num">{faixaPreco(p.price_min, p.price_max)}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
      {proximo && (
        <button type="button" className="botao" disabled={carregando} onClick={() => void carregar(busca, proximo)}>
          {carregando ? "Carregando…" : "Carregar mais"}
        </button>
      )}
    </section>
  );
}
