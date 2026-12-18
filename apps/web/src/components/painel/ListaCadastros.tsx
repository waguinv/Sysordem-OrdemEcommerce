"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { type ReactNode, useCallback, useEffect, useState } from "react";

import { Erro } from "@/components/Acesso";
import { api, mensagemDe } from "@/lib/api";
import { nomeExibido } from "@/lib/cadastros";

interface Item {
  id: string;
  name: string;
  trade_name: string | null;
  status: "ativo" | "inativo";
}

interface Props<T extends Item> {
  titulo: string;
  /** "/customers" ou "/suppliers" */
  recurso: string;
  /** "/app/clientes" */
  base: string;
  podeCadastrar: boolean;
  rotuloNovo: string;
  vazio: ReactNode;
  info: (item: T) => string;
}

/** Lista por nome com busca e filtro ativo/inativo; filtros ficam no endereço (voltar mantém a lista). */
export function ListaCadastros<T extends Item>({ titulo, recurso, base, podeCadastrar, rotuloNovo, vazio, info }: Props<T>) {
  const router = useRouter();
  const caminho = usePathname();
  const params = useSearchParams();
  const situacao = params.get("situacao") ?? "ativo";
  const [busca, setBusca] = useState(params.get("q") ?? "");
  const [itens, setItens] = useState<T[] | null>(null);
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
        const p = new URLSearchParams({ limit: "30", status: situacao });
        const q = params.get("q");
        if (q) p.set("q", q);
        if (cursor) p.set("cursor", cursor);
        const r = await api<{ items: T[]; next_cursor: string | null }>("GET", `${recurso}?${p}`);
        setItens((antes) => (cursor && antes ? [...antes, ...r.items] : r.items));
        setProximo(r.next_cursor ?? null);
      } catch (e) {
        setErro(mensagemDe(e));
      } finally {
        setCarregando(false);
      }
    },
    [situacao, params, recurso],
  );

  useEffect(() => { void carregar(null); }, [carregar]);

  useEffect(() => {
    const atual = params.get("q") ?? "";
    if (busca.trim() === atual) return;
    const t = setTimeout(() => filtrar({ q: busca.trim() }), 350);
    return () => clearTimeout(t);
  }, [busca, params, filtrar]);

  const filtrando = Boolean(params.get("q")) || situacao !== "ativo";

  return (
    <section className="pagina">
      <div className="pagina__topo">
        <h1 className="titulo-pagina">{titulo}</h1>
        {podeCadastrar && <Link className="botao primario" href={`${base}/novo`}>{rotuloNovo}</Link>}
      </div>
      <div className="filtros">
        <div className="campo">
          <label htmlFor="busca">Buscar</label>
          <input id="busca" type="search" value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Nome, documento, telefone ou e-mail" maxLength={100} autoComplete="off" />
        </div>
        <div className="campo">
          <label htmlFor="situacao">Situação</label>
          <select id="situacao" value={situacao} onChange={(e) => filtrar({ situacao: e.target.value === "ativo" ? "" : e.target.value })}>
            <option value="ativo">Ativos</option>
            <option value="inativo">Inativos</option>
          </select>
        </div>
      </div>
      <Erro texto={erro} />
      {erro && <button type="button" className="botao" onClick={() => void carregar(null)}>Tentar de novo</button>}
      {itens === null ? (
        !erro && <p className="muted">Carregando…</p>
      ) : itens.length === 0 ? (
        <div className="cartao cartao-vazio">
          {filtrando ? (
            <>
              <p>Ninguém encontrado com esses filtros.</p>
              <button type="button" className="botao" onClick={() => { setBusca(""); filtrar({ situacao: "", q: "" }); }}>Limpar filtros</button>
            </>
          ) : (
            <>
              {vazio}
              <button type="button" className="botao" onClick={() => filtrar({ situacao: "inativo" })}>Ver inativos</button>
            </>
          )}
        </div>
      ) : (
        <ul className="lista" aria-live="polite">
          {itens.map((i) => {
            const n = nomeExibido(i);
            return (
              <li key={i.id}>
                <Link className="item-cadastro cartao" href={`${base}/${i.id}`}>
                  <span className="item-cadastro__titulo">
                    {n.principal}
                    {i.status === "inativo" && <span className="etiqueta etiqueta--apagado">Inativo</span>}
                  </span>
                  {n.secundario && <span className="small muted">{n.secundario}</span>}
                  <span className="small muted">{info(i)}</span>
                </Link>
              </li>
            );
          })}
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
